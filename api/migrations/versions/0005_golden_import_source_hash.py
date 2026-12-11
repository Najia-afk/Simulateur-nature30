"""Keep the pipeline source hash on each Golden import for provenance."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("golden_import_runs", sa.Column("source_hash", sa.String(length=64), nullable=True))


def downgrade():
    op.drop_column("golden_import_runs", "source_hash")
