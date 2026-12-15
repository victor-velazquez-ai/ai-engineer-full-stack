from __future__ import annotations

from functools import lru_cache

from criba_intake.core.config import Settings
from criba_intake.repositories.memory import MemoryRepository


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()


@lru_cache
def get_repository() -> MemoryRepository:
    return MemoryRepository(get_settings().data_dir)


def reset_dependencies() -> None:
    get_repository.cache_clear()
    get_settings.cache_clear()
