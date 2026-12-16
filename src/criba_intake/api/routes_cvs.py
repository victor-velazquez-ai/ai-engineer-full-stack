from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Path, UploadFile, status
from fastapi.sse import EventSourceResponse, ServerSentEvent

from criba_intake.api.dependencies import ModelProviderDependency, get_repository
from criba_intake.api.errors import AppError
from criba_intake.core.security import RecruiterPrincipal, get_principal
from criba_intake.domain.models import CVRead, CVUploadMetadata, ErrorResponse, ExtractionRead
from criba_intake.domain.ports import ModelProvider
from criba_intake.providers.errors import ProviderBadResponse, ProviderTimeout, ProviderUnavailable
from criba_intake.repositories.base import Repository


router = APIRouter(prefix="/cvs", tags=["CVs"])
MAX_PDF_BYTES = 2 * 1024 * 1024
CV_ID_PATTERN = r"^cv-[a-z0-9]+(?:-[a-z0-9]+)*$"


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=CVRead,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 413: {"model": ErrorResponse}, 415: {"model": ErrorResponse}},
)
async def create_cv(
    file: Annotated[UploadFile, File(description="CV SINTÉTICO en PDF")],
    vacante_id: Annotated[str, Form(pattern=r"^vac-[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=80)],
    principal: Annotated[RecruiterPrincipal, Depends(get_principal)],
    repository: Annotated[Repository, Depends(get_repository)],
) -> CVRead:
    metadata = CVUploadMetadata(vacante_id=vacante_id)
    if not await repository.vacancy_belongs_to(metadata.vacante_id, principal.tenant_id):
        raise AppError(404, "not_found", "Recurso no encontrado.")
    content = await file.read(MAX_PDF_BYTES + 1)
    if len(content) > MAX_PDF_BYTES:
        raise AppError(413, "pdf_too_large", "El PDF excede el máximo de 2 MiB.")
    if file.content_type != "application/pdf" or not content.startswith(b"%PDF"):
        raise AppError(415, "unsupported_media_type", "Se requiere un archivo PDF.")
    return await repository.create_cv(
        tenant_id=principal.tenant_id,
        vacante_id=metadata.vacante_id,
        filename=file.filename or "cv-sintetico.pdf",
        content_type=file.content_type,
        pdf=content,
    )


@router.get(
    "/{cv_id}",
    response_model=CVRead,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def read_cv(
    cv_id: Annotated[str, Path(pattern=CV_ID_PATTERN, max_length=80)],
    principal: Annotated[RecruiterPrincipal, Depends(get_principal)],
    repository: Annotated[Repository, Depends(get_repository)],
) -> CVRead:
    record = await repository.get_cv(cv_id, principal.tenant_id)
    if record is None:
        raise AppError(404, "not_found", "Recurso no encontrado.")
    return record


@router.post(
    "/{cv_id}/extracciones",
    status_code=status.HTTP_201_CREATED,
    response_model=ExtractionRead,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
)
async def extract_cv(
    cv_id: Annotated[str, Path(pattern=CV_ID_PATTERN, max_length=80)],
    principal: Annotated[RecruiterPrincipal, Depends(get_principal)],
    repository: Annotated[Repository, Depends(get_repository)],
    provider: Annotated[ModelProvider, ModelProviderDependency],
) -> ExtractionRead:
    record = await repository.get_cv(cv_id, principal.tenant_id)
    pdf = await repository.get_pdf(cv_id, principal.tenant_id)
    if record is None or pdf is None:
        raise AppError(404, "not_found", "Recurso no encontrado.")
    try:
        profile = await provider.extract_profile(pdf)
    except ProviderTimeout:
        raise AppError(504, "provider_timeout", "El proveedor no respondió a tiempo.") from None
    except ProviderUnavailable:
        raise AppError(503, "provider_unavailable", "El proveedor no está disponible.") from None
    except ProviderBadResponse:
        raise AppError(502, "provider_error", "El proveedor devolvió una respuesta inválida.") from None
    extraction = ExtractionRead(
        id=f"ext-{record.id}",
        cv_id=record.id,
        provider=provider.provider_name,
        model=provider.model_id,
        profile=profile,
        created_at=datetime.now(UTC),
    )
    await repository.save_extraction(extraction)
    return extraction


async def require_extraction(
    cv_id: Annotated[str, Path(pattern=CV_ID_PATTERN, max_length=80)],
    principal: Annotated[RecruiterPrincipal, Depends(get_principal)],
    repository: Annotated[Repository, Depends(get_repository)],
) -> ExtractionRead:
    extraction = await repository.get_extraction(cv_id, principal.tenant_id)
    if extraction is None:
        raise AppError(404, "not_found", "Recurso no encontrado.")
    return extraction


@router.get(
    "/{cv_id}/resumen/stream",
    response_class=EventSourceResponse,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def stream_cv_summary(
    extraction: Annotated[ExtractionRead, Depends(require_extraction)],
    provider: Annotated[ModelProvider, ModelProviderDependency],
) -> AsyncIterator[ServerSentEvent]:
    yield ServerSentEvent(
        event="meta",
        data={"provider": provider.provider_name, "model": provider.model_id},
    )
    try:
        async for chunk in provider.stream_summary(extraction.profile):
            yield ServerSentEvent(event="delta", data={"text": chunk})
    except ProviderTimeout:
        yield ServerSentEvent(event="error", data={"code": "provider_timeout", "message": "El proveedor no respondió a tiempo."})
        return
    except ProviderUnavailable:
        yield ServerSentEvent(event="error", data={"code": "provider_unavailable", "message": "El proveedor no está disponible."})
        return
    except ProviderBadResponse:
        yield ServerSentEvent(event="error", data={"code": "provider_error", "message": "El stream terminó con un error."})
        return
    yield ServerSentEvent(event="done", data={"complete": True})
