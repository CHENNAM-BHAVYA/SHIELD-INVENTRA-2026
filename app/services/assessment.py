"""Transparent, user-reported assessment rules; this is not a threat predictor."""

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import AssessmentRecord, AuditLog
from app.schemas import AssessmentInput


METHOD_VERSION = "rule-based-v1"

_CONCERN_LABELS = {
    "feeling_unsafe": "I feel unsafe",
    "thinks_followed": "I think someone is following me",
    "unwanted_repeated_contact": "Unwanted repeated contact",
    "unusual_situation": "An unusual situation",
    "journey_changed": "My journey changed unexpectedly",
}


def build_assessment(
    signals: AssessmentInput,
    *,
    explicit_sos: bool,
    assessed_at: datetime | None = None,
    assessment_id: int = 0,
    incident_id: int | None = None,
) -> dict:
    signal_values = signals.model_dump()
    concerns = [name for name in _CONCERN_LABELS if signal_values[name]]

    if explicit_sos:
        level = "USER_DECLARED_EMERGENCY"
        explanation = (
            "You explicitly activated SOS. That user action sets this level; "
            "SHIELD does not infer an emergency or contact anyone."
        )
        recommendation = (
            "Use the SOS incident controls as you choose. SHIELD has not contacted "
            "help; if you need immediate assistance, contact local emergency services yourself."
        )
    elif len(concerns) >= 2:
        level = "ELEVATED"
        explanation = (
            f"You reported {len(concerns)} distinct contextual concerns. This prototype "
            "maps two or more reported concerns to ELEVATED. Reports are not proof of a threat."
        )
        recommendation = (
            "Consider a next step that feels safe to you, such as contacting someone "
            "you trust or manually activating SOS. This assessment will not act for you."
        )
    elif concerns:
        level = "CAUTION"
        explanation = (
            "You reported one contextual concern. A single report maps to CAUTION; "
            "it does not establish that a threat exists."
        )
        recommendation = (
            "Consider reviewing your situation or contacting someone you trust. "
            "You can manually activate SOS at any assessment level."
        )
    else:
        level = "NORMAL"
        explanation = (
            "No contextual concerns were selected. NORMAL is not a guarantee of safety "
            "and does not override your judgment."
        )
        if signal_values["gps_movement"]:
            explanation += " GPS movement was reported but is not used to classify risk."
        recommendation = (
            "Continue according to your judgment. Manual SOS remains available if you choose."
        )

    considered = [
        {
            "signal": _CONCERN_LABELS[name],
            "reported": signal_values[name],
            "used_for_classification": True,
        }
        for name in _CONCERN_LABELS
    ]
    considered.extend(
        [
            {
                "signal": "GPS movement (user-reported)",
                "reported": signal_values["gps_movement"],
                "used_for_classification": False,
            },
            {
                "signal": "Explicit SOS activation",
                "reported": explicit_sos,
                "used_for_classification": True,
            },
        ]
    )
    return {
        "id": assessment_id,
        "level": level,
        "signals_considered": considered,
        "explanation": explanation,
        "recommended_action": recommendation,
        "assessed_at": assessed_at or datetime.now(timezone.utc),
        "method_version": METHOD_VERSION,
        "incident_id": incident_id,
    }


def record_assessment(
    session: Session,
    user_id: int,
    signals: AssessmentInput,
    *,
    explicit_sos: bool = False,
    incident_id: int | None = None,
) -> dict:
    result = build_assessment(
        signals,
        explicit_sos=explicit_sos,
        incident_id=incident_id,
    )
    record = AssessmentRecord(
        user_id=user_id,
        incident_id=incident_id,
        level=result["level"],
        signals_json=json.dumps(
            result["signals_considered"],
            ensure_ascii=True,
            separators=(",", ":"),
        ),
        explanation=result["explanation"],
        recommended_action=result["recommended_action"],
        method_version=result["method_version"],
        created_at=result["assessed_at"],
    )
    session.add(record)
    session.flush()
    result["id"] = record.id
    session.add(
        AuditLog(
            user_id=user_id,
            action="assessment_recorded",
            resource_type="assessment",
            resource_id=str(record.id),
        )
    )
    return result


def assessment_response(record: AssessmentRecord) -> dict:
    timestamp = record.created_at
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return {
        "id": record.id,
        "level": record.level,
        "signals_considered": json.loads(record.signals_json),
        "explanation": record.explanation,
        "recommended_action": record.recommended_action,
        "assessed_at": timestamp,
        "method_version": record.method_version,
        "incident_id": record.incident_id,
    }
