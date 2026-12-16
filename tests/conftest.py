from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from criba_intake.api.dependencies import get_model_provider, get_repository, reset_dependencies
from criba_intake.core.config import Settings
from criba_intake.main import app
from criba_intake.providers.fake import FakeModelProvider
from criba_intake.repositories.memory import MemoryRepository


@pytest.fixture
def client():
    provider = FakeModelProvider(Settings.from_env().data_dir, chunk_delay_seconds=0)
    repository = MemoryRepository(Settings.from_env().data_dir)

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


@pytest.fixture
def sofia_auth() -> tuple[str, str]:
    return ("sofia", "sofia1234")


@pytest.fixture
def marcus_auth() -> tuple[str, str]:
    return ("marcus", "marcus1234")
