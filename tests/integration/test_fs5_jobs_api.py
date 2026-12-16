from __future__ import annotations

from criba_intake.api.dependencies import get_repository
from criba_intake.jobs.broker import RecordingBatchBroker
from criba_intake.jobs.dependencies import get_batch_broker, get_job_store
from criba_intake.jobs.store import MemoryJobStore
from criba_intake.main import app


def test_batch_returns_202_status_urls_and_hides_other_tenant(client, memory_repository, sofia_auth, marcus_auth) -> None:
    store = MemoryJobStore()
    broker = RecordingBatchBroker()

    async def job_store_override():
        yield store

    app.dependency_overrides[get_job_store] = job_store_override
    app.dependency_overrides[get_batch_broker] = lambda: broker
    try:
        response = client.post("/lotes/cvs", json={"cv_ids": ["cv-meridian-diana"]}, auth=sofia_auth)
        assert response.status_code == 202
        body = response.json()
        assert body["status"] == "queued"
        assert body["status_url"] == f"/jobs/{body['job_id']}"
        assert body["events_url"] == f"/jobs/{body['job_id']}/eventos"
        assert client.get(body["status_url"], auth=sofia_auth).status_code == 200
        assert client.get(body["status_url"], auth=marcus_auth).status_code == 404
        assert broker.messages == [(body["job_id"], "cv-meridian-diana", "meridian-logistics")]
    finally:
        app.dependency_overrides.pop(get_job_store, None)
        app.dependency_overrides.pop(get_batch_broker, None)


def test_duplicate_batch_returns_one_job_and_sends_once(client, sofia_auth) -> None:
    store = MemoryJobStore()
    broker = RecordingBatchBroker()

    async def job_store_override():
        yield store

    app.dependency_overrides[get_job_store] = job_store_override
    app.dependency_overrides[get_batch_broker] = lambda: broker
    try:
        request = {"cv_ids": ["cv-meridian-diana"]}
        first = client.post("/lotes/cvs", json=request, auth=sofia_auth)
        second = client.post("/lotes/cvs", json=request, auth=sofia_auth)
        assert first.status_code == second.status_code == 202
        assert first.json()["job_id"] == second.json()["job_id"]
        assert len(broker.messages) == 1
    finally:
        app.dependency_overrides.pop(get_job_store, None)
        app.dependency_overrides.pop(get_batch_broker, None)

