"""promos configurables: días y descuento automático

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-27 21:25:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "promotions",
        sa.Column(
            "weekdays",
            postgresql.ARRAY(sa.SmallInteger()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    op.add_column(
        "promotions",
        sa.Column("auto_apply", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    # Las promos ya cargadas eran solo un anuncio: que nadie empiece a cobrar menos sin elegirlo.
    op.execute("UPDATE promotions SET auto_apply = false")


def downgrade() -> None:
    op.drop_column("promotions", "auto_apply")
    op.drop_column("promotions", "weekdays")
