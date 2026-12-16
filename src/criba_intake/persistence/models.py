from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    __tablename__ = "tenants"
    __table_args__ = (UniqueConstraint("slug", name="uq_tenants_slug"),)

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Vacancy(Base):
    __tablename__ = "vacancies"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_vacancies_id_tenant"),
        CheckConstraint("status IN ('open', 'closed')", name="ck_vacancies_status"),
        Index("ix_vacancies_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", name="fk_vacancies_tenant"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Candidate(Base):
    __tablename__ = "candidates"
    __table_args__ = (UniqueConstraint("id", "tenant_id", name="uq_candidates_id_tenant"),)

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", name="fk_candidates_tenant"), nullable=False
    )
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    phone: Mapped[str] = mapped_column(Text, nullable=False)
    location: Mapped[str] = mapped_column(Text, nullable=False)
    current_title: Mapped[str] = mapped_column(Text, nullable=False)
    years_experience: Mapped[int] = mapped_column(nullable=False)
    skills: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CV(Base):
    __tablename__ = "cvs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["vacancy_id", "tenant_id"],
            ["vacancies.id", "vacancies.tenant_id"],
            name="fk_cvs_vacancy_tenant",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_cvs_id_tenant"),
        UniqueConstraint(
            "tenant_id", "sha256", "vacancy_id", name="uq_cvs_tenant_sha_vacancy"
        ),
        CheckConstraint("status IN ('new', 'extracted')", name="ck_cvs_status"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text, nullable=False)
    vacancy_id: Mapped[str] = mapped_column(Text, nullable=False)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        ForeignKeyConstraint(
            ["vacancy_id", "tenant_id"],
            ["vacancies.id", "vacancies.tenant_id"],
            name="fk_applications_vacancy_tenant",
        ),
        ForeignKeyConstraint(
            ["candidate_id", "tenant_id"],
            ["candidates.id", "candidates.tenant_id"],
            name="fk_applications_candidate_tenant",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_applications_id_tenant"),
        UniqueConstraint(
            "tenant_id",
            "vacancy_id",
            "candidate_id",
            name="uq_applications_tenant_vacancy_candidate",
        ),
        CheckConstraint("stage = 'new'", name="ck_applications_stage"),
        Index("ix_applications_tenant_vacancy", "tenant_id", "vacancy_id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text, nullable=False)
    vacancy_id: Mapped[str] = mapped_column(Text, nullable=False)
    candidate_id: Mapped[str] = mapped_column(Text, nullable=False)
    stage: Mapped[str] = mapped_column(Text, nullable=False, server_default="new")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Extraction(Base):
    __tablename__ = "extractions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["cv_id", "tenant_id"],
            ["cvs.id", "cvs.tenant_id"],
            name="fk_extractions_cv_tenant",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_extractions_id_tenant"),
        UniqueConstraint("cv_id", name="uq_extractions_cv"),
        CheckConstraint("cost_usd >= 0", name="ck_extractions_cost_nonnegative"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text, nullable=False)
    cv_id: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    profile: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    input_tokens: Mapped[int] = mapped_column(nullable=False)
    output_tokens: Mapped[int] = mapped_column(nullable=False)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 8), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExtractionFeedback(Base):
    __tablename__ = "extraction_feedback"
    __table_args__ = (
        ForeignKeyConstraint(
            ["extraction_id", "tenant_id"],
            ["extractions.id", "extractions.tenant_id"],
            name="fk_feedback_extraction_tenant",
        ),
        UniqueConstraint("extraction_id", name="uq_feedback_extraction"),
        CheckConstraint(
            "verdict IN ('accepted', 'corrected', 'rejected')", name="ck_feedback_verdict"
        ),
        Index("ix_feedback_tenant_verdict", "tenant_id", "verdict"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_id: Mapped[str] = mapped_column(Text, nullable=False)
    reviewer_username: Mapped[str] = mapped_column(Text, nullable=False)
    verdict: Mapped[str] = mapped_column(Text, nullable=False)
    corrected_profile: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class InterviewNote(Base):
    __tablename__ = "interview_notes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["application_id", "tenant_id"],
            ["applications.id", "applications.tenant_id"],
            name="fk_interview_notes_application_tenant",
        ),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text, nullable=False)
    application_id: Mapped[str] = mapped_column(Text, nullable=False)
    author_username: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AsyncJob(Base):
    __tablename__ = "async_jobs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_async_jobs_tenant_idempotency"),
        CheckConstraint(
            "status IN ('queued', 'running', 'waiting-retry', 'succeeded', 'failed')",
            name="ck_async_jobs_status",
        ),
        CheckConstraint("total > 0", name="ck_async_jobs_total_positive"),
        CheckConstraint("completed >= 0 AND failed >= 0", name="ck_async_jobs_progress_nonnegative"),
        Index("ix_async_jobs_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    batch_id: Mapped[str] = mapped_column(Text, nullable=False)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", name="fk_async_jobs_tenant"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    total: Mapped[int] = mapped_column(nullable=False)
    completed: Mapped[int] = mapped_column(nullable=False, server_default="0")
    failed: Mapped[int] = mapped_column(nullable=False, server_default="0")
    attempt: Mapped[int] = mapped_column(nullable=False, server_default="0")
    last_error_code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

