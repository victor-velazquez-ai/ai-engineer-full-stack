from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field


JobStatus = Literal["queued", "running", "waiting-retry", "succeeded", "failed"]


class JobRecord(BaseModel):
    id: str
    batch_id: str
    tenant_id: str
    kind: str = "cv-batch"
    idempotency_key: str
    status: JobStatus = "queued"
    total: int = Field(ge=1, le=500)
    completed: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    attempt: int = Field(default=0, ge=0)
    last_error_code: str | None = None
    cv_ids: list[str] = Field(default_factory=list)
    provider_calls: int = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class JobEvent(BaseModel):
    sequence: int
    event: str
    job_id: str
    status: JobStatus
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    completed: int = 0
    failed: int = 0
    attempt: int = 0
    error_code: str | None = None
    wait_ms: int | None = None
    cv_id: str | None = None
    simulation: bool = False


def idempotency_key(tenant_id: str, vacancy_id: str, file_sha256: str) -> str:
    material = f"{tenant_id}|{vacancy_id}|{file_sha256}".encode()
    return hashlib.sha256(material).hexdigest()


def batch_idempotency_key(tenant_id: str, references: list[tuple[str, str]]) -> str:
    keys = sorted(idempotency_key(tenant_id, vacancy_id, sha256) for vacancy_id, sha256 in references)
    return hashlib.sha256("|".join(keys).encode()).hexdigest()


def job_id_for(key: str) -> str:
    return f"job-{key[:20]}"

