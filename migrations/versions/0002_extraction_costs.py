"""Tokens y costos exactos de extracción."""

from alembic import op
import sqlalchemy as sa


revision = "0002_extraction_costs"
down_revision = "0001_schema_base"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("extractions", sa.Column("input_tokens", sa.Integer(), nullable=False))
    op.add_column("extractions", sa.Column("output_tokens", sa.Integer(), nullable=False))
    op.add_column("extractions", sa.Column("cost_usd", sa.Numeric(12, 8), nullable=False))
    op.create_check_constraint("ck_extractions_cost_nonnegative", "extractions", "cost_usd >= 0")


def downgrade() -> None:
    op.drop_constraint("ck_extractions_cost_nonnegative", "extractions", type_="check")
    op.drop_column("extractions", "cost_usd")
    op.drop_column("extractions", "output_tokens")
    op.drop_column("extractions", "input_tokens")

