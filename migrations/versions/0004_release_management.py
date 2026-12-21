"""Release channels, input inventory, per-package presets and expiring downloads."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def _build():
    return sa.Column(
        "app_id", sa.String(), sa.ForeignKey("apps.app_id", ondelete="CASCADE"), primary_key=True
    )


def upgrade() -> None:
    op.create_table(
        "build_releases",
        _build(),
        sa.Column("package_name", sa.String(), nullable=False),
        sa.Column("channel", sa.String()),
        sa.Column("published_at", sa.DateTime()),
        sa.Column("certificate", sa.String()),
        sa.Column("output", sa.JSON()),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.UniqueConstraint("package_name", "channel", name="uq_package_channel"),
        if_not_exists=True,
    )
    op.create_table(
        "build_inventory",
        _build(),
        sa.Column("data", sa.JSON(), nullable=False),
        if_not_exists=True,
    )
    op.create_table(
        "build_presets",
        sa.Column("package_name", sa.String(), primary_key=True),
        sa.Column("options", sa.JSON(), nullable=False),
        if_not_exists=True,
    )
    op.create_table(
        "launch_results",
        _build(),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("observed_seconds", sa.Integer(), nullable=False),
        sa.Column("launch_ms", sa.Integer()),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        if_not_exists=True,
    )
    op.create_table(
        "download_links",
        _build(),
        sa.Column("digest", sa.String(), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        if_not_exists=True,
    )


def downgrade() -> None:
    for table in (
        "launch_results",
        "download_links",
        "build_presets",
        "build_inventory",
        "build_releases",
    ):
        op.drop_table(table)
