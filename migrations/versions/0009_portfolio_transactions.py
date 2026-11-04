"""Store versioned simulated portfolio transactions."""

import sqlalchemy as sa
from alembic import op

revision = "0009_portfolio_transactions"
down_revision = "0008_google_identity"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("portfolio_versions", sa.Column("transactions", sa.JSON(), nullable=False, server_default="[]"))


def downgrade():
    op.drop_column("portfolio_versions", "transactions")
