# SPDX-License-Identifier: AGPL-3.0-or-later
"""alerts v2 — operational columns for alert_rule, read flag for alert_event

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("alert_rule", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("alert_type", sa.String(32), nullable=False, server_default="price_cross")
        )
        batch_op.add_column(
            sa.Column("scope_kind", sa.String(16), nullable=False, server_default="ticker")
        )
        batch_op.add_column(
            sa.Column("scope_value", sa.String(64), nullable=False, server_default="")
        )
        batch_op.add_column(
            sa.Column("cooldown_minutes", sa.Integer(), nullable=False, server_default="60")
        )
        batch_op.add_column(sa.Column("last_fired_at", sa.DateTime(), nullable=True))

    with op.batch_alter_table("alert_event", schema=None) as batch_op:
        batch_op.add_column(sa.Column("read", sa.Boolean(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("ticker", sa.String(32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("alert_event", schema=None) as batch_op:
        batch_op.drop_column("ticker")
        batch_op.drop_column("read")

    with op.batch_alter_table("alert_rule", schema=None) as batch_op:
        batch_op.drop_column("last_fired_at")
        batch_op.drop_column("cooldown_minutes")
        batch_op.drop_column("scope_value")
        batch_op.drop_column("scope_kind")
        batch_op.drop_column("alert_type")
