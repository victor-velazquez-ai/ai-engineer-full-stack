import pytest
from pydantic import ValidationError

from criba_intake.domain.models import CVUploadMetadata, CandidateProfile


def test_models_forbid_extra_fields() -> None:
    with pytest.raises(ValidationError):
        CandidateProfile.model_validate(
            {
                "full_name": "Diana Ortiz",
                "email": "diana.ortiz@example.com",
                "phone": "+1-202-555-0101",
                "location": "Austin, TX",
                "current_title": "Operations Analyst",
                "years_experience": 5,
                "skills": ["Python"],
                "tenant_id": "el-cliente-no-elige-esto",
            }
        )


@pytest.mark.parametrize("vacante_id", ["meridian", "vac_MERIDIAN", "vac-meridian-"])
def test_vacancy_id_contract_rejects_invalid_values(vacante_id: str) -> None:
    with pytest.raises(ValidationError):
        CVUploadMetadata(vacante_id=vacante_id)
