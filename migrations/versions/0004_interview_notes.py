"""Notas de entrevista del reto FS2."""

from alembic import op
import sqlalchemy as sa


revision = "0004_interview_notes"
down_revision = "0003_feedback_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "interview_notes",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("tenant_id", sa.Text(), nullable=False),
        sa.Column("application_id", sa.Text(), nullable=False),
        sa.Column("author_username", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["application_id", "tenant_id"],
            ["applications.id", "applications.tenant_id"],
            name="fk_interview_notes_application_tenant",
        ),
    )


def downgrade() -> None:
    op.drop_table("interview_notes")
