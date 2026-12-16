from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest

from criba_intake.persistence import models
from criba_intake.persistence.session import get_session_factory
from criba_intake.repositories.sqlalchemy import SQLAlchemyRepository


pytestmark = [pytest.mark.challenge, pytest.mark.postgres]


def test_interview_notes_migration_is_present() -> None:
    assert hasattr(models, "InterviewNote"), "Reto: agrega InterviewNote y su migración"


def test_cost_query_is_tenant_scoped() -> None:
    async def scenario() -> None:
        async with get_session_factory()() as session:
            repository = SQLAlchemyRepository(session)
            query = getattr(repository, "tenant_extraction_cost", None)
            assert query is not None, "Reto: implementa tenant_extraction_cost"
            assert await query("meridian-logistics") == Decimal("0.00067100")
            assert await query("northstar-health") == Decimal("0.00031600")

    asyncio.run(scenario())

