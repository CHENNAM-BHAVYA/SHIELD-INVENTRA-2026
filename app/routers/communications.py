from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_role
from app.models import (
    AuthorizedContact,
    Incident,
    NotificationAttempt,
    User,
)
from app.schemas import CommunicationAttemptResponse
from app.services.notifications import simulate_retry


router = APIRouter(prefix="/api/incidents", tags=["communications"])


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _response(attempt: NotificationAttempt, can_retry: bool = False) -> dict:
    return {
        "notification_id": attempt.id,
        "contact_name": attempt.contact_name,
        "channel": attempt.channel,
        "status": attempt.status,
        "attempted_at": _utc(attempt.created_at),
        "diagnostic_message": attempt.diagnostic_message,
        "location_included": attempt.location_included,
        "retry_of_id": attempt.retry_of_id,
        "can_retry": can_retry,
    }


def _owned_incident(session: Session, incident_id: int, owner_id: int) -> Incident:
    incident = session.scalar(
        select(Incident).where(
            Incident.id == incident_id,
            Incident.user_id == owner_id,
        )
    )
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")
    return incident


@router.get(
    "/{incident_id}/communications",
    response_model=list[CommunicationAttemptResponse],
)
def list_communications(
    incident_id: int,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
) -> list[dict]:
    _owned_incident(session, incident_id, owner.id)
    attempts = session.scalars(
        select(NotificationAttempt)
        .where(NotificationAttempt.incident_id == incident_id)
        .order_by(NotificationAttempt.created_at, NotificationAttempt.id)
    ).all()
    retried_ids = set(
        session.scalars(
            select(NotificationAttempt.retry_of_id).where(
                NotificationAttempt.retry_of_id.is_not(None),
                NotificationAttempt.incident_id == incident_id,
            )
        ).all()
    )
    return [
        _response(
            attempt,
            can_retry=attempt.status in {"PENDING", "FAILED"}
            and attempt.id not in retried_ids,
        )
        for attempt in attempts
    ]


@router.post(
    "/{incident_id}/notifications/{notification_id}/retry",
    response_model=CommunicationAttemptResponse,
    status_code=status.HTTP_201_CREATED,
)
def retry_notification(
    incident_id: int,
    notification_id: int,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
) -> dict:
    incident = _owned_incident(session, incident_id, owner.id)
    if incident.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Notifications can only be retried for an active incident.",
        )
    previous = session.scalar(
        select(NotificationAttempt).where(
            NotificationAttempt.id == notification_id,
            NotificationAttempt.incident_id == incident.id,
        )
    )
    if previous is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification attempt not found.",
        )
    if previous.status not in {"PENDING", "FAILED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only pending or failed attempts can be retried.",
        )
    existing_retry = session.scalar(
        select(NotificationAttempt.id).where(
            NotificationAttempt.retry_of_id == previous.id
        )
    )
    if existing_retry is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This notification attempt has already been retried.",
        )
    if previous.contact_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The authorized contact is no longer available.",
        )
    contact = session.scalar(
        select(AuthorizedContact.id).where(
            AuthorizedContact.id == previous.contact_id,
            AuthorizedContact.user_id == owner.id,
        )
    )
    if contact is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The authorized contact is no longer available.",
        )
    try:
        attempt = simulate_retry(session, incident, owner, previous)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This notification attempt has already been retried.",
        )
    session.refresh(attempt)
    return _response(attempt)
