from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HealthResponse(StrictModel):
    status: Literal["ok"]
    model_mode: Literal["fake", "openai"]


class CVUploadMetadata(StrictModel):
    vacante_id: str = Field(pattern=r"^vac-[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=80)


class CVRead(StrictModel):
    id: str
    tenant_id: str
    vacante_id: str
    filename: str
    content_type: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    status: Literal["new", "extracted"]


class CandidateProfile(StrictModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    phone: str = Field(min_length=7, max_length=32)
    location: str = Field(min_length=2, max_length=120)
    current_title: str = Field(min_length=2, max_length=120)
    years_experience: int = Field(ge=0, le=80)
    skills: list[str] = Field(min_length=1, max_length=30)

    @field_validator("email")
    @classmethod
    def validate_email_shape(cls, value: str) -> str:
        local, separator, domain = value.partition("@")
        if not separator or not local or "." not in domain:
            raise ValueError("email must contain a local part and a dotted domain")
        return value

    @field_validator("skills")
    @classmethod
    def normalize_skills(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values]
        if any(not value for value in cleaned):
            raise ValueError("skills cannot contain empty values")
        return cleaned


class ExtractionRead(StrictModel):
    id: str
    cv_id: str
    provider: Literal["fake", "openai"]
    model: str
    profile: CandidateProfile
    created_at: datetime


class CandidateRead(StrictModel):
    id: str
    full_name: str
    vacante_id: str
    stage: Literal["new"]


class ErrorResponse(StrictModel):
    code: str
    message: str
    request_id: str


class FieldCorrection(StrictModel):
    value: Any


class FieldEvidence(StrictModel):
    fragment: str
    filename: str
    label: Literal["CV sintético"] = "CV sintético"


class PanelVacancy(StrictModel):
    id: str
    title: str


class PanelCandidate(StrictModel):
    id: str
    full_name: str


class PanelCV(StrictModel):
    id: str
    filename: str
    sha256: str
    status: Literal["new", "extracted"]


class PanelExtraction(StrictModel):
    id: str
    provider: Literal["fake", "openai"]
    model: str
    profile: CandidateProfile
    original_profile: CandidateProfile
    evidence: dict[str, FieldEvidence]


class PanelFeedback(StrictModel):
    verdict: Literal["accepted", "corrected", "rejected"]
    reviewer_username: str
    corrected_profile: CandidateProfile | None
    reviewed_at: datetime


class PanelApplicationRead(StrictModel):
    id: str
    stage: Literal["new"]
    vacancy: PanelVacancy
    candidate: PanelCandidate
    cv: PanelCV
    extraction: PanelExtraction
    feedback: PanelFeedback | None
