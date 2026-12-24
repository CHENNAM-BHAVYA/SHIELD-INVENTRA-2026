from datetime import datetime

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import AuditLog, User
from app.security import hash_password


PASSWORD = "StrongPass123"


def make_app(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'assessment.db').as_posix()}",
        secret_key="assessment-test-secret-key-that-is-at-least-32-characters",
    )
    return create_app(settings)


def register(client, email):
    response = client.post("/api/auth/register", json={
        "full_name": "Assessment User",
        "email": email,
        "password": PASSWORD,
    })
    assert response.status_code == 201


def login_headers(client, email):
    response = client.post("/api/auth/login", json={
        "email": email,
        "password": PASSWORD,
    })
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_normal_caution_and_elevated_rules_are_explained(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client, "first@example.com")
        headers = login_headers(client, "first@example.com")

        normal = client.post("/api/assessment/evaluate", headers=headers, json={})
        assert normal.status_code == 200
        normal_result = normal.json()
        assert normal_result["level"] == "NORMAL"
        assert normal_result["explanation"]
        assert normal_result["recommended_action"]
        assert normal_result["method_version"] == "rule-based-v1"
        assert datetime.fromisoformat(normal_result["assessed_at"]).utcoffset().total_seconds() == 0

        caution = client.post(
            "/api/assessment/evaluate",
            headers=headers,
            json={"thinks_followed": True},
        )
        assert caution.status_code == 200
        assert caution.json()["level"] == "CAUTION"
        assert any(
            item["reported"] and item["used_for_classification"]
            for item in caution.json()["signals_considered"]
        )

        elevated = client.post(
            "/api/assessment/evaluate",
            headers=headers,
            json={
                "feeling_unsafe": True,
                "unwanted_repeated_contact": True,
            },
        )
        assert elevated.status_code == 200
        assert elevated.json()["level"] == "ELEVATED"
        assert "2 distinct contextual concerns" in elevated.json()["explanation"]
        with app.state.session_factory() as session:
            assert session.query(AuditLog).filter_by(
                action="assessment_recorded",
                resource_type="assessment",
            ).count() == 3


def test_gps_movement_alone_is_not_classified_as_a_threat(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client, "gps@example.com")
        headers = login_headers(client, "gps@example.com")

        response = client.post(
            "/api/assessment/evaluate",
            headers=headers,
            json={"gps_movement": True},
        )
        assert response.status_code == 200
        result = response.json()
        assert result["level"] == "NORMAL"
        gps_signal = next(
            signal for signal in result["signals_considered"]
            if signal["signal"].startswith("GPS movement")
        )
        assert gps_signal["reported"] is True
        assert gps_signal["used_for_classification"] is False
        assert "GPS movement" in result["explanation"]


def test_manual_sos_is_independent_and_sets_declared_emergency(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client, "sos@example.com")
        headers = login_headers(client, "sos@example.com")

        normal = client.post("/api/assessment/evaluate", headers=headers, json={})
        assert normal.json()["level"] == "NORMAL"
        sos = client.post("/api/incidents/sos", headers=headers, json={})
        assert sos.status_code == 201

        current = client.get("/api/assessment/current", headers=headers)
        assert current.status_code == 200
        result = current.json()
        assert result["level"] == "USER_DECLARED_EMERGENCY"
        assert result["incident_id"] == sos.json()["id"]
        assert any(
            signal["signal"] == "Explicit SOS activation" and signal["reported"]
            for signal in result["signals_considered"]
        )

        reevaluated = client.post("/api/assessment/evaluate", headers=headers, json={})
        assert reevaluated.json()["level"] == "USER_DECLARED_EMERGENCY"


def test_invalid_and_unauthenticated_assessment_requests_are_rejected(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.post("/api/assessment/evaluate", json={}).status_code == 401
        assert client.get("/api/assessment/current").status_code == 401
        assert client.get("/api/assessment/history").status_code == 401

        register(client, "invalid@example.com")
        headers = login_headers(client, "invalid@example.com")
        wrong_type = client.post(
            "/api/assessment/evaluate",
            headers=headers,
            json={"feeling_unsafe": "yes"},
        )
        assert wrong_type.status_code == 422
        unknown = client.post(
            "/api/assessment/evaluate",
            headers=headers,
            json={"latitude": 12.5},
        )
        assert unknown.status_code == 422
        forged_sos = client.post(
            "/api/assessment/evaluate",
            headers=headers,
            json={"sos_activated": True},
        )
        assert forged_sos.status_code == 422


def test_assessment_history_is_private_to_each_user(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client, "owner@example.com")
        register(client, "other@example.com")
        owner_headers = login_headers(client, "owner@example.com")
        other_headers = login_headers(client, "other@example.com")

        client.post(
            "/api/assessment/evaluate",
            headers=owner_headers,
            json={"unusual_situation": True},
        )
        own_history = client.get("/api/assessment/history", headers=owner_headers)
        other_history = client.get("/api/assessment/history", headers=other_headers)
        assert len(own_history.json()) == 1
        assert other_history.json() == []
        assert client.get("/api/assessment/current", headers=other_headers).json() is None


def test_only_user_role_can_access_assessment_history(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        for email, role in (
            ("responder@example.com", "authorized_responder"),
            ("admin@example.com", "administrator"),
        ):
            with app.state.session_factory() as session:
                session.add(User(
                    full_name=email.split("@")[0],
                    email=email,
                    password_hash=hash_password(PASSWORD),
                    role=role,
                    is_active=True,
                    token_version=0,
                ))
                session.commit()
            headers = login_headers(client, email)
            assert client.get("/api/assessment/history", headers=headers).status_code == 403
