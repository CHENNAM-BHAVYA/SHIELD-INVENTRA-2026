"""Database-only emergency notification simulation; no external delivery occurs."""

from datetime import datetime, timezone
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    AuthorizedContact,
    Incident,
    IncidentEvent,
    NotificationAttempt,
    User,
)


SIMULATED_DIAGNOSTIC = "DEMO/SIMULATED only; no communication was sent."


def simulate_contact_notifications(
    session: Session,
    incident: Incident,
    owner: User,
    contacts: Sequence[AuthorizedContact],
) -> list[NotificationAttempt]:
    attempted_at = datetime.now(timezone.utc)
    location_included = bool(
        incident.include_location_in_notifications
        and incident.latitude is not None
        and incident.longitude is not None
    )
    targets: list[AuthorizedContact | None] = list(contacts) or [None]
    attempts: list[NotificationAttempt] = []
    for contact in targets:
        attempt = NotificationAttempt(
            incident_id=incident.id,
            contact_id=contact.id if contact is not None else None,
            contact_name=contact.display_name if contact is not None else None,
            channel=contact.channel if contact is not None else "DEMO",
            status="SIMULATED",
            diagnostic_message=(
                SIMULATED_DIAGNOSTIC
                if contact is not None
                else "No authorized contacts configured; DEMO/SIMULATED only."
            ),
            location_included=location_included if contact is not None else False,
            created_at=attempted_at,
        )
        session.add(attempt)
        session.flush()
        session.add(
            AuditLog(
                user_id=owner.id,
                action="notification_simulated",
                resource_type="notification",
                resource_id=str(attempt.id),
            )
        )
        session.add(
            IncidentEvent(
                incident_id=incident.id,
                actor_user_id=owner.id,
                event_type="NOTIFICATION_SIMULATED",
                detail="DEMO/SIMULATED only; no communication was sent.",
            )
        )
        attempts.append(attempt)
    return attempts


def simulate_retry(
    session: Session,
    incident: Incident,
    owner: User,
    previous: NotificationAttempt,
) -> NotificationAttempt:
    attempted_at = datetime.now(timezone.utc)
    location_included = bool(
        previous.location_included
        and incident.include_location_in_notifications
        and incident.latitude is not None
        and incident.longitude is not None
    )
    attempt = NotificationAttempt(
        incident_id=incident.id,
        contact_id=previous.contact_id,
        contact_name=previous.contact_name,
        channel=previous.channel,
        status="SIMULATED",
        diagnostic_message="DEMO/SIMULATED retry only; no communication was sent.",
        location_included=location_included,
        retry_of_id=previous.id,
        created_at=attempted_at,
    )
    session.add(attempt)
    session.flush()
    session.add(
        AuditLog(
            user_id=owner.id,
            action="notification_retry_simulated",
            resource_type="notification",
            resource_id=str(attempt.id),
        )
    )
    session.add(
        IncidentEvent(
            incident_id=incident.id,
            actor_user_id=owner.id,
            event_type="NOTIFICATION_RETRY_SIMULATED",
            detail="DEMO/SIMULATED retry only; no communication was sent.",
        )
    )
    return attempt
