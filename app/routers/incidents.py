from datetime import datetime, timezone
import hashlib
import json
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.dependencies import require_active_user, require_role
from app.models import (
    AuditLog,
    AuthorizedContact,
    AssessmentRecord,
    Evidence,
    Incident,
    IncidentAssignment,
    IncidentEvent,
    NotificationAttempt,
    SosIdempotency,
    User,
)
from app.schemas import (
    AssessmentInput,
    CancelIncidentRequest,
    IncidentResponse,
    SosActivationRequest,
)
from app.services.assessment import record_assessment
from app.services.incident_report import build_incident_report
from app.services.notifications import simulate_contact_notifications


router = APIRouter(prefix="/api", tags=["incidents"])


def _utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


_PRIVATE_EVENT_PREFIXES = ("EVIDENCE_", "ASSESSMENT_", "NOTIFICATION_")


def _incident_response(
    incident: Incident,
    include_location: bool,
    include_private_activity: bool,
) -> dict:
    notifications = sorted(incident.notifications, key=lambda item: item.created_at)
    events = sorted(
        (
            event
            for event in incident.events
            if include_private_activity
            or not event.event_type.startswith(_PRIVATE_EVENT_PREFIXES)
        ),
        key=lambda item: (item.created_at, item.id),
    )
    return {
        "id": incident.id,
        "reference": incident.reference,
        "status": incident.status,
        "activation_source": incident.activation_source,
        "activated_at": _utc(incident.activated_at),
        "cancelled_at": _utc(incident.cancelled_at),
        "resolved_at": _utc(incident.resolved_at),
        "description": incident.summary,
        "location_shared": (
            include_private_activity
            and incident.latitude is not None
            and incident.longitude is not None
        ),
        "location_included_in_simulated_notifications": (
            include_private_activity
            and any(item.location_included for item in notifications)
        ),
        "latitude": incident.latitude if include_location else None,
        "longitude": incident.longitude if include_location else None,
        "notification_status": (
            notifications[-1].status
            if include_private_activity and notifications
            else None
        ),
        "notifications": [
            {
                "status": item.status,
                "channel": item.channel,
                "created_at": _utc(item.created_at),
            }
            for item in notifications
            if include_private_activity
        ],
        "events": [
            {
                "event_type": item.event_type,
                "detail": item.detail,
                "created_at": _utc(item.created_at),
            }
            for item in events
        ],
        "created_at": _utc(incident.created_at),
        "updated_at": _utc(incident.updated_at),
    }


def _load_incident(session: Session, incident_id: int) -> Incident | None:
    return session.scalar(
        select(Incident)
        .options(
            selectinload(Incident.events),
            selectinload(Incident.notifications),
        )
        .where(Incident.id == incident_id)
    )


def _authorized_incident(session: Session, incident_id: int, user: User) -> Incident:
    incident = _load_incident(session, incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")
    if user.role == "user" and incident.user_id == user.id:
        return incident
    if user.role == "authorized_responder":
        assignment = session.scalar(
            select(IncidentAssignment.id).where(
                IncidentAssignment.incident_id == incident.id,
                IncidentAssignment.responder_id == user.id,
            )
        )
        if assignment is not None:
            return incident
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")


def _audit(session: Session, user_id: int, action: str, incident_id: int) -> None:
    session.add(
        AuditLog(
            user_id=user_id,
            action=action,
            resource_type="incident",
            resource_id=str(incident_id),
        )
    )


def _sos_payload_sha256(payload: SosActivationRequest) -> str:
    canonical_payload = {
        "description": payload.description.strip() if payload.description else None,
        "share_location": payload.share_location,
        "include_location_in_notifications": payload.include_location_in_notifications,
        "latitude": payload.latitude if payload.share_location else None,
        "longitude": payload.longitude if payload.share_location else None,
    }
    encoded = json.dumps(
        canonical_payload,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _replay_sos(
    session: Session,
    user_id: int,
    idempotency_key: str,
    payload_sha256: str,
    response: Response,
) -> dict | None:
    record = session.scalar(
        select(SosIdempotency).where(
            SosIdempotency.user_id == user_id,
            SosIdempotency.action == "SOS_ACTIVATION",
            SosIdempotency.idempotency_key == idempotency_key,
        )
    )
    if record is None:
        return None
    if record.payload_sha256 != payload_sha256:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This idempotency key was already used with a different SOS request.",
        )
    if record.incident_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The original SOS request is still being processed.",
        )
    incident = _load_incident(session, record.incident_id)
    if incident is None or incident.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found.",
        )
    response.status_code = status.HTTP_200_OK
    response.headers["Idempotency-Replayed"] = "true"
    return _incident_response(
        incident,
        include_location=True,
        include_private_activity=True,
    )


