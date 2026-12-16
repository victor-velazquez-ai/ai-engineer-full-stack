from __future__ import annotations

import asyncio

import pytest

from criba_intake.providers.errors import ProviderBadResponse
from tests.support.recorded_provider import RecordedModelProvider


def test_recorded_provider_returns_synthetic_diana(recorded_provider: RecordedModelProvider) -> None:
    profile = asyncio.run(recorded_provider.extract_profile(b"%PDF CV SINTETICO"))

    assert profile.full_name == "Diana Ortiz"
    assert profile.skills == ["Python", "SQL", "FastAPI"]
    assert recorded_provider.calls == [b"%PDF CV SINTETICO"]


@pytest.mark.parametrize(
    "response_name",
    [
        pytest.param("missing-current-title.json", id="campo-obligatorio-ausente"),
        pytest.param("invalid-json.txt", id="json-invalido"),
    ],
)
def test_recorded_provider_translates_bad_responses(
    recorded_provider: RecordedModelProvider, response_name: str
) -> None:
    recorded_provider.select(response_name)

    with pytest.raises(ProviderBadResponse, match="respuesta grabada inválida"):
        asyncio.run(recorded_provider.extract_profile(b"%PDF CV SINTETICO"))
