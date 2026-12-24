from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_role
from app.models import AuditLog, User
from app.schemas import ResponderCreateRequest, ResponderStatusRequest, RoleChangeRequest, UserResponse
from app.security import hash_password


router = APIRouter(prefix="/api/admin", tags=["administration"])
require_administrator = require_role("administrator")


def audit(session: Session, action: str, actor_id: int, target_id: str) -> None:
    session.add(AuditLog(user_id=actor_id, action=action, resource_type="user", resource_id=target_id))


@router.post("/responders", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_responder(payload: ResponderCreateRequest, session: Session = Depends(get_db), administrator: User = Depends(require_administrator)) -> User:
    email = str(payload.email).strip().lower()
    if session.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with that email already exists.")
    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    user = User(full_name=payload.full_name.strip(), email=email, password_hash=password_hash, role="authorized_responder", is_active=True)
    session.add(user)
    try:
        session.flush()
        audit(session, "responder_creation", administrator.id, str(user.id))
        session.commit()
        session.refresh(user)
        return user
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with that email already exists.")


@router.get("/responders", response_model=list[UserResponse])
def list_responders(session: Session = Depends(get_db), _administrator: User = Depends(require_administrator)) -> list[User]:
    return list(session.scalars(select(User).where(User.role == "authorized_responder").order_by(User.id)).all())


@router.patch("/responders/{responder_id}/status", response_model=UserResponse)
def update_responder_status(responder_id: int, payload: ResponderStatusRequest, session: Session = Depends(get_db), administrator: User = Depends(require_administrator)) -> User:
    responder = session.get(User, responder_id)
    if responder is None or responder.role != "authorized_responder":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Responder account not found.")
    if responder.is_active != payload.is_active:
        responder.is_active = payload.is_active
        responder.token_version += 1
    action = "account_activation" if payload.is_active else "account_deactivation"
    audit(session, action, administrator.id, str(responder.id))
    session.commit()
    session.refresh(responder)
    return responder


@router.patch("/users/{user_id}/role", response_model=UserResponse)
def change_role(user_id: int, payload: RoleChangeRequest, session: Session = Depends(get_db), administrator: User = Depends(require_administrator)) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    if user.id == administrator.id and payload.role != "administrator":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="An administrator cannot remove their own administrator role.")
    if user.role != payload.role:
        user.role = payload.role
        user.token_version += 1
    audit(session, "role_change", administrator.id, str(user.id))
    session.commit()
    session.refresh(user)
    return user


@router.get("/audit")
def list_audit_logs(session: Session = Depends(get_db), _administrator: User = Depends(require_administrator)) -> list[dict]:
    logs = session.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(200)).all()
    return [
        {
            "id": log.id,
            "actor_id": log.user_id,
            "action": log.action,
            "resource_type": log.resource_type,
            "resource_id": log.resource_id,
            "created_at": log.created_at,
        }
        for log in logs
    ]
