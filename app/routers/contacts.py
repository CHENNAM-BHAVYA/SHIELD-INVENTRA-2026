from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import get_db
from app.dependencies import get_settings, require_role
from app.models import AuditLog, AuthorizedContact, User
from app.schemas import (
    ContactCreateRequest,
    ContactResponse,
    ContactUpdateRequest,
    ContactVerificationRequest,
    ContactVerificationStartedResponse,
    validate_contact_destination,
)


router = APIRouter(prefix="/api/contacts", tags=["contacts"])


def _contact_response(contact: AuthorizedContact) -> dict:
    return {
        "id": contact.id,
        "display_name": contact.display_name,
        "relationship_label": contact.relationship_label,
        "channel": contact.channel,
        "contact_reference": contact.contact_reference,
        "is_verified": contact.is_verified,
        "verified_at": contact.verified_at,
        "created_at": contact.created_at,
        "updated_at": contact.updated_at,
    }


def _owned_contact(session: Session, contact_id: int, owner_id: int) -> AuthorizedContact:
    contact = session.scalar(
        select(AuthorizedContact).where(
            AuthorizedContact.id == contact_id,
            AuthorizedContact.user_id == owner_id,
        )
    )
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found.")
    return contact


def _audit(session: Session, owner_id: int, action: str, contact_id: int) -> None:
    session.add(
        AuditLog(
            user_id=owner_id,
            action=action,
            resource_type="authorized_contact",
            resource_id=str(contact_id),
        )
    )


def _verification_digest(settings: Settings, owner_id: int, contact_id: int, code: str) -> str:
    message = f"contact-verification:{owner_id}:{contact_id}:{code}".encode("utf-8")
    return hmac.new(
        settings.secret_key.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()


@router.post("", response_model=ContactResponse, status_code=status.HTTP_201_CREATED)
def create_contact(
    payload: ContactCreateRequest,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
) -> dict:
    contact = AuthorizedContact(
        user_id=owner.id,
        display_name=payload.display_name,
        relationship_label=payload.relationship_label,
        channel=payload.channel,
        contact_reference=payload.contact_reference,
    )
    session.add(contact)
    session.flush()
    _audit(session, owner.id, "authorized_contact_created", contact.id)
    session.commit()
    session.refresh(contact)
    return _contact_response(contact)


@router.get("", response_model=list[ContactResponse])
def list_contacts(
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
) -> list[dict]:
    contacts = session.scalars(
        select(AuthorizedContact)
        .where(AuthorizedContact.user_id == owner.id)
        .order_by(AuthorizedContact.created_at, AuthorizedContact.id)
    ).all()
    return [_contact_response(contact) for contact in contacts]


@router.post(
    "/{contact_id}/verification",
    response_model=ContactVerificationStartedResponse,
)
def start_contact_verification(
    contact_id: int,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
    settings: Settings = Depends(get_settings),
) -> dict:
    contact = _owned_contact(session, contact_id, owner.id)
    if contact.is_verified:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This contact is already verified in the SHIELD simulator.",
        )
    code = f"{secrets.randbelow(1_000_000):06d}"
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
    contact.verification_code_digest = _verification_digest(
        settings, owner.id, contact.id, code
    )
    contact.verification_expires_at = expires_at
    contact.verification_attempts = 0
    _audit(session, owner.id, "contact_verification_started_simulated", contact.id)
    session.commit()
    return {
        "status": "SIMULATED",
        "verification_code": code,
        "expires_at": expires_at,
        "message": (
            "SIMULATED ONLY: no email or SMS was sent. Enter this demo code "
            "in SHIELD to complete the simulated workflow."
        ),
    }


@router.post("/{contact_id}/verify", response_model=ContactResponse)
def verify_contact(
    contact_id: int,
    payload: ContactVerificationRequest,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
    settings: Settings = Depends(get_settings),
) -> dict:
    contact = _owned_contact(session, contact_id, owner.id)
    if contact.is_verified:
        return _contact_response(contact)
    if contact.verification_code_digest is None or contact.verification_expires_at is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Start the simulated verification workflow first.",
        )
    now = datetime.now(timezone.utc)
    expires_at = contact.verification_expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        contact.verification_code_digest = None
        contact.verification_expires_at = None
        contact.verification_attempts = 0
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="The simulated verification code expired. Start a new workflow.",
        )
    if contact.verification_attempts >= 5:
        contact.verification_code_digest = None
        contact.verification_expires_at = None
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many code attempts. Start a new simulated verification.",
        )
    expected = _verification_digest(settings, owner.id, contact.id, payload.code)
    if not hmac.compare_digest(contact.verification_code_digest, expected):
        contact.verification_attempts += 1
        _audit(session, owner.id, "contact_verification_failed_simulated", contact.id)
        reached_limit = contact.verification_attempts >= 5
        if reached_limit:
            contact.verification_code_digest = None
            contact.verification_expires_at = None
        session.commit()
        if reached_limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many code attempts. Start a new simulated verification.",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The simulated verification code is incorrect.",
        )
    contact.is_verified = True
    contact.verified_at = now
    contact.verification_code_digest = None
    contact.verification_expires_at = None
    contact.verification_attempts = 0
    _audit(session, owner.id, "contact_verified_simulated", contact.id)
    session.commit()
    session.refresh(contact)
    return _contact_response(contact)


@router.patch("/{contact_id}", response_model=ContactResponse)
def update_contact(
    contact_id: int,
    payload: ContactUpdateRequest,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
) -> dict:
    contact = _owned_contact(session, contact_id, owner.id)
    changes = payload.model_dump(exclude_unset=True)
    channel = changes.get("channel", contact.channel)
    destination = changes.get("contact_reference", contact.contact_reference)
    if channel is None or destination is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A channel and valid destination are required.",
        )
    if "channel" in changes or "contact_reference" in changes:
        try:
            changes["contact_reference"] = validate_contact_destination(channel, destination)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
    destination_changed = (
        channel != contact.channel or destination != contact.contact_reference
    )
    for field, value in changes.items():
        setattr(contact, field, value)
    if destination_changed:
        contact.is_verified = False
        contact.verified_at = None
        contact.verification_code_digest = None
        contact.verification_expires_at = None
        contact.verification_attempts = 0
    _audit(session, owner.id, "authorized_contact_updated", contact.id)
    session.commit()
    session.refresh(contact)
    return _contact_response(contact)


@router.delete("/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(
    contact_id: int,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
) -> Response:
    contact = _owned_contact(session, contact_id, owner.id)
    _audit(session, owner.id, "authorized_contact_deleted", contact.id)
    session.delete(contact)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
