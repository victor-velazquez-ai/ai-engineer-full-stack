from decimal import Decimal
from pathlib import Path

from sqlalchemy import Numeric, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from criba_intake.persistence.models import Base, Extraction


def test_exact_fs2_tables_are_mapped() -> None:
    assert set(Base.metadata.tables) == {
        "tenants",
        "vacancies",
        "candidates",
        "cvs",
        "applications",
        "extractions",
        "extraction_feedback",
        "interview_notes",
        "async_jobs",
    }


def test_cost_uses_exact_numeric() -> None:
    cost_type = Extraction.__table__.c.cost_usd.type
    assert isinstance(cost_type, Numeric)
    assert (cost_type.precision, cost_type.scale) == (12, 8)
    assert Extraction(cost_usd=Decimal("0.00032700"))


def test_modern_sqlalchemy_api_is_available() -> None:
    assert DeclarativeBase and Mapped and mapped_column and AsyncSession and select


def test_all_migrations_have_upgrade_and_downgrade() -> None:
    root = Path(__file__).resolve().parents[2]
    migrations = sorted((root / "migrations" / "versions").glob("000[1-3]_*.py"))
    assert [path.stem for path in migrations] == [
        "0001_schema_base",
        "0002_extraction_costs",
        "0003_feedback_indexes",
    ]
    for migration in migrations:
        source = migration.read_text(encoding="utf-8")
        assert "def upgrade()" in source
        assert "def downgrade()" in source

