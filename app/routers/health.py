"""Health and readiness endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.health import check_database


router = APIRouter(tags=["health"])


@router.get("/health")
def health_check(session: Session = Depends(get_db)) -> dict[str, str]:
    check_database(session)
    return {"status": "ok", "database": "connected"}
