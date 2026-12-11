from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON, CheckConstraint, DateTime, ForeignKey, Numeric, String, UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def utcnow():
    return datetime.now(timezone.utc)


class Department(Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    __table_args__ = (UniqueConstraint("department_id", "name"),)


class Employee(Base):
    __tablename__ = "employees"
    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False)
    matricule: Mapped[str] = mapped_column(String(12), unique=True, index=True, nullable=False)
    first_name: Mapped[str] = mapped_column(String(60), nullable=False)
    last_name: Mapped[str] = mapped_column(String(60), nullable=False)
    birth_date: Mapped[str] = mapped_column(String(10), nullable=False)
    hire_date: Mapped[str] = mapped_column(String(10), nullable=False)
    job_title: Mapped[str] = mapped_column(String(100), nullable=False)
    is_manager: Mapped[bool] = mapped_column(default=False, nullable=False)
    etp: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False)
    annual_salary: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    monthly_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    __table_args__ = (CheckConstraint("monthly_cost >= 0"), CheckConstraint("etp > 0 AND etp <= 1"),
                      CheckConstraint("annual_salary >= 0", name="ck_employees_annual_salary"))

    @property
    def name(self):
        return f"{self.first_name} {self.last_name}"


class Baseline(Base):
    __tablename__ = "baseline"
    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    __table_args__ = (
        UniqueConstraint("department_id", "month"),
        CheckConstraint("amount >= 0"),
    )


class Scenario(Base):
    __tablename__ = "scenarios"
    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    start_date: Mapped[str] = mapped_column(String(10), nullable=False)
    end_date: Mapped[str] = mapped_column(String(10), nullable=False)
    target_type: Mapped[str] = mapped_column(String(20), nullable=False)
    target_id: Mapped[int] = mapped_column(nullable=False)
    parameters: Mapped[dict] = mapped_column(JSON, nullable=False)
    impacts: Mapped[dict] = mapped_column(JSON, nullable=False)
    source_hash: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    author: Mapped[str] = mapped_column(String(255), nullable=False)
    author_name: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[str | None] = mapped_column(String(255))
    decided_by_name: Mapped[str | None] = mapped_column(String(120))
    decision_reason: Mapped[str | None] = mapped_column(String(1000))
    __table_args__ = (CheckConstraint("status IN ('draft', 'submitted', 'approved', 'rejected')"),)


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(unique=True, nullable=False)
    actor: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    scenario_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    __table_args__ = (CheckConstraint("version > 0"),)


class PublicationState(Base):
    __tablename__ = "publication_state"
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(nullable=False)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("reconciliation_runs.id"))
    __table_args__ = (CheckConstraint("id = 1"), CheckConstraint("version >= 0"))


class ReconciliationScenario(Base):
    __tablename__ = "reconciliation_scenarios"
    run_id: Mapped[int] = mapped_column(ForeignKey("reconciliation_runs.id"), primary_key=True)
    scenario_id: Mapped[int] = mapped_column(ForeignKey("scenarios.id"), primary_key=True)
    author: Mapped[str] = mapped_column(String(255), nullable=False)
    decided_by: Mapped[str] = mapped_column(String(255), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PublishedProjection(Base):
    __tablename__ = "published_projections"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("reconciliation_runs.id"), nullable=False)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False)
    department_name: Mapped[str] = mapped_column(String(100), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    baseline: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    baseline_etp: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    delta_nature30: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    delta_external: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    __table_args__ = (
        UniqueConstraint("run_id", "department_id", "month"),
        CheckConstraint("baseline >= 0"),
        CheckConstraint("baseline_etp >= 0"),
        CheckConstraint("baseline + delta_nature30 >= 0"),
        CheckConstraint("delta_external >= 0"),
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    actor: Mapped[str] = mapped_column(String(255), nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    target: Mapped[str] = mapped_column(String(80), nullable=False)
    result: Mapped[str] = mapped_column(String(20), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(36), nullable=False)


class GoldenImportRun(Base):
    __tablename__ = "golden_import_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_hash: Mapped[str | None] = mapped_column(String(64))
    imported_count: Mapped[int] = mapped_column(nullable=False)
    actor: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (CheckConstraint("imported_count > 0"),)
