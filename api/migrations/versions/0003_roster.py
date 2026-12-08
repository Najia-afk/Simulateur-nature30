"""Employee identity and salary details; names of the people behind scenario decisions."""
from decimal import Decimal

from alembic import context, op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# Alembic's batch mode (SQLite) drops unnamed CHECK constraints unless they are passed explicitly.
EMPLOYEE_CHECKS = (sa.CheckConstraint("monthly_cost >= 0"), sa.CheckConstraint("etp > 0 AND etp <= 1"))
SCENARIO_CHECKS = (sa.CheckConstraint("status IN ('draft', 'submitted', 'approved', 'rejected')"),)

TEXT_COLUMNS = (
    ("matricule", sa.String(12), "''"), ("first_name", sa.String(60), "''"),
    ("last_name", sa.String(60), "''"), ("birth_date", sa.String(10), "'1980-01-01'"),
    ("hire_date", sa.String(10), "'2020-01-01'"), ("job_title", sa.String(100), "'Collaborateur'"),
)


def upgrade():
    # Temporary server defaults let existing rows stay valid while they are backfilled.
    for column, kind, default in TEXT_COLUMNS:
        op.add_column("employees", sa.Column(column, kind, nullable=False, server_default=sa.text(default)))
    op.add_column("employees", sa.Column("annual_salary", sa.Numeric(12, 2), nullable=False,
                                         server_default=sa.text("0")))
    connection = op.get_bind()
    if context.is_offline_mode():
        # SQL script generation cannot read rows: emit a set-based backfill instead.
        op.execute("UPDATE employees SET first_name = SUBSTR(name, 1, 60), last_name = '', "
                   "matricule = 'N30-' || CAST(id AS VARCHAR(10)), "
                   "annual_salary = ROUND(monthly_cost / etp * 12 / 1.2, 2)")
    else:
        update = sa.text("UPDATE employees SET first_name = :first, last_name = '', matricule = :matricule, "
                         "annual_salary = :annual WHERE id = :id").bindparams(
            sa.bindparam("annual", type_=sa.Numeric(12, 2)))
        for row_id, name, etp, cost in connection.execute(
                sa.text("SELECT id, name, etp, monthly_cost FROM employees")).all():
            annual = (Decimal(str(cost)) / Decimal(str(etp)) * 12 / Decimal("1.2")).quantize(Decimal("0.01"))
            connection.execute(update, {"first": name[:60], "matricule": f"N30-{row_id:04d}",
                                        "annual": annual, "id": row_id})
    with op.batch_alter_table("employees", table_args=EMPLOYEE_CHECKS) as batch:
        batch.drop_column("name")
        for column, kind, _default in TEXT_COLUMNS:
            batch.alter_column(column, existing_type=kind, existing_nullable=False, server_default=None)
        batch.alter_column("annual_salary", existing_type=sa.Numeric(12, 2), existing_nullable=False,
                           server_default=None)
        batch.create_check_constraint("ck_employees_annual_salary", "annual_salary >= 0")
    op.create_index("ix_employees_matricule", "employees", ["matricule"], unique=True)
    op.add_column("scenarios", sa.Column("author_name", sa.String(120), nullable=True))
    op.add_column("scenarios", sa.Column("decided_by_name", sa.String(120), nullable=True))


def downgrade():
    with op.batch_alter_table("scenarios", table_args=SCENARIO_CHECKS) as batch:
        batch.drop_column("decided_by_name")
        batch.drop_column("author_name")
    op.drop_index("ix_employees_matricule", table_name="employees")
    op.add_column("employees", sa.Column("name", sa.String(100), nullable=True))
    op.execute("UPDATE employees SET name = TRIM(first_name || ' ' || last_name)")
    with op.batch_alter_table("employees", table_args=EMPLOYEE_CHECKS) as batch:
        batch.drop_constraint("ck_employees_annual_salary", type_="check")
        batch.alter_column("name", existing_type=sa.String(100), nullable=False)
        for column in ("annual_salary", "job_title", "hire_date", "birth_date", "last_name",
                       "first_name", "matricule"):
            batch.drop_column(column)
