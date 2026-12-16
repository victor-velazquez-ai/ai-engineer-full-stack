"""Feedback de revisión e índices de consultas docentes."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0003_feedback_indexes"
down_revision = "0002_extraction_costs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_vacancies_tenant_status", "vacancies", ["tenant_id", "status"])
    op.create_index(
        "ix_applications_tenant_vacancy", "applications", ["tenant_id", "vacancy_id"]
    )
    op.create_table(
        "extraction_feedback",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("tenant_id", sa.Text(), nullable=False),
        sa.Column("extraction_id", sa.Text(), nullable=False),
        sa.Column("reviewer_username", sa.Text(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("corrected_profile", postgresql.JSONB(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["extraction_id", "tenant_id"],
            ["extractions.id", "extractions.tenant_id"],
            name="fk_feedback_extraction_tenant",
        ),
        sa.UniqueConstraint("extraction_id", name="uq_feedback_extraction"),
        sa.CheckConstraint(
            "verdict IN ('accepted', 'corrected', 'rejected')", name="ck_feedback_verdict"
        ),
    )
    op.create_index(
        "ix_feedback_tenant_verdict", "extraction_feedback", ["tenant_id", "verdict"]
    )


def downgrade() -> None:
    op.drop_index("ix_feedback_tenant_verdict", table_name="extraction_feedback")
    op.drop_table("extraction_feedback")
    op.drop_index("ix_applications_tenant_vacancy", table_name="applications")
    op.drop_index("ix_vacancies_tenant_status", table_name="vacancies")

