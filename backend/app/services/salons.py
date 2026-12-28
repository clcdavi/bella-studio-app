"""Cuándo un salón se ve en la app y puede recibir turnos."""

from datetime import UTC, datetime

from sqlalchemy import or_

from app.models import ReviewStatus, Salon
from app.services import subscriptions


def public_filter() -> tuple:
    """Condiciones SQL: publicado por la dueña, aprobado y con el abono al día."""
    return (
        Salon.is_published.is_(True),
        Salon.review_status == ReviewStatus.approved,
        subscriptions.open_clause(),
        or_(
            Salon.gestion_access_until.is_(None),
            Salon.gestion_access_until > datetime.now(UTC),
        ),
    )
