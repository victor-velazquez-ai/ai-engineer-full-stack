from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from criba_intake.domain.models import CandidateProfile


class ModelProvider(Protocol):
    provider_name: str
    model_id: str

    async def extract_profile(self, pdf: bytes) -> CandidateProfile: ...

    async def stream_summary(self, profile: CandidateProfile) -> AsyncIterator[str]: ...

    async def aclose(self) -> None: ...
