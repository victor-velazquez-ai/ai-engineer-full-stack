from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator
from pathlib import Path

from criba_intake.domain.models import CandidateProfile
from criba_intake.providers.errors import ProviderBadResponse


FS7_PROFILE_FIELDS = (
    "full_name",
    "email",
    "phone",
    "location",
    "current_title",
    "years_experience",
    "skills",
)


class FakeModelProvider:
    provider_name = "fake"
    model_id = "fake-sha256-v1"

    def __init__(self, data_dir: Path, *, chunk_delay_seconds: float = 0.075) -> None:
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


class PromptAwareFakeProvider:
    """Simulador determinista para el gate FS7; no representa un modelo real."""

    provider_name = "fake"
    model_id = "fake-prompt-sha256-v1"

    def __init__(self, prompt: str) -> None:
        normalized = prompt.casefold()
        self.missing_fields = tuple(
            field for field in FS7_PROFILE_FIELDS if field.casefold() not in normalized
        )

    def extract_profile(
        self, cv: bytes, expected_profile: dict[str, object]
    ) -> dict[str, object]:
        """Devuelve oro o una degradación reproducible por SHA y campo omitido."""
        digest = hashlib.sha256(cv).hexdigest()
        profile = json.loads(json.dumps(expected_profile, ensure_ascii=False))
        for field in self.missing_fields:
            selector = hashlib.sha256(f"{digest}:{field}".encode()).hexdigest()
            if field == "full_name":
                profile[field] = f"Candidato {selector[:8]}"
            elif field == "email":
                profile[field] = f"{selector[:8]}@invalid.example"
            elif field == "phone":
                profile[field] = f"+1000{int(selector[:8], 16) % 10_000_000:07d}"
            elif field == "location":
                profile[field] = f"Ubicación omitida {selector[:4]}"
            elif field == "current_title":
                profile[field] = f"Puesto omitido {selector[:4]}"
            elif field == "years_experience":
                profile[field] = int(profile[field]) + 1 + int(selector[0], 16) % 3
            elif field == "skills":
                profile[field] = [f"habilidad-{selector[:6]}"]
        return profile
