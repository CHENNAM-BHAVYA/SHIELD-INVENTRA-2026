from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.models import IncidentEvent, User
from app.security import hash_password


PASSWORD = "StrongPass123"


def make_app(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'dashboard.db').as_posix()}",
        secret_key="dashboard-test-secret-key-that-is-at-least-32-characters",
        evidence_storage_dir=tmp_path / "private-evidence",
    )
    return create_app(settings)


def register_and_login(client, email):
    registered = client.post(
        "/api/auth/register",
        json={"full_name": "Dashboard User", "email": email, "password": PASSWORD},
    )
    assert registered.status_code == 201
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_role_user(app, email, role):
    with app.state.session_factory() as session:
        user = User(
            full_name=email.split("@")[0],
            email=email,
            password_hash=hash_password(PASSWORD),
            role=role,
            is_active=True,
            token_version=0,
        )
        session.add(user)
        session.commit()
        return user.id


def test_owner_dashboard_records_assessment_and_communication_activity(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        owner_headers = register_and_login(client, "owner@example.com")
        other_headers = register_and_login(client, "other@example.com")
        contact = client.post(
            "/api/contacts",
            headers=owner_headers,
            json={
                "display_name": "Synthetic contact",
                "relationship_label": "Test",
                "channel": "SMS",
                "contact_reference": "+15555550123",
            },
        )
        assert contact.status_code == 201

        activated = client.post(
            "/api/incidents/sos",
            headers=owner_headers,
            json={
                "description": "Synthetic dashboard record",
                "share_location": True,
                "include_location_in_notifications": True,
                "latitude": 12.5,
                "longitude": 45.25,
            },
        )
        assert activated.status_code == 201
        incident = activated.json()
        assert incident["location_included_in_simulated_notifications"] is True
        assert all(item["status"] == "SIMULATED" for item in incident["notifications"])

        listing = client.get("/api/incidents", headers=owner_headers)
        assert listing.status_code == 200
        assert len(listing.json()) == 1
        row = listing.json()[0]
        assert row["reference"] == incident["reference"]
        assert row["status"] == "ACTIVE"
        assert row["description"] == "Synthetic dashboard record"
        assert row["created_at"]
        assert row["updated_at"]
        assert row["location_shared"] is True
        assert row["location_included_in_simulated_notifications"] is True
        assert row["latitude"] is None
        assert row["longitude"] is None
        assert "contact_reference" not in listing.text
        assert "storage_key" not in listing.text

        assessment = client.post(
            "/api/assessment/evaluate",
            headers=owner_headers,
            json={"unusual_situation": True},
        )
        assert assessment.status_code == 200
        assert assessment.json()["incident_id"] == incident["id"]
        history = client.get("/api/assessment/history", headers=owner_headers)
        assert history.status_code == 200
        assert history.json()[0]["method_version"] == "rule-based-v1"
        assert history.json()[0]["signals_considered"]

        details = client.get(
            f"/api/incidents/{incident['id']}",
            headers=owner_headers,
        )
        assert details.status_code == 200
        assert details.json()["latitude"] == 12.5
        assert details.json()["longitude"] == 45.25
        assert all(event["created_at"] for event in details.json()["events"])

        communications = client.get(
            f"/api/incidents/{incident['id']}/communications",
            headers=owner_headers,
        )
        assert communications.status_code == 200
        assert communications.json()[0]["status"] == "SIMULATED"
        assert communications.json()[0]["location_included"] is True
        assert "contact_reference" not in communications.text
        assert client.get("/api/incidents", headers=other_headers).json() == []
        assert client.get(
            f"/api/incidents/{incident['id']}",
            headers=other_headers,
        ).status_code == 404
        assert client.get("/api/assessment/history", headers=other_headers).json() == []
        assert client.get(
            f"/api/incidents/{incident['id']}/communications",
            headers=other_headers,
        ).status_code == 404


def test_responder_dashboard_is_assignment_scoped_and_hides_owner_private_activity(
    tmp_path,
):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        owner_headers = register_and_login(client, "owner@example.com")
        activated = client.post(
            "/api/incidents/sos",
            headers=owner_headers,
            json={
                "share_location": True,
                "include_location_in_notifications": True,
                "latitude": 2.0,
                "longitude": 3.0,
            },
        )
        incident_id = activated.json()["id"]
        with app.state.session_factory() as session:
            owner = session.scalar(
                select(User).where(User.email == "owner@example.com")
            )
            session.add_all(
                [
                    IncidentEvent(
                        incident_id=incident_id,
                        actor_user_id=owner.id,
                        event_type="EVIDENCE_UPLOADED",
                        detail="Owner-only evidence activity",
                    ),
                    IncidentEvent(
                        incident_id=incident_id,
                        actor_user_id=owner.id,
                        event_type="ASSESSMENT_RECORDED",
                        detail="Owner-only assessment activity",
                    ),
                ]
            )
            session.commit()

        responder_id = create_role_user(app, "responder@example.com", "authorized_responder")
        unassigned_id = create_role_user(app, "unassigned@example.com", "authorized_responder")
        admin_id = create_role_user(app, "admin@example.com", "administrator")
        responder_headers = register_login_headers(client, "responder@example.com")
        unassigned_headers = register_login_headers(client, "unassigned@example.com")
        admin_headers = register_login_headers(client, "admin@example.com")

        assert client.get("/api/incidents", headers=responder_headers).json() == []
        assert client.get(
            f"/api/incidents/{incident_id}",
            headers=unassigned_headers,
        ).status_code == 404
        assigned = client.post(
            f"/api/admin/incidents/{incident_id}/assign/{responder_id}",
            headers=admin_headers,
        )
        assert assigned.status_code == 200

        history = client.get("/api/incidents", headers=responder_headers)
        assert history.status_code == 200
        assert len(history.json()) == 1
        row = history.json()[0]
        assert row["reference"] == activated.json()["reference"]
        assert row["latitude"] is None
        assert row["longitude"] is None
        assert row["location_shared"] is False
        assert row["location_included_in_simulated_notifications"] is False
        assert row["notification_status"] is None
        assert row["notifications"] == []
        assert all(
            not event["event_type"].startswith(
                ("EVIDENCE_", "ASSESSMENT_", "NOTIFICATION_")
            )
            for event in row["events"]
        )

        detail = client.get(
            f"/api/incidents/{incident_id}",
            headers=responder_headers,
        )
        assert detail.status_code == 200
        assert detail.json()["latitude"] is None
        assert detail.json()["longitude"] is None
        assert detail.json()["notifications"] == []
        assert all(
            not event["event_type"].startswith(
                ("EVIDENCE_", "ASSESSMENT_", "NOTIFICATION_")
            )
            for event in detail.json()["events"]
        )
        assert client.get(
            f"/api/incidents/{incident_id}/communications",
            headers=responder_headers,
        ).status_code == 403
        assert client.get("/api/assessment/history", headers=responder_headers).status_code == 403
        assert client.get("/api/contacts", headers=responder_headers).status_code == 403

        assert client.get("/api/incidents", headers=admin_headers).status_code == 403
        assert client.get(
            f"/api/incidents/{incident_id}",
            headers=admin_headers,
        ).status_code == 404
        assert client.get("/api/assessment/history", headers=admin_headers).status_code == 403
        assert client.get("/api/contacts", headers=admin_headers).status_code == 403
        assert unassigned_id != responder_id
        assert admin_id != responder_id


def register_login_headers(client, email):
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_dashboard_empty_state_authentication_and_invalid_incident_reference(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/incidents").status_code == 401
        assert client.get("/api/incidents/not-an-integer").status_code == 401

        headers = register_and_login(client, "empty@example.com")
        assert client.get("/api/incidents", headers=headers).json() == []
        assert client.get(
            "/api/incidents/not-an-integer",
            headers=headers,
        ).status_code == 422
        assert client.get(
            "/api/incidents/999999",
            headers=headers,
        ).status_code == 404
