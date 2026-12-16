from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

from pydantic import ValidationError

from criba_intake.domain.models import CandidateProfile
from criba_intake.providers.errors import ProviderBadResponse


class RecordedModelProvider:
    """Simulación determinista de ModelProvider basada en respuestas grabadas."""

    provider_name = "fake"
    model_id = "recorded-fs10-v1"

    def __init__(self, responses_dir: Path) -> None:
        self._responses_dir = responses_dir
        self._response_name = "extraction-diana.json"
        self.calls: list[bytes] = []
        self.closed = False

    def select(self, response_name: str) -> None:
        self._response_name = response_name

    async def extract_profile(self, pdf: bytes) -> CandidateProfile:
        self.calls.append(pdf)
        await asyncio.sleep(0)
        try:
            raw = (self._responses_dir / self._response_name).read_text(encoding="utf-8")
            return CandidateProfile.model_validate_json(raw)
        except (OSError, ValidationError) as exc:
            raise ProviderBadResponse("respuesta grabada inválida") from exc

    async def stream_summary(self, profile: CandidateProfile) -> AsyncIterator[str]:
        yield f"Resumen simulado de {profile.full_name}."

    async def aclose(self) -> None:
        self.closed = True
