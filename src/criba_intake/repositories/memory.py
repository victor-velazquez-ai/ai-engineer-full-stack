from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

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


@dataclass(slots=True)
class StoredCV:
    record: CVRead
    pdf: bytes


class MemoryRepository:
    """Almacén efímero de FS1; FS2 lo reemplaza por Postgres."""

    def __init__(self, data_dir: Path) -> None:
        self._lock = RLock()
        self._cvs: dict[str, StoredCV] = {}
        self._extractions: dict[str, ExtractionRead] = {}
        self._profiles_by_sha: dict[str, CandidateProfile] = {}
        self._feedback_by_extraction: dict[str, CandidateProfile] = {}
        self._data_dir = data_dir
        self._vacancy_tenants = {
            "vac-meridian-ops-001": "meridian-logistics",
            "vac-northstar-data-001": "northstar-health",
        }
        self._seed(data_dir)

    def _seed(self, data_dir: Path) -> None:
        gold = json.loads((data_dir / "gold.json").read_text(encoding="utf-8"))
        for sha256, item in gold["documents"].items():
            pdf = (data_dir / item["filename"]).read_bytes()
            actual_sha = hashlib.sha256(pdf).hexdigest()
            if actual_sha != sha256:
                raise ValueError(f"Hash inválido para fixture sintético {item['filename']}")
            record = CVRead(
                id=item["cv_id"],
                tenant_id=item["tenant_id"],
                vacante_id=item["vacante_id"],
                filename=item["filename"],
                content_type="application/pdf",
                sha256=sha256,
                status="new",
            )
            self._cvs[record.id] = StoredCV(record, pdf)
            self._profiles_by_sha[sha256] = CandidateProfile.model_validate(item["profile"])

    async def vacancy_belongs_to(self, vacante_id: str, tenant_id: str) -> bool:
        return self._vacancy_tenants.get(vacante_id) == tenant_id

    async def create_cv(self, tenant_id: str, vacante_id: str, filename: str, content_type: str, pdf: bytes) -> CVRead:
        sha256 = hashlib.sha256(pdf).hexdigest()
        cv_id = f"cv-{tenant_id.split('-')[0]}-{sha256[:12]}"
        record = CVRead(
            id=cv_id,
            tenant_id=tenant_id,
            vacante_id=vacante_id,
            filename=filename,
            content_type=content_type,
            sha256=sha256,
            status="new",
        )
        with self._lock:
            self._cvs[cv_id] = StoredCV(record, pdf)
        return record

    async def get_cv(self, cv_id: str, tenant_id: str) -> CVRead | None:
        stored = self._cvs.get(cv_id)
        if stored is None or stored.record.tenant_id != tenant_id:
            return None
        return stored.record

    async def get_pdf(self, cv_id: str, tenant_id: str) -> bytes | None:
        stored = self._cvs.get(cv_id)
        if stored is None or stored.record.tenant_id != tenant_id:
            return None
        return stored.pdf

    async def save_extraction(self, extraction: ExtractionRead) -> None:
        with self._lock:
            self._extractions[extraction.cv_id] = extraction
            stored = self._cvs[extraction.cv_id]
            stored.record = stored.record.model_copy(update={"status": "extracted"})

    async def get_extraction(self, cv_id: str, tenant_id: str) -> ExtractionRead | None:
        if await self.get_cv(cv_id, tenant_id) is None:
            return None
        return self._extractions.get(cv_id)

    def gold_profile(self, sha256: str) -> CandidateProfile | None:
        return self._profiles_by_sha.get(sha256)

    async def list_candidates(self, vacante_id: str, tenant_id: str) -> list[CandidateRead] | None:
        if not await self.vacancy_belongs_to(vacante_id, tenant_id):
            return None
        candidates: list[CandidateRead] = []
        for stored in self._cvs.values():
            record = stored.record
            if record.tenant_id != tenant_id or record.vacante_id != vacante_id:
                continue
            profile = self._profiles_by_sha.get(record.sha256)
            if profile is not None:
                candidates.append(CandidateRead(id=record.id, full_name=profile.full_name, vacante_id=vacante_id, stage="new"))
        return sorted(candidates, key=lambda candidate: candidate.full_name)

    async def list_panel_applications(self, tenant_id: str) -> list[PanelApplicationRead]:
        evidence_payload = json.loads(
            (self._data_dir.parent / "fs3" / "evidence.json").read_text(encoding="utf-8")
        )
        vacancy_titles = {
            "vac-meridian-ops-001": "Operations Analyst",
            "vac-northstar-data-001": "Clinical Data Engineer",
        }
        items: list[PanelApplicationRead] = []
        for sha256, stored in self._cvs.items():
            del sha256
            record = stored.record
            if record.tenant_id != tenant_id:
                continue
            original = self._profiles_by_sha[record.sha256]
            extraction_id = f"ext-{record.id}"
            effective = self._feedback_by_extraction.get(extraction_id, original)
            short_name = original.full_name.split()[0].lower()
            tenant_short = tenant_id.split("-")[0]
            evidence = {
                field: FieldEvidence(fragment=fragment, filename=record.filename)
                for field, fragment in evidence_payload["documents"][record.sha256].items()
            }
            items.append(
                PanelApplicationRead(
                    id=f"app-{tenant_short}-{short_name}",
                    stage="new",
                    vacancy=PanelVacancy(
                        id=record.vacante_id,
                        title=vacancy_titles[record.vacante_id],
                    ),
                    candidate=PanelCandidate(
                        id=f"cand-{tenant_short}-{short_name}",
                        full_name=effective.full_name,
                    ),
                    cv=PanelCV(
                        id=record.id,
                        filename=record.filename,
                        sha256=record.sha256,
                        status="extracted",
                    ),
                    extraction=PanelExtraction(
                        id=extraction_id,
                        provider="fake",
                        model="fake-sha256-v1",
                        profile=effective,
                        original_profile=original,
                        evidence=evidence,
                    ),
                    feedback=PanelFeedback(
                        verdict="corrected" if extraction_id in self._feedback_by_extraction else "accepted",
                        reviewer_username="sofia" if tenant_id == "meridian-logistics" else "marcus",
                        corrected_profile=self._feedback_by_extraction.get(extraction_id),
                        reviewed_at=datetime(2026, 12, 15, 12, 0, tzinfo=UTC),
                    ),
                )
            )
        return sorted(items, key=lambda item: item.candidate.full_name)

    async def correct_extraction_field(
        self,
        extraction_id: str,
        tenant_id: str,
        reviewer_username: str,
        field: str,
        value: object,
    ) -> CandidateProfile | None:
        del reviewer_username
        for record in self._cvs.values():
            if f"ext-{record.record.id}" != extraction_id or record.record.tenant_id != tenant_id:
                continue
            current = self._feedback_by_extraction.get(
                extraction_id, self._profiles_by_sha[record.record.sha256]
            )
            corrected = CandidateProfile.model_validate(current.model_dump() | {field: value})
            self._feedback_by_extraction[extraction_id] = corrected
            return corrected
        return None
