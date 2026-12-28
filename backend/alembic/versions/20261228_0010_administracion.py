"""aprobar y suspender salones

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-28 02:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUS = sa.Enum("pending", "approved", "suspended", name="salon_review_status")


def upgrade() -> None:
    STATUS.create(op.get_bind())
    op.add_column(
        "salons", sa.Column("review_status", STATUS, server_default="approved", nullable=False)
    )
    op.add_column("salons", sa.Column("review_note", sa.String(length=300), nullable=True))
    op.add_column("salons", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("salons", sa.Column("reviewed_by", sa.UUID(), nullable=True))
    op.create_index(op.f("ix_salons_review_status"), "salons", ["review_status"])


def downgrade() -> None:
    op.drop_index(op.f("ix_salons_review_status"), table_name="salons")
    for name in ("reviewed_by", "reviewed_at", "review_note", "review_status"):
        op.drop_column("salons", name)
    STATUS.drop(op.get_bind())