@router.post(
    "/incidents/sos",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
)
def activate_sos(
    payload: SosActivationRequest,
    response: Response,
    idempotency_key: UUID | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_db),
    user: User = Depends(require_role("user")),
) -> dict:
    key = str(idempotency_key) if idempotency_key is not None else None
    payload_sha256 = _sos_payload_sha256(payload)
    if key is not None:
        replay = _replay_sos(session, user.id, key, payload_sha256, response)
        if replay is not None:
            return replay

        idempotency_record = SosIdempotency(
            user_id=user.id,
            action="SOS_ACTIVATION",
            idempotency_key=key,
            payload_sha256=payload_sha256,
        )
        session.add(idempotency_record)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            replay = _replay_sos(session, user.id, key, payload_sha256, response)
            if replay is not None:
                return replay
            raise
        except Exception:
            session.rollback()
            raise

    active = session.scalar(
        select(Incident.id).where(
            Incident.user_id == user.id,
            Incident.status == "ACTIVE",
        )
    )
    if active is not None:
        if key is not None:
            session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have an active SOS incident.",
        )

    now = datetime.now(timezone.utc)
    incident = Incident(
        user_id=user.id,
        title="User-activated SOS",
        summary=payload.description.strip() if payload.description else None,
        status="ACTIVE",
        activation_source="dashboard",
        activated_at=now,
        created_at=now,
        updated_at=now,
        latitude=payload.latitude if payload.share_location else None,
        longitude=payload.longitude if payload.share_location else None,
        include_location_in_notifications=payload.include_location_in_notifications,
    )
    try:
        session.add(incident)
        session.flush()
        if key is not None:
            idempotency_record.incident_id = incident.id
        session.add(
            IncidentEvent(
                incident_id=incident.id,
                actor_user_id=user.id,
                event_type="SOS_ACTIVATED",
                created_at=now,
            )
        )
        contacts = session.scalars(
            select(AuthorizedContact)
            .where(AuthorizedContact.user_id == user.id)
            .order_by(AuthorizedContact.id)
        ).all()
        simulate_contact_notifications(session, incident, user, contacts)
        _audit(session, user.id, "sos_activated", incident.id)
        record_assessment(
            session,
            user.id,
            AssessmentInput(),
            explicit_sos=True,
            incident_id=incident.id,
        )
        session.commit()
    except IntegrityError:
        session.rollback()
        if key is not None:
            replay = _replay_sos(session, user.id, key, payload_sha256, response)
            if replay is not None:
                return replay
        raise
    except Exception:
        session.rollback()
        raise
    incident = _load_incident(session, incident.id)
    is_owner = user.role == "user" and incident.user_id == user.id
    return _incident_response(
        incident,
        include_location=is_owner,
        include_private_activity=is_owner,
    )


@router.get("/incidents", response_model=list[IncidentResponse])
def list_incidents(
    session: Session = Depends(get_db),
    user: User = Depends(require_active_user),
) -> list[dict]:
    if user.role == "user":
        query = select(Incident).where(Incident.user_id == user.id)
    elif user.role == "authorized_responder":
        query = (
            select(Incident)
            .join(IncidentAssignment)
            .where(IncidentAssignment.responder_id == user.id)
        )
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions.")
    incidents = session.scalars(
        query.options(
            selectinload(Incident.events),
            selectinload(Incident.notifications),
        ).order_by(Incident.created_at.desc())
    ).unique().all()
    return [
        _incident_response(
            incident,
            include_location=False,
            include_private_activity=user.role == "user",
        )
        for incident in incidents
    ]


@router.get("/incidents/{incident_id}", response_model=IncidentResponse)
def get_incident(
    incident_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(require_active_user),
) -> dict:
    incident = _authorized_incident(session, incident_id, user)
    is_owner = user.role == "user" and incident.user_id == user.id
    return _incident_response(
        incident,
        include_location=is_owner,
        include_private_activity=is_owner,
    )


