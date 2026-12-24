from io import BytesIO

from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.config import Settings
from app.main import create_app
from app.models import Evidence, User
from app.security import create_access_token


PASSWORD = "StrongPass123"


def make_app(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'reports.db').as_posix()}",
        evidence_storage_dir=tmp_path / "private-evidence",
        secret_key="incident-report-test-secret-key-at-least-32-characters",
    )
    return create_app(settings)


def register_and_login(client, email):
    response = client.post(
        "/api/auth/register",
        json={"full_name": "Report Owner", "email": email, "password": PASSWORD},
    )
    assert response.status_code == 201
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_incident_report_is_owner_only_and_excludes_private_destinations(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        owner_headers = register_and_login(client, "report-owner@example.com")
        other_headers = register_and_login(client, "report-other@example.com")
        contact = client.post(
            "/api/contacts",
            headers=owner_headers,
            json={
                "display_name": "Synthetic Contact",
                "relationship_label": "Friend",
                "channel": "SMS",
                "contact_reference": "+14155550123",
            },
        )
        assert contact.status_code == 201
        incident_response = client.post(
            "/api/incidents/sos",
            headers=owner_headers,
            json={"description": "Synthetic report description"},
        )
        assert incident_response.status_code == 201
        incident = incident_response.json()

        assessment = client.post(
            "/api/assessment/evaluate",
            headers=owner_headers,
            json={"feeling_unsafe": True, "unwanted_repeated_contact": True},
        )
        assert assessment.status_code == 200
        assert assessment.json()["incident_id"] == incident["id"]

        evidence_bytes = b"\xFF\xD8\xFFsynthetic-harmless-jpeg-payload"
        uploaded = client.post(
            f"/api/incidents/{incident['id']}/evidence",
            headers=owner_headers,
            files={"file": ("synthetic-report.jpg", evidence_bytes, "image/jpeg")},
        )
        assert uploaded.status_code == 201
        assert client.post(
            f"/api/evidence/{uploaded.json()['id']}/verify",
            headers=owner_headers,
            json={},
        ).status_code == 200
        with app.state.session_factory() as session:
            evidence = session.get(Evidence, uploaded.json()["id"])
            storage_key = evidence.storage_key
            assert evidence.status == "INTACT"

        report_url = f"/api/incidents/{incident['id']}/report"
        assert client.get(report_url).status_code == 401
        assert client.get(report_url, headers=other_headers).status_code == 404
        response = client.get(report_url, headers=owner_headers)

        assert response.status_code == 200
        assert response.headers["content-type"] == "application/pdf"
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["content-disposition"].endswith(".pdf\"")
        assert response.content.startswith(b"%PDF-")
        assert evidence_bytes not in response.content

        text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(response.content)).pages)
        normalized_text = "".join(text.split())
        assert incident["reference"] in text
        assert "SIMULATED" in text
        assert (
            "ELEVATED" in normalized_text
            or "USER_DECLARED_EMERGENCY" in normalized_text
        )
        assert "synthetic-report.jpg" in text
        assert "SHA-256" in text
        assert "Report generated (UTC)" in text
        assert "not proof of legal admissibility" in text
        assert "+14155550123" not in text
        assert "Synthetic Contact" not in text
        assert str(tmp_path / "private-evidence") not in text
        assert storage_key not in text
        assert owner_headers["Authorization"].removeprefix("Bearer ") not in text


def test_incident_report_does_not_allow_responders_or_administrators(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        owner_headers = register_and_login(client, "report-owner@example.com")
        incident = client.post(
            "/api/incidents/sos",
            headers=owner_headers,
            json={},
        ).json()
        for role, email in (
            ("authorized_responder", "report-responder@example.com"),
            ("administrator", "report-admin@example.com"),
        ):
            register_and_login(client, email)
            with app.state.session_factory() as session:
                user = session.query(User).filter_by(email=email).one()
                user.role = role
                session.commit()
                token = create_access_token(
                    str(user.id),
                    app.state.settings,
                    role=user.role,
                    token_version=user.token_version,
                )
            response = client.get(
                f"/api/incidents/{incident['id']}/report",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert response.status_code == 403
