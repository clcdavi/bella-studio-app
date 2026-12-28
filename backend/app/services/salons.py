"""Cuándo un salón se ve en la app y puede recibir turnos."""

from app.models import ReviewStatus, Salon
from app.services import subscriptions


def public_filter() -> tuple:
    """Condiciones SQL: publicado por la dueña, aprobado y con la suscripción al día."""
    return (
        Salon.is_published.is_(True),
        Salon.review_status == ReviewStatus.approved,
        subscriptions.open_clause(),
    )
