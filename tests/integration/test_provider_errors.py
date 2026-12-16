from collections.abc import AsyncIterator

from fastapi.testclient import TestClient

from criba_intake.api.dependencies import get_model_provider, get_repository, reset_dependencies
from criba_intake.core.config import Settings
from criba_intake.domain.models import CandidateProfile
from criba_intake.main import app
from criba_intake.providers.errors import ProviderTimeout
from criba_intake.repositories.memory import MemoryRepository


class TimeoutProvider:
    provider_name = "fake"
    model_id = "fake-timeout"

    async def extract_profile(self, pdf: bytes) -> CandidateProfile:
        del pdf
        raise ProviderTimeout("simulado")

    async def stream_summary(self, profile: CandidateProfile) -> AsyncIterator[str]:
        del profile
        raise ProviderTimeout("simulado")
        yield ""

    async def aclose(self) -> None:
        return None


async def timeout_provider_override():
    yield TimeoutProvider()


def test_timeout_is_sanitized_504(sofia_auth) -> None:
    reset_dependencies()
    repository = MemoryRepository(Settings.from_env().data_dir)

    async def repository_override():
        yield repository

    app.dependency_overrides[get_model_provider] = timeout_provider_override
    app.dependency_overrides[get_repository] = repository_override
    try:
        with TestClient(app) as client:
            response = client.post("/cvs/cv-meridian-diana/extracciones", auth=sofia_auth)
            assert response.status_code == 504
            assert response.json()["code"] == "provider_timeout"
            assert "simulado" not in response.text
    finally:
        app.dependency_overrides.clear()
        reset_dependencies()
