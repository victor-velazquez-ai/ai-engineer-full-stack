from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

from criba_intake.domain.models import CVRead, CandidateProfile, CandidateRead, ExtractionRead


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
