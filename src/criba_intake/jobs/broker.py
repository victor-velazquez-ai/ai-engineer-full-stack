from __future__ import annotations

from typing import Protocol


class BatchBroker(Protocol):
    def enqueue(self, job_id: str, cv_ids: list[str], tenant_id: str) -> None: ...


class DramatiqBatchBroker:
    def enqueue(self, job_id: str, cv_ids: list[str], tenant_id: str) -> None:
        from criba_intake.jobs.actors import process_cv

        for cv_id in cv_ids:
            process_cv.send(job_id, cv_id, tenant_id)


class RecordingBatchBroker:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str, str]] = []

    def enqueue(self, job_id: str, cv_ids: list[str], tenant_id: str) -> None:
        for cv_id in cv_ids:
            self.messages.append((job_id, cv_id, tenant_id))

