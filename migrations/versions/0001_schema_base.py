"""Esquema base multiempresa."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0001_schema_base"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("slug", name="uq_tenants_slug"),
    )
    op.create_table(
        "vacancies",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("tenant_id", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_vacancies_tenant"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_vacancies_id_tenant"),
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_vacancies_status"),
    )
    op.create_table(
        "candidates",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("tenant_id", sa.Text(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("phone", sa.Text(), nullable=False),
        sa.Column("location", sa.Text(), nullable=False),
        sa.Column("current_title", sa.Text(), nullable=False),
        sa.Column("years_experience", sa.Integer(), nullable=False),
        sa.Column("skills", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_candidates_tenant"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_candidates_id_tenant"),
    )
    op.create_table(
        "cvs",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("tenant_id", sa.Text(), nullable=False),
        sa.Column("vacancy_id", sa.Text(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["vacancy_id", "tenant_id"],
            ["vacancies.id", "vacancies.tenant_id"],
            name="fk_cvs_vacancy_tenant",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_cvs_id_tenant"),
        sa.UniqueConstraint("tenant_id", "sha256", "vacancy_id", name="uq_cvs_tenant_sha_vacancy"),
        sa.CheckConstraint("status IN ('new', 'extracted')", name="ck_cvs_status"),
    )
    op.create_table(
        "applications",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("tenant_id", sa.Text(), nullable=False),
        sa.Column("vacancy_id", sa.Text(), nullable=False),
        sa.Column("candidate_id", sa.Text(), nullable=False),
        sa.Column("stage", sa.Text(), server_default="new", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["vacancy_id", "tenant_id"],
            ["vacancies.id", "vacancies.tenant_id"],
            name="fk_applications_vacancy_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id", "tenant_id"],
            ["candidates.id", "candidates.tenant_id"],
            name="fk_applications_candidate_tenant",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_applications_id_tenant"),
        sa.UniqueConstraint(
            "tenant_id", "vacancy_id", "candidate_id",
            name="uq_applications_tenant_vacancy_candidate",
        ),
        sa.CheckConstraint("stage = 'new'", name="ck_applications_stage"),
    )
    op.create_table(
        "extractions",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("tenant_id", sa.Text(), nullable=False),
        sa.Column("cv_id", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("profile", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["cv_id", "tenant_id"], ["cvs.id", "cvs.tenant_id"],
            name="fk_extractions_cv_tenant",
        ),
        sa.UniqueConstraint("id", "tenant_id", name="uq_extractions_id_tenant"),
        sa.UniqueConstraint("cv_id", name="uq_extractions_cv"),
    )


def downgrade() -> None:
    op.drop_table("extractions")
    op.drop_table("applications")
    op.drop_table("cvs")
    op.drop_table("candidates")
    op.drop_table("vacancies")
    op.drop_table("tenants")

