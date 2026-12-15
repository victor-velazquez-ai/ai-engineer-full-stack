from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator
from pathlib import Path

from criba_intake.domain.models import CandidateProfile
from criba_intake.providers.errors import ProviderBadResponse


class FakeModelProvider:
    provider_name = "fake"
    model_id = "fake-sha256-v1"

    def __init__(self, data_dir: Path, *, chunk_delay_seconds: float = 0.012) -> None:
        gold = json.loads((data_dir / "gold.json").read_text(encoding="utf-8"))
        self._profiles = {
            sha256: CandidateProfile.model_validate(document["profile"])
            for sha256, document in gold["documents"].items()
        }
        self._chunk_delay_seconds = chunk_delay_seconds

    async def extract_profile(self, pdf: bytes) -> CandidateProfile:
        profile = self._profiles.get(hashlib.sha256(pdf).hexdigest())
        if profile is None:
            raise ProviderBadResponse("fixture sintético sin perfil oro")
        await asyncio.sleep(0)
        return profile.model_copy(deep=True)

    async def stream_summary(self, profile: CandidateProfile) -> AsyncIterator[str]:
        chunks = (
            f"{profile.full_name} tiene {profile.years_experience} años de experiencia. ",
            f"Su puesto actual es {profile.current_title}. ",
            f"Habilidades principales: {', '.join(profile.skills)}.",
        )
        for chunk in chunks:
            await asyncio.sleep(self._chunk_delay_seconds)
            yield chunk

    async def aclose(self) -> None:
        return None
