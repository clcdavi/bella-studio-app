"""suscripción mensual de los salones

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-28 01:40:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = ("trial", "pending", "active", "paused", "cancelled")


def _when(name: str, nullable: bool = True, **kwargs) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable, **kwargs)


def upgrade() -> None:
    op.create_table(
        "salon_subscriptions",
        sa.Column("salon_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Enum(*STATUSES, name="subscription_status"), nullable=False),
        _when("trial_ends_at", nullable=False),
        _when("activated_at"),
        _when("paid_until"),
        _when("access_until", nullable=False),
        sa.Column("preapproval_id", sa.String(length=80), nullable=True),
        sa.Column("price_cents", sa.Integer(), nullable=True),
        _when("synced_at"),
        _when("reminded_for"),
        _when("created_at", nullable=False, server_default=sa.text("now()")),
        _when("updated_at", nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(
            ["salon_id"],
            ["salons.id"],
            name=op.f("fk_salon_subscriptions_salon_id_salons"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("salon_id", name=op.f("pk_salon_subscriptions")),
        sa.UniqueConstraint("preapproval_id", name=op.f("uq_salon_subscriptions_preapproval_id")),
    )
    op.create_index(
        op.f("ix_salon_subscriptions_access_until"), "salon_subscriptions", ["access_until"]
    )


def downgrade() -> None:
    op.drop_table("salon_subscriptions")
    op.execute("DROP TYPE subscription_status")
