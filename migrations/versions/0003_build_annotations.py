"""Keep tags, notes and favorites separate from immutable analysis snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "build_annotations",
        sa.Column(
            "app_id",
            sa.String(),
            sa.ForeignKey("apps.app_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("tags", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("favorite", sa.Boolean(), nullable=False),
        # A direct fuin-server start can already have run create_all().
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("build_annotations")
