"""Distinguish full-access API keys from MCP project management keys."""

import sqlalchemy as sa

from alembic import op

revision = "bc5f7e290a41"
down_revision = "a9b4e7c2d615"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("api_keys", sa.Column("purpose", sa.String(), nullable=False, server_default="full"))


def downgrade() -> None:
    # A downgrade must never turn a restricted key into an administrator key
    op.execute(sa.text("DELETE FROM api_keys WHERE purpose = 'production_manager'"))
    with op.batch_alter_table("api_keys") as batch:
        batch.drop_column("purpose")
