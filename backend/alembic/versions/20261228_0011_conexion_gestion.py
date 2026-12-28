"""conexión con Gestión: códigos, catálogo, bloqueos propios, pagos y abono

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-28 03:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "gestion_connect_codes",
        sa.Column("salon_id", sa.UUID(), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["salon_id"], ["salons.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("salon_id"),
        sa.UniqueConstraint("code_hash"),
    )
    op.add_column(
        "salons", sa.Column("gestion_access_until", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("services", sa.Column("external_ref", sa.String(length=64), nullable=True))
    op.create_unique_constraint("service_external_ref", "services", ["salon_id", "external_ref"])

    op.alter_column("outbox_events", "booking_id", existing_type=sa.UUID(), nullable=True)
    op.add_column("outbox_events", sa.Column("block_id", sa.UUID(), nullable=True))

    op.add_column("payments", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(
        "UPDATE payments SET approved_at = updated_at "
        "WHERE status IN ('approved', 'refund_needed', 'refunded')"
    )
    op.add_column(
        "bookings", sa.Column("collected_cents", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "bookings",
        sa.Column("settled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    # Un turno con seña confirmado sin pago online: la dueña tocó «Seña recibida».
    op.execute(
        "UPDATE bookings SET collected_cents = deposit_cents "
        "WHERE deposit_cents > 0 AND status IN ('confirmed', 'completed') AND NOT EXISTS "
        "(SELECT 1 FROM payments p WHERE p.booking_id = bookings.id AND p.approved_at IS NOT NULL)"
    )


def downgrade() -> None:
    op.drop_column("bookings", "settled")
    op.drop_column("bookings", "collected_cents")
    op.drop_column("payments", "approved_at")
    op.execute("DELETE FROM outbox_events WHERE booking_id IS NULL")
    op.drop_column("outbox_events", "block_id")
    op.alter_column("outbox_events", "booking_id", existing_type=sa.UUID(), nullable=False)
    op.drop_constraint("service_external_ref", "services", type_="unique")
    op.drop_column("services", "external_ref")
    op.drop_column("salons", "gestion_access_until")
    op.drop_table("gestion_connect_codes")
