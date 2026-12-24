from datetime import datetime, timezone
import hmac
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, Settings
from app.database import get_db
from app.dependencies import get_settings, require_role
from app.models import AuditLog, Evidence, Incident, IncidentEvent, User
from app.schemas import EvidenceResponse, EvidenceVerificationResponse
from app.services.evidence import (
    EvidenceStorageError,
    EvidenceTooLargeError,
    EvidenceUploadError,
    calculate_sha256,
    remove_stored_evidence,
    resolve_storage_path,
    resolve_storage_root,
    store_evidence_upload,
)


router = APIRouter(prefix="/api", tags=["evidence"])
logger = logging.getLogger("shield.evidence")
STATIC_DIR = PROJECT_ROOT / "app" / "static"


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _evidence_response(evidence: Evidence) -> dict:
    return {
        "id": evidence.id,
        "incident_id": evidence.incident_id,
        "filename": evidence.filename,
        "file_type": evidence.file_type,
        "file_size": evidence.file_size,
        "sha256_hash": evidence.sha256_hash,
        "uploaded_at": _utc(evidence.created_at),
        "status": evidence.status,
        "integrity_verified_at": (
            _utc(evidence.integrity_verified_at)
            if evidence.integrity_verified_at
            else None
        ),
    }


def _owned_incident(session: Session, incident_id: int, owner_id: int) -> Incident:
    incident = session.scalar(
        select(Incident).where(
            Incident.id == incident_id,
            Incident.user_id == owner_id,
        )
    )
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found.",
        )
    return incident


def _owned_evidence(session: Session, evidence_id: int, owner_id: int) -> Evidence:
    evidence = session.scalar(
        select(Evidence)
        .join(Incident, Evidence.incident_id == Incident.id)
        .where(
            Evidence.id == evidence_id,
            Evidence.owner_user_id == owner_id,
            Incident.user_id == owner_id,
        )
    )
    if evidence is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence not found.",
        )
    return evidence


def _record(
    session: Session,
    evidence: Evidence,
    user_id: int,
    action: str,
    event_type: str,
    detail: str,
) -> None:
    session.add(
        AuditLog(
            user_id=user_id,
            action=action,
            resource_type="evidence",
            resource_id=str(evidence.id),
        )
    )
    session.add(
        IncidentEvent(
            incident_id=evidence.incident_id,
            actor_user_id=user_id,
            event_type=event_type,
            detail=detail,
        )
    )


def _storage_root(settings: Settings) -> Path:
    try:
        return resolve_storage_root(settings.evidence_storage_dir, STATIC_DIR)
    except EvidenceStorageError as exc:
        logger.error("Configured evidence storage is unavailable.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Evidence storage is unavailable.",
        ) from exc


def _mark_missing_download(
    session: Session,
    evidence: Evidence,
    owner: User,
) -> None:
    evidence.status = "MISSING"
    _record(
        session,
        evidence,
        owner.id,
        "evidence_download_missing",
        "EVIDENCE_MISSING",
        "Evidence file was not available for download.",
    )
    session.commit()


@router.post(
    "/incidents/{incident_id}/evidence",
    response_model=EvidenceResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_evidence(
    incident_id: int,
    file: UploadFile = File(...),
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
    settings: Settings = Depends(get_settings),
) -> dict:
    incident = _owned_incident(session, incident_id, owner.id)
    storage_root = _storage_root(settings)
    try:
        stored = store_evidence_upload(
            file.file,
            file.filename,
            storage_root,
            settings.max_evidence_size_bytes,
        )
    except EvidenceTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="The evidence file exceeds the configured size limit.",
        ) from exc
    except EvidenceUploadError as exc:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=str(exc),
        ) from exc
    except EvidenceStorageError as exc:
        logger.error("Evidence storage operation failed.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Evidence storage is unavailable.",
        ) from exc

    evidence = Evidence(
        incident_id=incident.id,
        owner_user_id=owner.id,
        filename=stored.filename,
        storage_key=stored.storage_key,
        file_type=stored.file_type,
        file_size=stored.file_size,
        sha256_hash=stored.sha256_hash,
        status="UNVERIFIED",
    )
    try:
        session.add(evidence)
        session.flush()
        _record(
            session,
            evidence,
            owner.id,
            "evidence_uploaded",
            "EVIDENCE_UPLOADED",
            "Evidence file stored and initial checksum recorded.",
        )
        session.commit()
        session.refresh(evidence)
    except Exception:
        session.rollback()
        try:
            remove_stored_evidence(storage_root, stored.storage_key)
        except OSError:
            logger.exception("Could not remove evidence after metadata persistence failed.")
        raise
    return _evidence_response(evidence)


