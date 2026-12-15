from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from criba_intake.api.dependencies import get_repository
from criba_intake.api.errors import AppError
from criba_intake.core.security import RecruiterPrincipal, get_principal
from criba_intake.domain.models import CandidateRead, ErrorResponse
from criba_intake.repositories.memory import MemoryRepository


router = APIRouter(prefix="/vacantes", tags=["vacantes"])


@router.get(
    "/{vacante_id}/candidatos",
    response_model=list[CandidateRead],
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def list_candidates_challenge(
    vacante_id: Annotated[str, Path(pattern=r"^vac-[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=80)],
    principal: Annotated[RecruiterPrincipal, Depends(get_principal)],
    repository: Annotated[MemoryRepository, Depends(get_repository)],
) -> list[CandidateRead]:
    candidates = repository.list_candidates(vacante_id, principal.tenant_id)
    if candidates is None:
        raise AppError(404, "not_found", "Recurso no encontrado.")
    return candidates
