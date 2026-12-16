from __future__ import annotations

import asyncio

from criba_intake.jobs.models import JobRecord, batch_idempotency_key, idempotency_key, job_id_for
from criba_intake.jobs.store import MemoryJobStore
from criba_intake.providers.rate_limited import retry_wait_ms


def test_idempotency_key_is_stable_and_scoped() -> None:
    first = idempotency_key("meridian-logistics", "vac-meridian-ops-001", "abc")
    assert first == idempotency_key("meridian-logistics", "vac-meridian-ops-001", "abc")
    assert first != idempotency_key("northstar-health", "vac-meridian-ops-001", "abc")
    assert first != idempotency_key("meridian-logistics", "vac-other", "abc")


def test_retry_after_and_exponential_jitter_are_respected() -> None:
    assert retry_wait_ms(1, 1.0) == 1400
    assert retry_wait_ms(2, 1.0) == 2800
    assert retry_wait_ms(1, 2.0) == 2000


def test_memory_reservation_is_atomic() -> None:
    async def exercise() -> tuple[list[bool], set[str]]:
        store = MemoryJobStore()
        key = batch_idempotency_key("meridian-logistics", [("vac-1", "sha")])

        async def reserve(suffix: str):
            return await store.reserve(
                JobRecord(
                    id=job_id_for(key) + suffix,
                    batch_id="batch",
                    tenant_id="meridian-logistics",
                    idempotency_key=key,
                    total=1,
                )
            )

        results = await asyncio.gather(reserve(""), reserve("-duplicate"))
        return [created for _, created in results], {job.id for job, _ in results}

    created, ids = asyncio.run(exercise())
    assert sorted(created) == [False, True]
    assert len(ids) == 1

