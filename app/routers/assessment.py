from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_role
from app.models import AssessmentRecord, Incident, User
from app.schemas import AssessmentInput, AssessmentResponse
from app.services.assessment import assessment_response, record_assessment


router = APIRouter(prefix="/api/assessment", tags=["assessment"])


@router.post("/evaluate", response_model=AssessmentResponse)
def evaluate_assessment(
    payload: AssessmentInput,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("user")),
) -> dict:
    active_incident_id = session.scalar(
        select(Incident.id)
        .where(
            Incident.user_id == user.id,
            Incident.status == "ACTIVE",
            Incident.activation_source == "dashboard",
        )
        .order_by(Incident.activated_at.desc())
        .limit(1)
    )
    result = record_assessment(
        session,
        user.id,
        payload,
        explicit_sos=active_incident_id is not None,
        incident_id=active_incident_id,
    )
    session.commit()
    return result


@router.get("/current", response_model=AssessmentResponse | None)
def current_assessment(
    session: Session = Depends(get_db),
    user: User = Depends(require_role("user")),
) -> dict | None:
    record = session.scalar(
        select(AssessmentRecord)
        .where(AssessmentRecord.user_id == user.id)
        .order_by(AssessmentRecord.created_at.desc(), AssessmentRecord.id.desc())
        .limit(1)
    )
    return assessment_response(record) if record is not None else None


@router.get("/history", response_model=list[AssessmentResponse])
def assessment_history(
    limit: int = Query(default=50, ge=1, le=100),
    session: Session = Depends(get_db),
    user: User = Depends(require_role("user")),
) -> list[dict]:
    records = session.scalars(
        select(AssessmentRecord)
        .where(AssessmentRecord.user_id == user.id)
        .order_by(AssessmentRecord.created_at.desc(), AssessmentRecord.id.desc())
        .limit(limit)
    ).all()
    return [assessment_response(record) for record in records]