@router.get(
    "/incidents/{incident_id}/evidence",
    response_model=list[EvidenceResponse],
)
def list_evidence(
    incident_id: int,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
) -> list[dict]:
    incident = _owned_incident(session, incident_id, owner.id)
    evidence_rows = session.scalars(
        select(Evidence)
        .where(
            Evidence.incident_id == incident.id,
            Evidence.owner_user_id == owner.id,
        )
        .order_by(Evidence.created_at.desc(), Evidence.id.desc())
    ).all()
    return [_evidence_response(item) for item in evidence_rows]


@router.get("/evidence/{evidence_id}", response_model=EvidenceResponse)
def get_evidence(
    evidence_id: int,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
) -> dict:
    evidence = _owned_evidence(session, evidence_id, owner.id)
    return _evidence_response(evidence)


@router.get("/evidence/{evidence_id}/download")
def download_evidence(
    evidence_id: int,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    evidence = _owned_evidence(session, evidence_id, owner.id)
    storage_root = _storage_root(settings)
    path = resolve_storage_path(storage_root, evidence.storage_key)
    if path is None or not path.is_file():
        _mark_missing_download(session, evidence, owner)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence file not found.",
        )

    _record(
        session,
        evidence,
        owner.id,
        "evidence_downloaded",
        "EVIDENCE_DOWNLOADED",
        "Evidence file downloaded by its owner.",
    )
    session.commit()
    return FileResponse(
        path=path,
        media_type=evidence.file_type,
        filename=evidence.filename,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.post(
    "/evidence/{evidence_id}/verify",
    response_model=EvidenceVerificationResponse,
)
def verify_evidence(
    evidence_id: int,
    session: Session = Depends(get_db),
    owner: User = Depends(require_role("user")),
    settings: Settings = Depends(get_settings),
) -> dict:
    evidence = _owned_evidence(session, evidence_id, owner.id)
    _record(
        session,
        evidence,
        owner.id,
        "evidence_integrity_verification_requested",
        "EVIDENCE_VERIFICATION_REQUESTED",
        "Evidence integrity verification was requested.",
    )
    session.commit()

    storage_root = _storage_root(settings)
    path = resolve_storage_path(storage_root, evidence.storage_key)
    verified_at = datetime.now(timezone.utc)
    if path is None or not path.is_file():
        result = "MISSING"
    else:
        try:
            calculated_hash = calculate_sha256(path)
        except FileNotFoundError:
            result = "MISSING"
        except OSError as exc:
            logger.exception("Evidence integrity verification could not read a stored file.")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Evidence could not be verified.",
            ) from exc
        else:
            result = (
                "INTACT"
                if hmac.compare_digest(evidence.sha256_hash.lower(), calculated_hash)
                else "TAMPERED"
            )

    evidence.status = result
    evidence.integrity_verified_at = verified_at
    _record(
        session,
        evidence,
        owner.id,
        f"evidence_integrity_{result.lower()}",
        f"EVIDENCE_VERIFICATION_{result}",
        f"Evidence integrity verification result: {result}.",
    )
    session.commit()
    return {
        "evidence_id": evidence.id,
        "status": result,
        "sha256_hash": evidence.sha256_hash,
        "verified_at": verified_at,
    }
