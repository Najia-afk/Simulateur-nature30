"""Atomic versioned reconciliation publications."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("scenarios", sa.Column("source_hash", sa.String(64), nullable=True))
    op.create_table("reconciliation_runs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("version", sa.Integer, nullable=False, unique=True),
        sa.Column("actor", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scenario_ids", sa.JSON, nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.CheckConstraint("version > 0"))
    state = op.create_table("publication_state",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("run_id", sa.Integer, sa.ForeignKey("reconciliation_runs.id")),
        sa.CheckConstraint("id = 1"),
        sa.CheckConstraint("version >= 0"))
    op.bulk_insert(state, [{"id": 1, "version": 0, "run_id": None}])
    op.create_table("reconciliation_scenarios",
        sa.Column("run_id", sa.Integer, sa.ForeignKey("reconciliation_runs.id"), primary_key=True),
        sa.Column("scenario_id", sa.Integer, sa.ForeignKey("scenarios.id"), primary_key=True),
        sa.Column("author", sa.String(255), nullable=False),
        sa.Column("decided_by", sa.String(255), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("published_projections",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("run_id", sa.Integer, sa.ForeignKey("reconciliation_runs.id"), nullable=False),
        sa.Column("department_id", sa.Integer, sa.ForeignKey("departments.id"), nullable=False),
        sa.Column("department_name", sa.String(100), nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("baseline", sa.Numeric(14, 2), nullable=False),
        sa.Column("baseline_etp", sa.Numeric(8, 2), nullable=False),
        sa.Column("delta_nature30", sa.Numeric(14, 2), nullable=False),
        sa.Column("delta_external", sa.Numeric(14, 2), nullable=False),
        sa.UniqueConstraint("run_id", "department_id", "month"),
        sa.CheckConstraint("baseline >= 0"),
        sa.CheckConstraint("baseline_etp >= 0"),
        sa.CheckConstraint("baseline + delta_nature30 >= 0"),
        sa.CheckConstraint("delta_external >= 0"))


def downgrade():
    op.drop_table("published_projections")
    op.drop_table("reconciliation_scenarios")
    op.drop_table("publication_state")
    op.drop_table("reconciliation_runs")
    op.drop_column("scenarios", "source_hash")
