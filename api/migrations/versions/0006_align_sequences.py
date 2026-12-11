"""Move PostgreSQL identity sequences past the explicitly numbered demo rows.

The synthetic seed inserts departments, teams and employees with explicit ids; without this, the first
Golden import that reaches id 101 fails with a unique violation. No-op on SQLite and on empty tables.
"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TABLES = ("departments", "teams", "employees")


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name != "postgresql":
        return
    for table in TABLES:
        connection.execute(sa.text(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
            f"COALESCE((SELECT MAX(id) FROM {table}), 0) + 1, false)"
        ))


def downgrade():
    pass
