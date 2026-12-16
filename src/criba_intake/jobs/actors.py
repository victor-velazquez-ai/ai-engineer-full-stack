from __future__ import annotations

import asyncio
import os
import time

import dramatiq
import httpx
from dramatiq.brokers.redis import RedisBroker
from dramatiq.middleware import CurrentMessage
from redis.asyncio import Redis
from redis import Redis as SyncRedis

from criba_intake.jobs.store import RedisJobStore, event_for
from criba_intake.jobs.notifications import deliver_webhook
from criba_intake.providers.rate_limited import retry_wait_ms


class ProviderRetriesExhausted(Exception):
    pass


redis_url = os.environ.get("CRIBA_REDIS_URL", "redis://127.0.0.1:56379/0")
broker = RedisBroker(url=redis_url)
broker.add_middleware(CurrentMessage())
dramatiq.set_broker(broker)


@dramatiq.actor(queue_name="cvs")
def container_probe(marker: str = "criba:worker:prueba") -> None:
    """Trabajo mínimo para comprobar que el proceso consume de Redis."""

    client = SyncRedis.from_url(redis_url)
    try:
        client.set(marker, str(time.time()), ex=60)
    finally:
        client.close()


def _retry_only_rate_limits(retries: int, exception: BaseException) -> bool:
    del retries
    return isinstance(exception, dramatiq.Retry)


async def _update(job_id: str, cv_id: str, attempt: int, response_status: int, wait_ms: int | None) -> None:
    store = RedisJobStore(Redis.from_url(redis_url))
    try:
        async with store.client.lock(f"criba:job:{job_id}:lock", timeout=10, blocking_timeout=5):
            job = await store.get(job_id)
            if job is None:
                raise KeyError(job_id)
            job.attempt = max(job.attempt, attempt)
            job.provider_calls += 1
            if response_status == 429:
                job.last_error_code = "429"
                if attempt < 3:
                    job.status = "waiting-retry"
                    await store.save(
                        job,
                        event_for(
                            job,
                            "retry-scheduled",
                            cv_id=cv_id,
                            wait_ms=wait_ms,
                            simulation=True,
                        ),
                    )
                else:
                    job.failed += 1
                    job.status = "failed"
                    await store.save(
                        job,
                        event_for(job, "dead-lettered", cv_id=cv_id, simulation=True),
                    )
                return
            job.completed += 1
            job.last_error_code = None
            job.status = "succeeded" if job.completed + job.failed >= job.total else "running"
            await store.save(job, event_for(job, "completed", cv_id=cv_id, simulation=True))
    finally:
        await store.aclose()


@dramatiq.actor(
    queue_name="cvs",
    max_retries=2,
    min_backoff=1000,
    max_backoff=5000,
    retry_when=_retry_only_rate_limits,
)
def process_cv(job_id: str, cv_id: str, tenant_id: str) -> None:
    """El mensaje contiene ids, nunca el PDF ni secretos."""

    del tenant_id
    message = CurrentMessage.get_current_message()
    retries = int(message.options.get("retries", 0)) if message is not None else 0
    attempt = retries + 1
    provider_url = os.environ.get("CRIBA_FAKE_PROVIDER_URL", "http://127.0.0.1:58081/extract")
    try:
        response = httpx.post(provider_url, json={"cv_id": cv_id}, timeout=5.0)
    except httpx.HTTPError as exc:
        raise RuntimeError("Proveedor falso local no disponible") from exc
    if response.status_code == 429:
        retry_after = float(response.headers.get("Retry-After", "1"))
        wait_ms = retry_wait_ms(attempt, retry_after)
        asyncio.run(_update(job_id, cv_id, attempt, 429, wait_ms))
        if attempt < 3:
            raise dramatiq.Retry("429 · SIMULACIÓN", delay=wait_ms)
        raise ProviderRetriesExhausted("429 agotado; mensaje enviado a fallidos")
    response.raise_for_status()
    asyncio.run(_update(job_id, cv_id, attempt, response.status_code, None))
    webhook_url = os.environ.get("CRIBA_WEBHOOK_URL")
    if webhook_url:
        delivered = deliver_webhook(
            webhook_url,
            {"event": "job.cv.completed", "job_id": job_id, "cv_id": cv_id},
            os.environ.get("CRIBA_WEBHOOK_SECRET", "local-capture-secret"),
        )
        delivered.raise_for_status()

