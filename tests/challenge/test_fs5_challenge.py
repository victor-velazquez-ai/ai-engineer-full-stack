import asyncio

import pytest

from criba_intake.jobs.broker import RecordingBatchBroker
from criba_intake.jobs.dependencies import get_batch_broker, get_job_store
from criba_intake.jobs.models import batch_idempotency_key
from criba_intake.jobs.store import MemoryJobStore
from criba_intake.main import app

@pytest.mark.challenge
@pytest.mark.fs5_challenge
def test_duplicate_upload_has_one_job_and_one_provider_call(
    client, memory_repository, sofia_auth
) -> None:
    store = MemoryJobStore()
    broker = RecordingBatchBroker()

    async def job_store_override():
        yield store

    app.dependency_overrides[get_job_store] = job_store_override
    app.dependency_overrides[get_batch_broker] = lambda: broker
    try:
        payload = {"cv_ids": ["cv-meridian-diana"]}
        first = client.post("/lotes/cvs", json=payload, auth=sofia_auth)
        second = client.post("/lotes/cvs", json=payload, auth=sofia_auth)
        expected_key = batch_idempotency_key(
            "meridian-logistics",
            [("vac-meridian-ops-001", memory_repository._cvs["cv-meridian-diana"].record.sha256)],
        )
        saved = asyncio.run(store.get(first.json()["job_id"]))
        events = asyncio.run(store.events(first.json()["job_id"]))

        assert first.status_code == second.status_code == 202
        assert first.json()["job_id"] == second.json()["job_id"]
        assert saved is not None and saved.idempotency_key == expected_key
        assert len(events) == 1 and events[0].event == "queued"
        assert len(broker.messages) == 1
    finally:
        app.dependency_overrides.pop(get_job_store, None)
        app.dependency_overrides.pop(get_batch_broker, None)

