"""Registra trabajos asíncronos e idempotencia de FS5."""

from alembic import op
import sqlalchemy as sa


revision = "0005_async_jobs"
down_revision = "0004_interview_notes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "async_jobs",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("batch_id", sa.Text(), nullable=False),
        sa.Column("tenant_id", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("completed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("attempt", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error_code", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_async_jobs_tenant"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_async_jobs_tenant_idempotency"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'waiting-retry', 'succeeded', 'failed')",
            name="ck_async_jobs_status",
        ),
        sa.CheckConstraint("total > 0", name="ck_async_jobs_total_positive"),
        sa.CheckConstraint(
            "completed >= 0 AND failed >= 0", name="ck_async_jobs_progress_nonnegative"
        ),
    )
    op.create_index("ix_async_jobs_tenant_status", "async_jobs", ["tenant_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_async_jobs_tenant_status", table_name="async_jobs")
    op.drop_table("async_jobs")

