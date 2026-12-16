from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Path, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field

from criba_intake.api.dependencies import get_repository
from criba_intake.api.errors import AppError
from criba_intake.core.security import RecruiterPrincipal, get_principal
from criba_intake.domain.models import ErrorResponse
from criba_intake.jobs.broker import BatchBroker
from criba_intake.jobs.dependencies import get_batch_broker, get_job_store
from criba_intake.jobs.models import JobRecord, batch_idempotency_key, job_id_for
from criba_intake.jobs.store import JobStore
from criba_intake.repositories.base import Repository


router = APIRouter(tags=["Trabajos asíncronos"])
JOB_ID_PATTERN = r"^job-[a-f0-9]{20}$"


class BatchCVRequest(BaseModel):
    cv_ids: list[str] = Field(min_length=1, max_length=500)


class AcceptedJob(BaseModel):
    job_id: str
    status: str
    status_url: str
    events_url: str


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    total: int
    completed: int
    failed: int
    attempt: int
    last_error_code: str | None


@router.post(
    "/lotes/cvs",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedJob,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def create_cv_batch(
    request: BatchCVRequest,
    principal: Annotated[RecruiterPrincipal, Depends(get_principal)],
    repository: Annotated[Repository, Depends(get_repository)],
    store: Annotated[JobStore, Depends(get_job_store)],
    broker: Annotated[BatchBroker, Depends(get_batch_broker)],
) -> AcceptedJob:
    records = []
    for cv_id in request.cv_ids:
        record = await repository.get_cv(cv_id, principal.tenant_id)
        if record is None:
            raise AppError(404, "not_found", "Recurso no encontrado.")
        records.append(record)
    key = batch_idempotency_key(
        principal.tenant_id,
        [(record.vacante_id, record.sha256) for record in records],
    )
    job_id = job_id_for(key)
    proposed = JobRecord(
        id=job_id,
        batch_id=job_id,
        tenant_id=principal.tenant_id,
        idempotency_key=key,
        total=len(records),
        cv_ids=[record.id for record in records],
    )
    reserved, created = await store.reserve(proposed)
    if created:
        broker.enqueue(reserved.id, proposed.cv_ids, principal.tenant_id)
    return AcceptedJob(
        job_id=reserved.id,
        status=reserved.status,
        status_url=f"/jobs/{reserved.id}",
        events_url=f"/jobs/{reserved.id}/eventos",
    )


async def _require_job(job_id: str, principal: RecruiterPrincipal, store: JobStore) -> JobRecord:
    job = await store.get(job_id, principal.tenant_id)
    if job is None:
        raise AppError(404, "not_found", "Recurso no encontrado.")
    return job


@router.get(
    "/jobs/{job_id}",
    response_model=JobStatusResponse,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def read_job(
    job_id: Annotated[str, Path(pattern=JOB_ID_PATTERN)],
    principal: Annotated[RecruiterPrincipal, Depends(get_principal)],
    store: Annotated[JobStore, Depends(get_job_store)],
) -> JobStatusResponse:
    job = await _require_job(job_id, principal, store)
    return JobStatusResponse(
        job_id=job.id,
        status=job.status,
        total=job.total,
        completed=job.completed,
        failed=job.failed,
        attempt=job.attempt,
        last_error_code=job.last_error_code,
    )


@router.get(
    "/jobs/{job_id}/eventos",
    response_class=EventSourceResponse,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def stream_job_events(
    job_id: Annotated[str, Path(pattern=JOB_ID_PATTERN)],
    principal: Annotated[RecruiterPrincipal, Depends(get_principal)],
    store: Annotated[JobStore, Depends(get_job_store)],
) -> AsyncIterator[ServerSentEvent]:
    await _require_job(job_id, principal, store)
    sent = 0
    for _ in range(300):
        events = await store.events(job_id)
        for item in events[sent:]:
            yield ServerSentEvent(event=item.event, id=str(item.sequence), data=item.model_dump(mode="json"))
        sent = len(events)
        job = await store.get(job_id, principal.tenant_id)
        if job is None or job.status in {"succeeded", "failed"}:
            return
        await asyncio.sleep(0.1)

