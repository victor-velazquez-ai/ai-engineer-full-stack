from __future__ import annotations

from collections.abc import AsyncIterator
from functools import lru_cache
import os

from fastapi import Depends

from criba_intake.core.config import Settings
from criba_intake.domain.ports import ModelProvider
from criba_intake.providers.fake import FakeModelProvider
from criba_intake.providers.openai_provider import OpenAIModelProvider
from criba_intake.persistence.session import get_session_factory
from criba_intake.repositories.base import Repository
from criba_intake.repositories.memory import MemoryRepository
from criba_intake.repositories.sqlalchemy import SQLAlchemyRepository


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()


@lru_cache
def get_capture_repository() -> MemoryRepository:
    return MemoryRepository(get_settings().data_dir)


async def get_repository() -> AsyncIterator[Repository]:
    if os.environ.get("CRIBA_REPOSITORY", "postgres").lower() == "memory":
        yield get_capture_repository()
        return
    async with get_session_factory()() as session:
        try:
            yield SQLAlchemyRepository(session)
        except Exception:
            await session.rollback()
            raise
        finally:
            if session.in_transaction():
                await session.rollback()


async def get_model_provider(
    settings: Settings = Depends(get_settings, scope="lifespan"),
) -> AsyncIterator[ModelProvider]:
    provider: ModelProvider
    if settings.model_mode == "openai":
        provider = OpenAIModelProvider(settings)
    else:
        provider = FakeModelProvider(settings.data_dir)
    try:
        yield provider
    finally:
        await provider.aclose()


ModelProviderDependency = Depends(get_model_provider, scope="lifespan")


def reset_dependencies() -> None:
    get_settings.cache_clear()
    get_capture_repository.cache_clear()
