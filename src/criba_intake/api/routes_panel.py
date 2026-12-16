from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from criba_intake.api.dependencies import get_repository
from criba_intake.api.errors import AppError
from criba_intake.core.security import RecruiterPrincipal, get_principal
from criba_intake.domain.models import (
    CandidateProfile,
    ErrorResponse,
    FieldCorrection,
    PanelApplicationRead,
)
from criba_intake.repositories.base import Repository


router = APIRouter(prefix="/panel", tags=["Panel FS3"])
FIELD_PATTERN = r"^(full_name|email|phone|location|current_title|years_experience|skills)$"


@router.get(
    "/postulaciones",
    response_model=list[PanelApplicationRead],
    responses={401: {"model": ErrorResponse}},
)
async def list_panel_applications(
    principal: Annotated[RecruiterPrincipal, Depends(get_principal)],
    repository: Annotated[Repository, Depends(get_repository)],
) -> list[PanelApplicationRead]:
    return await repository.list_panel_applications(principal.tenant_id)


@router.patch(
    "/extracciones/{extraction_id}/campos/{field}",
    response_model=CandidateProfile,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def correct_extraction_field(
    correction: FieldCorrection,
    extraction_id: Annotated[str, Path(pattern=r"^ext-[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)],
    field: Annotated[str, Path(pattern=FIELD_PATTERN)],
    principal: Annotated[RecruiterPrincipal, Depends(get_principal)],
    repository: Annotated[Repository, Depends(get_repository)],
) -> CandidateProfile:
    value = correction.value
    valid_type = (
        type(value) is int
        if field == "years_experience"
        else isinstance(value, list) and all(isinstance(item, str) for item in value)
        if field == "skills"
        else isinstance(value, str)
    )
    if not valid_type:
        raise AppError(422, "validation_error", "La solicitud no cumple el contrato.")
    try:
        profile = await repository.correct_extraction_field(
            extraction_id,
            principal.tenant_id,
            principal.username,
            field,
            value,
        )
    except ValueError:
        raise AppError(422, "validation_error", "La solicitud no cumple el contrato.") from None
    if profile is None:
        raise AppError(404, "not_found", "Recurso no encontrado.")
    return profile
