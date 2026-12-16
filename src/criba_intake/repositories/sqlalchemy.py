from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from criba_intake.core.config import REPO_ROOT
from criba_intake.domain.models import (
    CVRead,
    CandidateProfile,
    CandidateRead,
    ExtractionRead,
    FieldEvidence,
    PanelApplicationRead,
    PanelCV,
    PanelCandidate,
    PanelExtraction,
    PanelFeedback,
    PanelVacancy,
)
from criba_intake.persistence.models import (
    Application,
    CV,
    Candidate,
    Extraction,
    ExtractionFeedback,
    Vacancy,
)


class SQLAlchemyRepository:
    """Implementa el contrato de FS1 con SQLAlchemy 2.1 y aislamiento por tenant."""

    def __init__(self, session: AsyncSession, upload_dir: Path | None = None) -> None:
        self.session = session
        self.upload_dir = upload_dir or REPO_ROOT / ".cache" / "uploads"

    async def _end_read(self) -> None:
        if self.session.in_transaction():
            await self.session.commit()

    @staticmethod
    def _cv_read(row: CV) -> CVRead:
        return CVRead(
            id=row.id,
            tenant_id=row.tenant_id,
            vacante_id=row.vacancy_id,
            filename=row.filename,
            content_type=row.content_type,
            sha256=row.sha256,
            status=row.status,
        )

    async def vacancy_belongs_to(self, vacante_id: str, tenant_id: str) -> bool:
        statement = select(Vacancy.id).where(
            Vacancy.id == vacante_id, Vacancy.tenant_id == tenant_id
        )
        found = (await self.session.scalar(statement)) is not None
        await self._end_read()
        return found

    async def create_cv(
        self,
        tenant_id: str,
        vacante_id: str,
        filename: str,
        content_type: str,
        pdf: bytes,
    ) -> CVRead:
        sha256 = hashlib.sha256(pdf).hexdigest()
        existing = await self.session.scalar(
            select(CV).where(
                CV.tenant_id == tenant_id,
                CV.sha256 == sha256,
                CV.vacancy_id == vacante_id,
            )
        )
        await self._end_read()
        if existing is not None:
            return self._cv_read(existing)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        storage_path = self.upload_dir / f"{sha256}.pdf"
        storage_path.write_bytes(pdf)
        cv_id = f"cv-{tenant_id.split('-')[0]}-{sha256[:12]}"
        record = CV(
            id=cv_id,
            tenant_id=tenant_id,
            vacancy_id=vacante_id,
            filename=filename,
            content_type=content_type,
            sha256=sha256,
            storage_key=f".cache/uploads/{sha256}.pdf",
            status="new",
        )
        async with self.session.begin():
            self.session.add(record)
        return self._cv_read(record)

    async def get_cv(self, cv_id: str, tenant_id: str) -> CVRead | None:
        row = await self.session.scalar(
            select(CV).where(CV.id == cv_id, CV.tenant_id == tenant_id)
        )
        await self._end_read()
        return None if row is None else self._cv_read(row)

    async def get_pdf(self, cv_id: str, tenant_id: str) -> bytes | None:
        storage_key = await self.session.scalar(
            select(CV.storage_key).where(CV.id == cv_id, CV.tenant_id == tenant_id)
        )
        await self._end_read()
        if storage_key is None:
            return None
        path = REPO_ROOT / storage_key
        return path.read_bytes() if path.is_file() else None

    async def save_extraction(self, extraction: ExtractionRead) -> None:
        cv = await self.session.scalar(select(CV).where(CV.id == extraction.cv_id))
        await self._end_read()
        if cv is None:
            raise ValueError("El CV de la extracción no existe")
        existing = await self.session.scalar(
            select(Extraction.id).where(Extraction.cv_id == extraction.cv_id)
        )
        await self._end_read()
        if existing is not None:
            return
        profile = extraction.profile
        candidate_id = f"cand-{cv.tenant_id.split('-')[0]}-{cv.sha256[:12]}"
        application_id = f"app-{cv.tenant_id.split('-')[0]}-{cv.sha256[:12]}"
        async with self.session.begin():
            self.session.add(
                Candidate(
                    id=candidate_id,
                    tenant_id=cv.tenant_id,
                    **profile.model_dump(),
                )
            )
            self.session.add(
                Application(
                    id=application_id,
                    tenant_id=cv.tenant_id,
                    vacancy_id=cv.vacancy_id,
                    candidate_id=candidate_id,
                    stage="new",
                )
            )
            self.session.add(
                Extraction(
                    id=extraction.id,
                    tenant_id=cv.tenant_id,
                    cv_id=cv.id,
                    provider=extraction.provider,
                    model=extraction.model,
                    profile=profile.model_dump(),
                    input_tokens=0,
                    output_tokens=0,
                    cost_usd=Decimal("0"),
                    created_at=extraction.created_at,
                )
            )
            cv.status = "extracted"

    async def get_extraction(self, cv_id: str, tenant_id: str) -> ExtractionRead | None:
        row = await self.session.scalar(
            select(Extraction).where(
                Extraction.cv_id == cv_id, Extraction.tenant_id == tenant_id
            )
        )
        await self._end_read()
        if row is None:
            return None
        return ExtractionRead(
            id=row.id,
            cv_id=row.cv_id,
            provider=row.provider,
            model=row.model,
            profile=CandidateProfile.model_validate(row.profile),
            created_at=row.created_at,
        )

    async def list_candidates(
        self, vacante_id: str, tenant_id: str
    ) -> list[CandidateRead] | None:
        if not await self.vacancy_belongs_to(vacante_id, tenant_id):
            return None
        statement = (
            select(Candidate.id, Candidate.full_name, Application.stage)
            .join(
                Application,
                (Application.candidate_id == Candidate.id)
                & (Application.tenant_id == Candidate.tenant_id),
            )
            .where(
                Application.vacancy_id == vacante_id,
                Application.tenant_id == tenant_id,
            )
            .order_by(Candidate.full_name)
        )
        rows = (await self.session.execute(statement)).all()
        await self._end_read()
        return [
            CandidateRead(id=row.id, full_name=row.full_name, vacante_id=vacante_id, stage=row.stage)
            for row in rows
        ]

    async def tenant_extraction_cost(self, tenant_id: str) -> Decimal:
        total = await self.session.scalar(
            select(func.sum(Extraction.cost_usd)).where(
                Extraction.tenant_id == tenant_id
            )
        )
        await self._end_read()
        return total or Decimal("0.00000000")

    @staticmethod
    def _evidence(sha256: str, filename: str) -> dict[str, FieldEvidence]:
        payload = json.loads(
            (REPO_ROOT / "data" / "fs3" / "evidence.json").read_text(encoding="utf-8")
        )
        return {
            field: FieldEvidence(fragment=fragment, filename=filename)
            for field, fragment in payload["documents"].get(sha256, {}).items()
        }

    async def list_panel_applications(self, tenant_id: str) -> list[PanelApplicationRead]:
        statement = (
            select(Application, Candidate, Vacancy, CV, Extraction, ExtractionFeedback)
            .join(
                Candidate,
                and_(
                    Candidate.id == Application.candidate_id,
                    Candidate.tenant_id == Application.tenant_id,
                ),
            )
            .join(
                Vacancy,
                and_(
                    Vacancy.id == Application.vacancy_id,
                    Vacancy.tenant_id == Application.tenant_id,
                ),
            )
            .join(
                CV,
                and_(
                    CV.vacancy_id == Application.vacancy_id,
                    CV.tenant_id == Application.tenant_id,
                ),
            )
            .join(Extraction, Extraction.cv_id == CV.id)
            .outerjoin(ExtractionFeedback, ExtractionFeedback.extraction_id == Extraction.id)
            .where(
                Application.tenant_id == tenant_id,
                Extraction.profile["full_name"].astext == Candidate.full_name,
            )
            .order_by(Candidate.full_name)
        )
        rows = (await self.session.execute(statement)).all()
        await self._end_read()
        results: list[PanelApplicationRead] = []
        for application, candidate, vacancy, cv, extraction, feedback in rows:
            original = CandidateProfile.model_validate(extraction.profile)
            effective = CandidateProfile.model_validate(
                feedback.corrected_profile
                if feedback is not None and feedback.corrected_profile is not None
                else extraction.profile
            )
            results.append(
                PanelApplicationRead(
                    id=application.id,
                    stage=application.stage,
                    vacancy=PanelVacancy(id=vacancy.id, title=vacancy.title),
                    candidate=PanelCandidate(id=candidate.id, full_name=effective.full_name),
                    cv=PanelCV(
                        id=cv.id,
                        filename=cv.filename,
                        sha256=cv.sha256,
                        status=cv.status,
                    ),
                    extraction=PanelExtraction(
                        id=extraction.id,
                        provider=extraction.provider,
                        model=extraction.model,
                        profile=effective,
                        original_profile=original,
                        evidence=self._evidence(cv.sha256, cv.filename),
                    ),
                    feedback=None
                    if feedback is None
                    else PanelFeedback(
                        verdict=feedback.verdict,
                        reviewer_username=feedback.reviewer_username,
                        corrected_profile=feedback.corrected_profile,
                        reviewed_at=feedback.created_at,
                    ),
                )
            )
        return results

    async def correct_extraction_field(
        self,
        extraction_id: str,
        tenant_id: str,
        reviewer_username: str,
        field: str,
        value: object,
    ) -> CandidateProfile | None:
        extraction = await self.session.scalar(
            select(Extraction).where(
                Extraction.id == extraction_id,
                Extraction.tenant_id == tenant_id,
            )
        )
        if extraction is None:
            await self._end_read()
            return None
        feedback = await self.session.scalar(
            select(ExtractionFeedback).where(
                ExtractionFeedback.extraction_id == extraction_id,
                ExtractionFeedback.tenant_id == tenant_id,
            )
        )
        source = (
            feedback.corrected_profile
            if feedback is not None and feedback.corrected_profile is not None
            else extraction.profile
        )
        corrected = CandidateProfile.model_validate(dict(source) | {field: value})
        await self._end_read()
        now = datetime.now(UTC)
        async with self.session.begin():
            if feedback is None:
                self.session.add(
                    ExtractionFeedback(
                        id=f"feedback-{extraction_id}",
                        tenant_id=tenant_id,
                        extraction_id=extraction_id,
                        reviewer_username=reviewer_username,
                        verdict="corrected",
                        corrected_profile=corrected.model_dump(),
                        note="Corrección del panel FS3 · caso ficticio.",
                        created_at=now,
                    )
                )
            else:
                feedback.reviewer_username = reviewer_username
                feedback.verdict = "corrected"
                feedback.corrected_profile = corrected.model_dump()
                feedback.created_at = now
        return corrected

