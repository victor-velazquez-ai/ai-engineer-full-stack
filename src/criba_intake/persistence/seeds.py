from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from criba_intake.core.config import REPO_ROOT
from criba_intake.persistence.models import (
    Application,
    CV,
    Candidate,
    Extraction,
    ExtractionFeedback,
    Tenant,
    Vacancy,
)


SEED_TIME = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
SYNTHETIC_COSTS = {
    "Diana Ortiz": (2360, 182, Decimal("0.00032700")),
    "Maya Chen": (2490, 190, Decimal("0.00034400")),
    "Omar Haddad": (2280, 176, Decimal("0.00031600")),
}
REVIEWERS = {"meridian-logistics": "sofia", "northstar-health": "marcus"}


async def _insert_missing(session: AsyncSession, model: type, rows: list[dict]) -> None:
    if rows:
        await session.execute(insert(model).values(rows).on_conflict_do_nothing())


async def seed_database(session: AsyncSession, *, data_dir: Path | None = None) -> None:
    """Carga únicamente datos sintéticos deterministas y es idempotente."""
    source_dir = data_dir or REPO_ROOT / "data" / "fs1"
    gold = json.loads((source_dir / "gold.json").read_text(encoding="utf-8"))
    upload_dir = REPO_ROOT / ".cache" / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    await _insert_missing(
        session,
        Tenant,
        [
            {
                "id": "meridian-logistics",
                "slug": "meridian-logistics",
                "name": "Meridian Logistics",
                "created_at": SEED_TIME,
            },
            {
                "id": "northstar-health",
                "slug": "northstar-health",
                "name": "Northstar Health",
                "created_at": SEED_TIME,
            },
        ],
    )
    await _insert_missing(
        session,
        Vacancy,
        [
            {
                "id": "vac-meridian-ops-001",
                "tenant_id": "meridian-logistics",
                "title": "Operations Analyst",
                "status": "open",
                "created_at": SEED_TIME,
            },
            {
                "id": "vac-northstar-data-001",
                "tenant_id": "northstar-health",
                "title": "Clinical Data Engineer",
                "status": "open",
                "created_at": SEED_TIME,
            },
        ],
    )

    candidates: list[dict] = []
    cvs: list[dict] = []
    applications: list[dict] = []
    extractions: list[dict] = []
    feedback: list[dict] = []
    for sha256, item in gold["documents"].items():
        profile = item["profile"]
        short_name = profile["full_name"].split()[0].lower()
        tenant_short = item["tenant_id"].split("-")[0]
        candidate_id = f"cand-{tenant_short}-{short_name}"
        application_id = f"app-{tenant_short}-{short_name}"
        extraction_id = f"ext-{item['cv_id']}"
        storage_path = upload_dir / f"{sha256}.pdf"
        if not storage_path.exists():
            shutil.copyfile(source_dir / item["filename"], storage_path)
        candidates.append(
            {
                "id": candidate_id,
                "tenant_id": item["tenant_id"],
                **profile,
                "created_at": SEED_TIME,
            }
        )
        cvs.append(
            {
                "id": item["cv_id"],
                "tenant_id": item["tenant_id"],
                "vacancy_id": item["vacante_id"],
                "filename": item["filename"],
                "content_type": "application/pdf",
                "sha256": sha256,
                "storage_key": f".cache/uploads/{sha256}.pdf",
                "status": "extracted",
                "created_at": SEED_TIME,
            }
        )
        applications.append(
            {
                "id": application_id,
                "tenant_id": item["tenant_id"],
                "vacancy_id": item["vacante_id"],
                "candidate_id": candidate_id,
                "stage": "new",
                "created_at": SEED_TIME,
            }
        )
        input_tokens, output_tokens, cost_usd = SYNTHETIC_COSTS[profile["full_name"]]
        extractions.append(
            {
                "id": extraction_id,
                "tenant_id": item["tenant_id"],
                "cv_id": item["cv_id"],
                "provider": "fake",
                "model": "fake-sha256-v1",
                "profile": profile,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": cost_usd,
                "created_at": SEED_TIME,
            }
        )
        verdict = "corrected" if profile["full_name"] == "Diana Ortiz" else "accepted"
        feedback.append(
            {
                "id": f"feedback-{tenant_short}-{short_name}",
                "tenant_id": item["tenant_id"],
                "extraction_id": extraction_id,
                "reviewer_username": REVIEWERS[item["tenant_id"]],
                "verdict": verdict,
                "corrected_profile": profile if verdict == "corrected" else None,
                "note": "Datos sintéticos para el curso FS2.",
                "created_at": SEED_TIME,
            }
        )

    await _insert_missing(session, Candidate, candidates)
    await _insert_missing(session, CV, cvs)
    await _insert_missing(session, Application, applications)
    await _insert_missing(session, Extraction, extractions)
    await _insert_missing(session, ExtractionFeedback, feedback)


async def seed_with_new_session() -> None:
    from criba_intake.persistence.session import get_session_factory

    async with get_session_factory()() as session, session.begin():
        await seed_database(session)

