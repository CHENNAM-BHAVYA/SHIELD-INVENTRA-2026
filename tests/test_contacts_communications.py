from datetime import datetime, timezone
import pytest

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.database import create_database_engine, _migrate_sqlite_contacts
from app.main import create_app
from app.models import AuditLog, AuthorizedContact, Incident, NotificationAttempt


PASSWORD = "StrongPass123"


def make_app(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'contacts.db').as_posix()}",
        secret_key="contacts-test-secret-key-that-is-at-least-32-characters",
    )
    return create_app(settings)


def register_and_login(client, email):
    response = client.post(
        "/api/auth/register",
        json={"full_name": "Safety User", "email": email, "password": PASSWORD},
    )
    assert response.status_code == 201
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_contact(client, headers, **values):
    payload = {
        "display_name": "Trusted Contact",
        "relationship_label": "Friend",
        "channel": "SMS",
        "contact_reference": "+14155550123",
    }
    payload.update(values)
    return client.post("/api/contacts", headers=headers, json=payload)


def test_contact_crud_is_owner_only_and_validates_destinations(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/contacts").status_code == 401
        owner_headers = register_and_login(client, "owner@example.com")
        other_headers = register_and_login(client, "other@example.com")

        invalid = create_contact(
            client,
            owner_headers,
            channel="EMAIL",
            contact_reference="not-an-email",
        )
        assert invalid.status_code == 422
        assert create_contact(
            client,
            owner_headers,
            channel="WHATSAPP",
            contact_reference="555-1234",
        ).status_code == 422

        created = create_contact(client, owner_headers)
        assert created.status_code == 201
        contact = created.json()
        assert contact["channel"] == "SMS"
        assert contact["contact_reference"] == "+14155550123"
        contact_id = contact["id"]

        assert client.get("/api/contacts", headers=other_headers).json() == []
        assert client.patch(
            f"/api/contacts/{contact_id}",
            headers=other_headers,
            json={"display_name": "Takeover"},
        ).status_code == 404
        assert client.delete(
            f"/api/contacts/{contact_id}",
            headers=other_headers,
        ).status_code == 404

        updated = client.patch(
            f"/api/contacts/{contact_id}",
            headers=owner_headers,
            json={
                "display_name": "Updated Contact",
                "channel": "EMAIL",
                "contact_reference": "trusted@example.com",
            },
        )
        assert updated.status_code == 200
        assert updated.json()["display_name"] == "Updated Contact"
        assert updated.json()["channel"] == "EMAIL"
        assert updated.json()["contact_reference"] == "trusted@example.com"
        invalid_channel_change = client.patch(
            f"/api/contacts/{contact_id}",
            headers=owner_headers,
            json={"channel": "SMS"},
        )
        assert invalid_channel_change.status_code == 422

        assert client.delete(f"/api/contacts/{contact_id}", headers=owner_headers).status_code == 204
        assert client.get("/api/contacts", headers=owner_headers).json() == []
        with app.state.session_factory() as session:
            actions = session.scalars(
                select(AuditLog.action).where(AuditLog.resource_type == "authorized_contact")
            ).all()
            assert actions == [
                "authorized_contact_created",
                "authorized_contact_updated",
                "authorized_contact_deleted",
            ]


def test_simulated_contact_verification_is_private_and_resets_on_destination_change(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        owner_headers = register_and_login(client, "owner@example.com")
        other_headers = register_and_login(client, "other@example.com")
        contact = create_contact(client, owner_headers).json()
        assert contact["is_verified"] is False
        assert contact["verified_at"] is None

        assert client.post(
            f"/api/contacts/{contact['id']}/verification",
            headers=other_headers,
        ).status_code == 404
        started = client.post(
            f"/api/contacts/{contact['id']}/verification",
            headers=owner_headers,
            json={},
        )
        assert started.status_code == 200
        challenge = started.json()
        assert challenge["status"] == "SIMULATED"
        assert len(challenge["verification_code"]) == 6
        assert challenge["verification_code"].isdigit()
        assert "no email or SMS was sent" in challenge["message"]

        wrong_code = f"{(int(challenge['verification_code']) + 1) % 1_000_000:06d}"
        assert client.post(
            f"/api/contacts/{contact['id']}/verify",
            headers=owner_headers,
            json={"code": wrong_code},
        ).status_code == 400
        with app.state.session_factory() as session:
            stored = session.get(AuthorizedContact, contact["id"])
            assert stored.verification_code_digest != challenge["verification_code"]
            assert len(stored.verification_code_digest) == 64
            assert stored.verification_attempts == 1

        verified = client.post(
            f"/api/contacts/{contact['id']}/verify",
            headers=owner_headers,
            json={"code": challenge["verification_code"]},
        )
        assert verified.status_code == 200
        assert verified.json()["is_verified"] is True
        assert verified.json()["verified_at"] is not None
        assert "verification_code_digest" not in str(
            client.get("/api/contacts", headers=owner_headers).json()
        )

        same_destination = client.patch(
            f"/api/contacts/{contact['id']}",
            headers=owner_headers,
            json={"display_name": "Updated trusted contact"},
        )
        assert same_destination.json()["is_verified"] is True
        changed_destination = client.patch(
            f"/api/contacts/{contact['id']}",
            headers=owner_headers,
            json={
                "channel": "EMAIL",
                "contact_reference": "new-destination@example.com",
            },
        )
        assert changed_destination.status_code == 200
        assert changed_destination.json()["is_verified"] is False
        assert changed_destination.json()["verified_at"] is None
        assert client.post(
            f"/api/contacts/{contact['id']}/verification",
            headers=other_headers,
            json={},
        ).status_code == 404


def test_contact_verification_attempt_limit_and_expiry(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        headers = register_and_login(client, "owner@example.com")
        contact = create_contact(client, headers).json()
        challenge = client.post(
            f"/api/contacts/{contact['id']}/verification",
            headers=headers,
            json={},
        ).json()
        with app.state.session_factory() as session:
            stored = session.get(AuthorizedContact, contact["id"])
            stored.verification_expires_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
            session.commit()
        expired = client.post(
            f"/api/contacts/{contact['id']}/verify",
            headers=headers,
            json={"code": challenge["verification_code"]},
        )
        assert expired.status_code == 410

        challenge = client.post(
            f"/api/contacts/{contact['id']}/verification",
            headers=headers,
            json={},
        ).json()
        wrong_code = f"{(int(challenge['verification_code']) + 1) % 1_000_000:06d}"
        for attempt in range(5):
            response = client.post(
                f"/api/contacts/{contact['id']}/verify",
                headers=headers,
                json={"code": wrong_code},
            )
            assert response.status_code == (429 if attempt == 4 else 400)
        with app.state.session_factory() as session:
            stored = session.get(AuthorizedContact, contact["id"])
            assert stored.is_verified is False
            assert stored.verification_code_digest is None


def test_contact_verification_migration_preserves_existing_contacts(tmp_path):
    engine = create_database_engine(f"sqlite:///{(tmp_path / 'legacy-contacts.db').as_posix()}")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE authorized_contacts ("
                "id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, "
                "display_name VARCHAR(120) NOT NULL, "
                "contact_reference VARCHAR(320) NOT NULL, "
                "relationship_label VARCHAR(80), "
                "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO authorized_contacts "
                "(id, user_id, display_name, contact_reference, created_at, updated_at) "
                "VALUES (1, 7, 'Legacy contact', '+14155550123', "
                "'2026-01-01 00:00:00', '2026-01-01 00:00:00')"
            )
        _migrate_sqlite_contacts(engine)
        with engine.connect() as connection:
            row = connection.exec_driver_sql(
                "SELECT display_name, contact_reference, channel, is_verified, "
                "verification_attempts FROM authorized_contacts WHERE id = 1"
            ).one()
        assert row == ("Legacy contact", "+14155550123", "EMAIL", 0, 0)
    finally:
        engine.dispose()


def test_sos_notification_simulator_respects_contact_and_location_consent(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        headers = register_and_login(client, "owner@example.com")
        contact = create_contact(client, headers).json()
        second_contact = create_contact(
            client,
            headers,
            display_name="Second Contact",
            channel="EMAIL",
            contact_reference="second@example.com",
        ).json()
        response = client.post(
            "/api/incidents/sos",
            headers=headers,
            json={
                "share_location": True,
                "latitude": 12.25,
                "longitude": 77.5,
                "include_location_in_notifications": True,
            },
        )
        assert response.status_code == 201
        incident = response.json()
        assert len(incident["notifications"]) == 2
        assert incident["location_included_in_simulated_notifications"] is True
        assert all(item["status"] == "SIMULATED" for item in incident["notifications"])
        assert "contact_reference" not in str(incident)
        assert "DELIVERED" not in str(incident)

        communications = client.get(
            f"/api/incidents/{incident['id']}/communications",
            headers=headers,
        )
        assert communications.status_code == 200
        attempts = communications.json()
        assert {attempt["contact_name"] for attempt in attempts} == {
            contact["display_name"],
            second_contact["display_name"],
        }
        assert {attempt["channel"] for attempt in attempts} == {"SMS", "EMAIL"}
        assert all(attempt["status"] == "SIMULATED" for attempt in attempts)
        assert all(attempt["location_included"] is True for attempt in attempts)
        assert all("DEMO/SIMULATED" in attempt["diagnostic_message"] for attempt in attempts)
        assert "contact_reference" not in str(attempts)


def test_sos_without_location_and_without_notification_consent(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        headers = register_and_login(client, "owner@example.com")
        create_contact(client, headers)
        response = client.post(
            "/api/incidents/sos",
            headers=headers,
            json={"share_location": False},
        )
        assert response.status_code == 201
        incident = response.json()
        assert incident["location_shared"] is False
        assert incident["location_included_in_simulated_notifications"] is False
        attempt = client.get(
            f"/api/incidents/{incident['id']}/communications",
            headers=headers,
        ).json()[0]
        assert attempt["location_included"] is False

        invalid = client.post(
            "/api/incidents/sos",
            headers=headers,
            json={"include_location_in_notifications": True},
        )
        assert invalid.status_code == 422
        assert client.post(
            "/api/incidents/sos",
            headers=headers,
            json={"share_location": True, "latitude": 100, "longitude": 0},
        ).status_code == 422


def test_location_sharing_does_not_imply_notification_location_consent(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        headers = register_and_login(client, "owner@example.com")
        create_contact(client, headers)
        incident = client.post(
            "/api/incidents/sos",
            headers=headers,
            json={
                "share_location": True,
                "latitude": 51.5,
                "longitude": -0.12,
            },
        ).json()
        attempt = client.get(
            f"/api/incidents/{incident['id']}/communications",
            headers=headers,
        ).json()[0]
        assert incident["location_shared"] is True
        assert attempt["location_included"] is False


@pytest.mark.parametrize("eligible_status", ["PENDING", "FAILED"])
def test_communication_history_is_private_and_retry_is_idempotent(
    tmp_path, eligible_status
):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        owner_headers = register_and_login(client, "owner@example.com")
        other_headers = register_and_login(client, "other@example.com")
        contact = create_contact(client, owner_headers).json()
        incident_response = client.post(
            "/api/incidents/sos",
            headers=owner_headers,
            json={},
        )
        incident = incident_response.json()
        with app.state.session_factory() as session:
            attempt = session.scalar(
                select(NotificationAttempt).where(
                    NotificationAttempt.incident_id == incident["id"],
                    NotificationAttempt.contact_id == contact["id"],
                )
            )
            assert attempt is not None
            attempt.status = eligible_status
            attempt.diagnostic_message = "Synthetic failure for retry testing."
            session.commit()

        assert client.get(
            f"/api/incidents/{incident['id']}/communications",
            headers=other_headers,
        ).status_code == 404
        assert client.post(
            f"/api/incidents/{incident['id']}/notifications/999999/retry",
            headers=other_headers,
        ).status_code == 404
        history = client.get(
            f"/api/incidents/{incident['id']}/communications",
            headers=owner_headers,
        )
        assert history.status_code == 200
        previous = history.json()[0]
        assert previous["status"] == eligible_status
        assert previous["can_retry"] is True

        retry = client.post(
            f"/api/incidents/{incident['id']}/notifications/{previous['notification_id']}/retry",
            headers=owner_headers,
        )
        assert retry.status_code == 201
        assert retry.json()["status"] == "SIMULATED"
        assert retry.json()["retry_of_id"] == previous["notification_id"]
        assert "no communication was sent" in retry.json()["diagnostic_message"]
        repeated = client.post(
            f"/api/incidents/{incident['id']}/notifications/{previous['notification_id']}/retry",
            headers=owner_headers,
        )
        assert repeated.status_code == 409
        refreshed = client.get(
            f"/api/incidents/{incident['id']}/communications",
            headers=owner_headers,
        ).json()
        assert len(refreshed) == 2
        assert refreshed[0]["can_retry"] is False
        with app.state.session_factory() as session:
            assert session.query(AuditLog).filter_by(
                action="notification_retry_simulated"
            ).count() == 1
            assert session.get(Incident, incident["id"]) is not None


def test_contact_and_communication_api_rejects_non_user_roles(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        user_headers = register_and_login(client, "owner@example.com")
        incident = client.post(
            "/api/incidents/sos",
            headers=user_headers,
            json={},
        ).json()
        with app.state.session_factory() as session:
            from app.models import User
            from app.security import hash_password

            responder = User(
                email="responder@example.com",
                password_hash=hash_password(PASSWORD),
                role="authorized_responder",
                is_active=True,
                token_version=0,
            )
            session.add(responder)
            session.commit()
        responder_login = client.post(
            "/api/auth/login",
            json={"email": "responder@example.com", "password": PASSWORD},
        )
        responder_headers = {
            "Authorization": f"Bearer {responder_login.json()['access_token']}"
        }
        assert client.get("/api/contacts", headers=responder_headers).status_code == 403
        assert client.get(
            f"/api/incidents/{incident['id']}/communications",
            headers=responder_headers,
        ).status_code == 403


def test_sqlite_step5_migrations_preserve_legacy_contact_and_notification_data(tmp_path):
    from sqlalchemy import text

    from app.database import _migrate_sqlite_contacts, _migrate_sqlite_notifications

    app = make_app(tmp_path)
    with TestClient(app):
        engine = app.state.engine
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "INSERT INTO users (full_name, email, password_hash, role, is_active, "
                "token_version, queue_owner_key, created_at, updated_at) VALUES "
                "('Legacy', 'legacy@example.com', 'hash', 'user', 1, 0, "
                "'00000000-0000-4000-8000-000000000001', "
                "'2025-01-01 00:00:00', '2025-01-01 00:00:00')"
            )
            user_id = connection.exec_driver_sql("SELECT id FROM users WHERE email='legacy@example.com'").scalar_one()
            connection.exec_driver_sql(
                "INSERT INTO incidents (reference, user_id, title, status, activation_source, "
                "activated_at, include_location_in_notifications, created_at, updated_at) "
                "VALUES ('legacy-ref', ?, 'Legacy', 'ACTIVE', 'dashboard', "
                "'2025-01-01 00:00:00', 0, '2025-01-01 00:00:00', '2025-01-01 00:00:00')",
                (user_id,),
            )
            incident_id = connection.exec_driver_sql(
                "SELECT id FROM incidents WHERE reference='legacy-ref'"
            ).scalar_one()
            connection.exec_driver_sql("DROP TABLE notification_attempts")
            connection.exec_driver_sql(
                "CREATE TABLE notification_attempts (id INTEGER PRIMARY KEY, "
                "incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE, "
                "channel VARCHAR(24) NOT NULL, status VARCHAR(16) NOT NULL "
                "CHECK(status IN ('SIMULATED')), created_at DATETIME NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO notification_attempts VALUES "
                "(41, ?, 'DEMO', 'SIMULATED', '2025-01-01 00:00:00')",
                (incident_id,),
            )
            connection.exec_driver_sql("DROP TABLE authorized_contacts")
            connection.exec_driver_sql(
                "CREATE TABLE authorized_contacts (id INTEGER PRIMARY KEY, user_id INTEGER "
                "NOT NULL REFERENCES users(id) ON DELETE CASCADE, display_name VARCHAR(120) "
                "NOT NULL, contact_reference VARCHAR(320) NOT NULL, relationship_label VARCHAR(80), "
                "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO authorized_contacts VALUES "
                "(22, ?, 'Legacy contact', '+14155550123', 'Friend', "
                "'2025-01-01 00:00:00', '2025-01-01 00:00:00')",
                (user_id,),
            )
        _migrate_sqlite_contacts(engine)
        _migrate_sqlite_notifications(engine)
        with engine.connect() as connection:
            contact = connection.execute(
                text("SELECT id, channel FROM authorized_contacts WHERE id=22")
            ).one()
            attempt = connection.execute(
                text("SELECT id, incident_id, status FROM notification_attempts WHERE id=41")
            ).one()
            assert contact.id == 22
            assert contact.channel == "EMAIL"
            assert attempt.id == 41
            assert attempt.incident_id == incident_id
            assert attempt.status == "SIMULATED"
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
