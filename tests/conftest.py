from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from criba_intake.api.dependencies import get_model_provider, get_repository, reset_dependencies
from criba_intake.core.config import Settings
from criba_intake.core.security import get_key_ring, user_by_name
from criba_intake.main import app
from criba_intake.providers.fake import FakeModelProvider
from criba_intake.repositories.memory import MemoryRepository
from tests.support.recorded_provider import RecordedModelProvider


@pytest.fixture
def settings() -> Settings:
    return Settings.from_env()


@pytest.fixture
def memory_repository(settings: Settings) -> MemoryRepository:
    return MemoryRepository(settings.data_dir)


@pytest.fixture
def fake_provider(settings: Settings) -> FakeModelProvider:
    return FakeModelProvider(settings.data_dir, chunk_delay_seconds=0)


@pytest.fixture
def recorded_provider() -> RecordedModelProvider:
    responses = Path(__file__).resolve().parents[1] / "data" / "fs10" / "model-responses"
    return RecordedModelProvider(responses)


@pytest.fixture
def client_factory(memory_repository: MemoryRepository):
    @contextmanager
    def build(provider: Any) -> Iterator[TestClient]:
        repository = memory_repository

        async def override_model_provider():
            try:
                yield provider
            finally:
                await provider.aclose()

        async def override_repository():
            yield repository

        app.dependency_overrides.clear()
        app.dependency_overrides[get_model_provider] = override_model_provider
        app.dependency_overrides[get_repository] = override_repository
        reset_dependencies()
        try:
            with TestClient(app) as test_client:
                yield test_client
        finally:
            app.dependency_overrides.clear()
            reset_dependencies()

    yield build
    app.dependency_overrides.clear()
    reset_dependencies()


@pytest.fixture
def client(client_factory, fake_provider: FakeModelProvider):
    with client_factory(fake_provider) as test_client:
        yield test_client


@pytest.fixture
def recorded_client(client_factory, recorded_provider: RecordedModelProvider):
    with client_factory(recorded_provider) as test_client:
        yield test_client


class BearerAuth:
    def __init__(self, username: str) -> None:
        user = user_by_name(username)
        assert user is not None
        self.token = get_key_ring().issue(user)

    def __call__(self, request):
        request.headers["Authorization"] = f"Bearer {self.token}"
        return request


@pytest.fixture
def sofia_auth() -> BearerAuth:
    return BearerAuth("sofia")


@pytest.fixture
def marcus_auth() -> BearerAuth:
    return BearerAuth("marcus")


@pytest.fixture
def read_only_auth() -> BearerAuth:
    return BearerAuth("solo_lectura")
