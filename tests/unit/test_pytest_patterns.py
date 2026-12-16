from __future__ import annotations

import pytest
from pydantic import ValidationError

from criba_intake.domain.models import CVUploadMetadata, CandidateProfile


@pytest.mark.parametrize(
    ("vacancy_id", "is_valid"),
    [
        pytest.param("vac-meridian-ops-001", True, id="valida"),
        pytest.param("meridian", False, id="sin-prefijo"),
        pytest.param("vac_MERIDIAN", False, id="guion-y-mayusculas"),
        pytest.param("vac-meridian-", False, id="guion-final"),
    ],
)
def test_vacancy_id_contract(vacancy_id: str, is_valid: bool) -> None:
    if is_valid:
        assert CVUploadMetadata(vacante_id=vacancy_id).vacante_id == vacancy_id
    else:
        with pytest.raises(ValidationError):
            CVUploadMetadata(vacante_id=vacancy_id)


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        pytest.param("email", "sin-arroba.example.com", id="correo"),
        pytest.param("years_experience", -1, id="experiencia-negativa"),
        pytest.param("skills", [], id="habilidades-vacias"),
        pytest.param("current_title", "", id="puesto-vacio"),
    ],
)
def test_profile_contract_rejects_invalid_fields(field: str, invalid_value: object) -> None:
    valid = {
        "full_name": "Diana Ortiz",
        "email": "diana.ortiz@example.com",
        "phone": "+1-202-555-0101",
        "location": "Austin, TX",
        "current_title": "Operations Analyst",
        "years_experience": 5,
        "skills": ["Python", "SQL", "FastAPI"],
    }

    with pytest.raises(ValidationError):
        CandidateProfile.model_validate(valid | {field: invalid_value})
