from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from criba_intake.persistence.models import Extraction
from criba_intake.persistence.session import get_session_factory
from criba_intake.repositories.sqlalchemy import SQLAlchemyRepository


pytestmark = pytest.mark.postgres


def test_repository_keeps_candidates_inside_tenant() -> None:
    async def scenario() -> None:
        async with get_session_factory()() as session:
            repository = SQLAlchemyRepository(session)
            meridian = await repository.list_candidates(
                "vac-meridian-ops-001", "meridian-logistics"
            )
            hidden = await repository.list_candidates(
                "vac-meridian-ops-001", "northstar-health"
            )
        assert [item.full_name for item in meridian or []] == ["Diana Ortiz", "Maya Chen"]
        assert hidden is None

    asyncio.run(scenario())


def test_seed_costs_are_exact_decimals() -> None:
    async def scenario() -> dict[str, Decimal]:
        async with get_session_factory()() as session:
            rows = (
                await session.execute(
                    select(Extraction.tenant_id, func.sum(Extraction.cost_usd)).group_by(
                        Extraction.tenant_id
                    )
                )
            ).all()
            return dict(rows)

    assert asyncio.run(scenario()) == {
        "meridian-logistics": Decimal("0.00067100"),
        "northstar-health": Decimal("0.00031600"),
    }

