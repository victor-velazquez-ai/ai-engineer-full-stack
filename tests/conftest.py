from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from criba_intake.api.dependencies import reset_dependencies
from criba_intake.main import app


@pytest.fixture
def client():
    app.dependency_overrides.clear()
    reset_dependencies()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    reset_dependencies()


@pytest.fixture
def sofia_auth() -> tuple[str, str]:
    return ("sofia", "sofia1234")


@pytest.fixture
def marcus_auth() -> tuple[str, str]:
    return ("marcus", "marcus1234")
