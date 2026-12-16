from __future__ import annotations

import asyncio

import pytest


@pytest.mark.security
def test_repository_filters_tenant_before_any_future_ranking(memory_repository) -> None:
    meridian = asyncio.run(memory_repository.get_cv("cv-meridian-diana", "meridian-logistics"))
    northstar = asyncio.run(memory_repository.get_cv("cv-meridian-diana", "northstar-health"))
    hostile = asyncio.run(memory_repository.list_candidates("vac-meridian-ops-001' OR '1'='1", "meridian-logistics"))
    assert meridian is not None
    assert northstar is None
    assert hostile is None