@router.get("/incidents/{incident_id}/report")
def download_incident_report(
    incident_id: int,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
) -> Response:
    incident = session.scalar(
        select(Incident)
        .options(selectinload(Incident.events))
        .where(Incident.id == incident_id, Incident.user_id == owner.id)
    )
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found.",
        )
    assessments = session.scalars(
        select(AssessmentRecord)
        .where(
            AssessmentRecord.incident_id == incident.id,
            AssessmentRecord.user_id == owner.id,
        )
        .order_by(AssessmentRecord.created_at, AssessmentRecord.id)
    ).all()
    notifications = session.scalars(
        select(NotificationAttempt)
        .where(NotificationAttempt.incident_id == incident.id)
        .order_by(NotificationAttempt.created_at, NotificationAttempt.id)
    ).all()
    evidence_records = session.scalars(
        select(Evidence)
        .where(
            Evidence.incident_id == incident.id,
            Evidence.owner_user_id == owner.id,
        )
        .order_by(Evidence.created_at, Evidence.id)
    ).all()
    report = build_incident_report(
        incident,
        assessments,
        notifications,
        evidence_records,
    )
    return Response(
        content=report,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="SHIELD-Incident-{incident.reference}.pdf"'
            )
        },
    )


@router.post("/incidents/{incident_id}/cancel", response_model=IncidentResponse)
def cancel_incident(
    incident_id: int,
    payload: CancelIncidentRequest,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("user")),
) -> dict:
    incident = _load_incident(session, incident_id)
    if incident is None or incident.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")
    if incident.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only active incidents can be cancelled.",
        )
    now = datetime.now(timezone.utc)
    incident.status = "CANCELLED"
    incident.cancelled_at = now
    incident.cancellation_reason = payload.reason.strip() if payload.reason else None
    session.add(
        IncidentEvent(
            incident_id=incident.id,
            actor_user_id=user.id,
            event_type="SOS_CANCELLED",
            detail=incident.cancellation_reason,
            created_at=now,
        )
    )
    _audit(session, user.id, "sos_cancelled", incident.id)
    session.commit()
    session.expire(incident, ["events", "notifications"])
    return _incident_response(
        _load_incident(session, incident.id),
        include_location=True,
        include_private_activity=True,
    )


@router.post("/incidents/{incident_id}/resolve", response_model=IncidentResponse)
def resolve_incident(
    incident_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(require_active_user),
) -> dict:
    incident = _authorized_incident(session, incident_id, user)
    if incident.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only active incidents can be resolved.",
        )
    now = datetime.now(timezone.utc)
    incident.status = "RESOLVED"
    incident.resolved_at = now
    session.add(
        IncidentEvent(
            incident_id=incident.id,
            actor_user_id=user.id,
            event_type="INCIDENT_RESOLVED",
            created_at=now,
        )
    )
    _audit(session, user.id, "incident_resolved", incident.id)
    session.commit()
    session.expire(incident, ["events", "notifications"])
    is_owner = user.role == "user" and incident.user_id == user.id
    return _incident_response(
        _load_incident(session, incident.id),
        include_location=is_owner,
        include_private_activity=is_owner,
    )


@router.post("/admin/incidents/{incident_id}/assign/{responder_id}")
def assign_incident(
    incident_id: int,
    responder_id: int,
    session: Session = Depends(get_db),
    administrator: User = Depends(require_role("administrator")),
) -> dict[str, str]:
    incident = session.get(Incident, incident_id)
    responder = session.get(User, responder_id)
    if incident is None or responder is None or responder.role != "authorized_responder":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident or responder not found.")
    if not responder.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Responder account is inactive.")
    if incident.status != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only active incidents can be assigned.")
    assignment = IncidentAssignment(
        incident_id=incident.id,
        responder_id=responder.id,
        assigned_by_id=administrator.id,
    )
    session.add(assignment)
    session.add(
        IncidentEvent(
            incident_id=incident.id,
            actor_user_id=administrator.id,
            event_type="RESPONDER_ASSIGNED",
        )
    )
    _audit(session, administrator.id, "incident_responder_assigned", incident.id)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Responder is already assigned.")
    return {"detail": "Responder assigned."}
