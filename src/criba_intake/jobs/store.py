from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Protocol

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from criba_intake.jobs.models import JobEvent, JobRecord
from criba_intake.persistence.models import AsyncJob


class JobStore(Protocol):
    async def reserve(self, job: JobRecord) -> tuple[JobRecord, bool]: ...
    async def get(self, job_id: str, tenant_id: str | None = None) -> JobRecord | None: ...
    async def save(self, job: JobRecord, event: JobEvent | None = None) -> None: ...
    async def events(self, job_id: str) -> list[JobEvent]: ...
    async def aclose(self) -> None: ...


def event_for(job: JobRecord, event: str, **changes: object) -> JobEvent:
    return JobEvent(
        sequence=0,
        event=event,
        job_id=job.id,
        status=job.status,
        completed=job.completed,
        failed=job.failed,
        attempt=job.attempt,
        error_code=job.last_error_code,
        **changes,
    )


class MemoryJobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, JobRecord] = {}
        self._by_key: dict[tuple[str, str], str] = {}
        self._events: dict[str, list[JobEvent]] = {}
        self._lock = asyncio.Lock()

    async def reserve(self, job: JobRecord) -> tuple[JobRecord, bool]:
        async with self._lock:
            unique = (job.tenant_id, job.idempotency_key)
            existing_id = self._by_key.get(unique)
            if existing_id is not None:
                return self._jobs[existing_id].model_copy(deep=True), False
            self._by_key[unique] = job.id
            self._jobs[job.id] = job.model_copy(deep=True)
            self._events[job.id] = [event_for(job, "queued").model_copy(update={"sequence": 1})]
            return job.model_copy(deep=True), True

    async def get(self, job_id: str, tenant_id: str | None = None) -> JobRecord | None:
        job = self._jobs.get(job_id)
        if job is None or (tenant_id is not None and job.tenant_id != tenant_id):
            return None
        return job.model_copy(deep=True)

    async def save(self, job: JobRecord, event: JobEvent | None = None) -> None:
        job.updated_at = datetime.now(UTC)
        self._jobs[job.id] = job.model_copy(deep=True)
        if event is not None:
            items = self._events.setdefault(job.id, [])
            items.append(event.model_copy(update={"sequence": len(items) + 1}))

    async def events(self, job_id: str) -> list[JobEvent]:
        return [item.model_copy(deep=True) for item in self._events.get(job_id, [])]

    async def aclose(self) -> None:
        return None


class RedisJobStore:
    _RESERVE = """
    local existing = redis.call('GET', KEYS[1])
    if existing then return {existing, 0} end
    redis.call('SET', KEYS[1], ARGV[1])
    redis.call('SET', KEYS[2], ARGV[2])
    redis.call('RPUSH', KEYS[3], ARGV[3])
    return {ARGV[1], 1}
    """

    def __init__(self, client: Redis) -> None:
        self.client = client

    @staticmethod
    def _job_key(job_id: str) -> str:
        return f"criba:job:{job_id}"

    @staticmethod
    def _events_key(job_id: str) -> str:
        return f"criba:job:{job_id}:events"

    async def reserve(self, job: JobRecord) -> tuple[JobRecord, bool]:
        initial = event_for(job, "queued").model_copy(update={"sequence": 1})
        result = await self.client.eval(
            self._RESERVE,
            3,
            f"criba:idem:{job.tenant_id}:{job.idempotency_key}",
            self._job_key(job.id),
            self._events_key(job.id),
            job.id,
            job.model_dump_json(),
            initial.model_dump_json(),
        )
        found_id = result[0].decode() if isinstance(result[0], bytes) else str(result[0])
        created = bool(result[1])
        found = await self.get(found_id)
        if found is None:
            raise RuntimeError("La reserva atómica no dejó un trabajo legible")
        return found, created

    async def get(self, job_id: str, tenant_id: str | None = None) -> JobRecord | None:
        raw = await self.client.get(self._job_key(job_id))
        if raw is None:
            return None
        job = JobRecord.model_validate_json(raw)
        if tenant_id is not None and job.tenant_id != tenant_id:
            return None
        return job

    async def save(self, job: JobRecord, event: JobEvent | None = None) -> None:
        job.updated_at = datetime.now(UTC)
        async with self.client.pipeline(transaction=True) as pipeline:
            pipeline.set(self._job_key(job.id), job.model_dump_json())
            if event is not None:
                count = await self.client.llen(self._events_key(job.id))
                pipeline.rpush(
                    self._events_key(job.id),
                    event.model_copy(update={"sequence": count + 1}).model_dump_json(),
                )
            await pipeline.execute()

    async def events(self, job_id: str) -> list[JobEvent]:
        raw = await self.client.lrange(self._events_key(job_id), 0, -1)
        return [JobEvent.model_validate_json(item) for item in raw]

    async def aclose(self) -> None:
        await self.client.aclose()


class PostgresJobStore:
    """Postgres es la verdad durable; Redis sólo refleja el contrato de captura."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def _record(row: AsyncJob) -> JobRecord:
        return JobRecord(
            id=row.id,
            batch_id=row.batch_id,
            tenant_id=row.tenant_id,
            kind=row.kind,
            idempotency_key=row.idempotency_key,
            status=row.status,
            total=row.total,
            completed=row.completed,
            failed=row.failed,
            attempt=row.attempt,
            last_error_code=row.last_error_code,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    async def reserve(self, job: JobRecord) -> tuple[JobRecord, bool]:
        row = AsyncJob(**job.model_dump(exclude={"cv_ids", "provider_calls"}))
        try:
            async with self.session.begin():
                self.session.add(row)
            return self._record(row), True
        except IntegrityError:
            await self.session.rollback()
            existing = await self.session.scalar(
                select(AsyncJob).where(
                    AsyncJob.tenant_id == job.tenant_id,
                    AsyncJob.idempotency_key == job.idempotency_key,
                )
            )
            if existing is None:
                raise
            return self._record(existing), False

    async def get(self, job_id: str, tenant_id: str | None = None) -> JobRecord | None:
        query = select(AsyncJob).where(AsyncJob.id == job_id)
        if tenant_id is not None:
            query = query.where(AsyncJob.tenant_id == tenant_id)
        row = await self.session.scalar(query)
        return None if row is None else self._record(row)

    async def save(self, job: JobRecord, event: JobEvent | None = None) -> None:
        del event
        row = await self.session.get(AsyncJob, job.id)
        if row is None:
            raise KeyError(job.id)
        for field in ("status", "completed", "failed", "attempt", "last_error_code"):
            setattr(row, field, getattr(job, field))
        row.updated_at = datetime.now(UTC)
        await self.session.commit()

    async def events(self, job_id: str) -> list[JobEvent]:
        job = await self.get(job_id)
        return [] if job is None else [event_for(job, "snapshot").model_copy(update={"sequence": 1})]

    async def aclose(self) -> None:
        return None

