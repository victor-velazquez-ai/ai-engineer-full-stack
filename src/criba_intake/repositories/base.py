from __future__ import annotations

from typing import Protocol

from criba_intake.domain.models import CVRead, CandidateRead, ExtractionRead


class Repository(Protocol):
    async def vacancy_belongs_to(self, vacante_id: str, tenant_id: str) -> bool: ...

    async def create_cv(
        self,
        tenant_id: str,
        vacante_id: str,
        filename: str,
        content_type: str,
        pdf: bytes,
    ) -> CVRead: ...

    async def get_cv(self, cv_id: str, tenant_id: str) -> CVRead | None: ...

    async def get_pdf(self, cv_id: str, tenant_id: str) -> bytes | None: ...

    async def save_extraction(self, extraction: ExtractionRead) -> None: ...

    async def get_extraction(self, cv_id: str, tenant_id: str) -> ExtractionRead | None: ...

    async def list_candidates(
        self, vacante_id: str, tenant_id: str
    ) -> list[CandidateRead] | None: ...

