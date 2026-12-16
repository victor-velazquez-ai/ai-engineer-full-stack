from __future__ import annotations

import os
from collections.abc import AsyncIterator

from redis.asyncio import Redis

from criba_intake.jobs.broker import BatchBroker, DramatiqBatchBroker
from criba_intake.jobs.store import JobStore, MemoryJobStore, PostgresJobStore, RedisJobStore
from criba_intake.persistence.session import get_session_factory


_memory_store = MemoryJobStore()


async def get_job_store() -> AsyncIterator[JobStore]:
    backend = os.environ.get("CRIBA_JOB_STORE", "postgres").lower()
    if backend == "memory":
        yield _memory_store
        return
    if backend == "redis":
        store = RedisJobStore(Redis.from_url(os.environ.get("CRIBA_REDIS_URL", "redis://127.0.0.1:56379/0")))
        try:
            yield store
        finally:
            await store.aclose()
        return
    async with get_session_factory()() as session:
        yield PostgresJobStore(session)


def get_batch_broker() -> BatchBroker:
    return DramatiqBatchBroker()

