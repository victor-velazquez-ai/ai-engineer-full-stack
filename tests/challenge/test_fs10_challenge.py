from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.support.recorded_provider import RecordedModelProvider


pytestmark = [pytest.mark.challenge, pytest.mark.fs10_challenge]


def test_recorded_extraction_challenge(
    recorded_client: TestClient,
    recorded_provider: RecordedModelProvider,
    sofia_auth: tuple[str, str],
) -> None:
    response = recorded_client.post(
        "/cvs/cv-meridian-diana/extracciones", auth=sofia_auth
    )

    assert response.status_code == 201
    assert response.json()["profile"] == {
        "full_name": "Diana Ortiz",
        "email": "diana.ortiz@example.com",
        "phone": "+1-202-555-0101",
        "location": "Austin, TX",
        "current_title": "Operations Analyst",
        "years_experience": 5,
        "skills": ["Python", "SQL", "FastAPI"],
    }
    assert response.json()["model"] == "recorded-fs10-v1"
    assert len(recorded_provider.calls) == 1
    assert recorded_provider.calls[0].startswith(b"%PDF")


def test_invalid_json_challenge(
    recorded_client: TestClient,
    recorded_provider: RecordedModelProvider,
    sofia_auth: tuple[str, str],
) -> None:
    recorded_provider.select("invalid-json.txt")

    response = recorded_client.post(
        "/cvs/cv-meridian-diana/extracciones", auth=sofia_auth
    )

    assert response.status_code == 502
    assert response.json()["code"] == "provider_error"
    assert response.json()["message"] == "El proveedor devolvió una respuesta inválida."
    assert "Diana Ortiz" not in response.text
    assert "respuesta truncada" not in response.text
    assert len(recorded_provider.calls) == 1
