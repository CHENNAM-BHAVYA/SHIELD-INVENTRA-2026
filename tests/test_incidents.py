from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import Settings
from app.database import initialize_database
from app.main import create_app
from app.models import (
    AssessmentRecord,
    AuditLog,
    Incident,
    NotificationAttempt,
    SosIdempotency,
    User,
)
from app.security import hash_password


PASSWORD = "StrongPass123"


def make_app(tmp_path, database_name="incidents.db"):
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / database_name).as_posix()}",
        secret_key="incident-test-secret-key-that-is-at-least-32-characters",
    )
    return create_app(settings)


def register(client, email="owner@example.com"):
    return client.post("/api/auth/register", json={
        "full_name": "Incident Owner",
        "email": email,
        "password": PASSWORD,
    })


def login(client, email, password=PASSWORD):
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def add_user(app, email, role):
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
        session.refresh(user)
        return user.id


def activate(client, headers, **values):
    return client.post("/api/incidents/sos", headers=headers, json=values)


def test_sos_activation_history_and_notification_are_simulated(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        headers = login(client, "owner@example.com")

        assert client.post("/api/incidents/sos", json={}).status_code == 401
        response = activate(client, headers, description="Need help", share_location=False)
        assert response.status_code == 201
        incident = response.json()
        assert incident["status"] == "ACTIVE"
        assert incident["description"] == "Need help"
        assert incident["location_shared"] is False
        assert incident["latitude"] is None
        assert incident["longitude"] is None
        assert incident["notification_status"] == "SIMULATED"
        assert incident["notifications"][0]["status"] == "SIMULATED"
        assert "DELIVERED" not in str(incident)
        assert datetime.fromisoformat(incident["activated_at"]).utcoffset().total_seconds() == 0
        assert datetime.fromisoformat(incident["created_at"]).utcoffset().total_seconds() == 0
        assert datetime.fromisoformat(incident["updated_at"]).utcoffset().total_seconds() == 0

        repeated = activate(client, headers)
        assert repeated.status_code == 409
        history = client.get("/api/incidents", headers=headers)
        assert history.status_code == 200
        assert len(history.json()) == 1
        assert history.json()[0]["reference"] == incident["reference"]
        details = client.get(f"/api/incidents/{incident['id']}", headers=headers)
        assert details.status_code == 200
        assert [event["event_type"] for event in details.json()["events"]] == [
            "SOS_ACTIVATED",
            "NOTIFICATION_SIMULATED",
        ]


def test_sos_idempotency_replays_result_and_rejects_changed_payload(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        headers = login(client, "owner@example.com")
        key = "123e4567-e89b-12d3-a456-426614174000"

        first = client.post(
            "/api/incidents/sos",
            headers={**headers, "Idempotency-Key": key},
            json={"description": "Need help"},
        )
        replay = client.post(
            "/api/incidents/sos",
            headers={**headers, "Idempotency-Key": key},
            json={"description": "Need help"},
        )
        changed_payload = client.post(
            "/api/incidents/sos",
            headers={**headers, "Idempotency-Key": key},
            json={"description": "Different request"},
        )

        assert first.status_code == 201
        assert replay.status_code == 200
        assert replay.headers["Idempotency-Replayed"] == "true"
        assert replay.json()["id"] == first.json()["id"]
        assert changed_payload.status_code == 409
        with app.state.session_factory() as session:
            assert session.query(Incident).count() == 1
            assert session.query(NotificationAttempt).count() == 1
            assert session.query(AssessmentRecord).count() == 1


def test_concurrent_sos_retries_with_same_key_create_one_incident(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        headers = login(client, "owner@example.com")
        key = "123e4567-e89b-12d3-a456-426614174001"
        barrier = Barrier(2)

        def submit():
            barrier.wait(timeout=5)
            return client.post(
                "/api/incidents/sos",
                headers={**headers, "Idempotency-Key": key},
                json={"description": "Concurrent request"},
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _index: submit(), range(2)))

        assert all(response.status_code in {200, 201} for response in responses)
        assert len({response.json()["id"] for response in responses}) == 1
        with app.state.session_factory() as session:
            assert session.query(Incident).count() == 1
            assert session.query(NotificationAttempt).count() == 1
            assert session.query(AssessmentRecord).count() == 1


def test_sos_idempotency_keys_are_scoped_to_authenticated_owner(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client, "owner@example.com")
        register(client, "other@example.com")
        owner_headers = login(client, "owner@example.com")
        other_headers = login(client, "other@example.com")
        key = "123e4567-e89b-12d3-a456-426614174002"

        owner_incident = client.post(
            "/api/incidents/sos",
            headers={**owner_headers, "Idempotency-Key": key},
            json={},
        )
        other_incident = client.post(
            "/api/incidents/sos",
            headers={**other_headers, "Idempotency-Key": key},
            json={},
        )
        owner_replay = client.post(
            "/api/incidents/sos",
            headers={**owner_headers, "Idempotency-Key": key},
            json={},
        )

        assert owner_incident.status_code == 201
        assert other_incident.status_code == 201
        assert other_incident.json()["id"] != owner_incident.json()["id"]
        assert owner_replay.status_code == 200
        assert owner_replay.json()["id"] == owner_incident.json()["id"]


def test_owner_isolation_and_cancellation_lifecycle(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client, "owner@example.com")
        register(client, "other@example.com")
        owner_headers = login(client, "owner@example.com")
        other_headers = login(client, "other@example.com")
        incident = activate(client, owner_headers).json()

        assert client.get("/api/incidents", headers=other_headers).json() == []
        assert client.get(f"/api/incidents/{incident['id']}", headers=other_headers).status_code == 404
        assert client.post(
            f"/api/incidents/{incident['id']}/cancel",
            headers=other_headers,
            json={},
        ).status_code == 404

        cancelled = client.post(
            f"/api/incidents/{incident['id']}/cancel",
            headers=owner_headers,
            json={"reason": "False alarm"},
        )
        assert cancelled.status_code == 200
        result = cancelled.json()
        assert result["status"] == "CANCELLED"
        assert result["cancelled_at"]
        assert result["events"][-1]["event_type"] == "SOS_CANCELLED"
        with app.state.session_factory() as session:
            persisted = session.get(Incident, incident["id"])
            assert persisted.status == "CANCELLED"
            assert session.query(AuditLog).filter_by(
                action="sos_cancelled",
                resource_id=str(incident["id"]),
            ).count() == 1

        again = client.post(
            f"/api/incidents/{incident['id']}/cancel",
            headers=owner_headers,
            json={},
        )
        assert again.status_code == 409
        resolve_cancelled = client.post(
            f"/api/incidents/{incident['id']}/resolve",
            headers=owner_headers,
        )
        assert resolve_cancelled.status_code == 409


def test_location_requires_explicit_opt_in_and_is_not_in_history_list(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        headers = login(client, "owner@example.com")
        rejected = activate(client, headers, latitude=12.4, longitude=77.6)
        assert rejected.status_code == 422

        shared = activate(
            client,
            headers,
            share_location=True,
            latitude=12.4,
            longitude=77.6,
        )
        assert shared.status_code == 201
        assert shared.json()["location_shared"] is True
        assert shared.json()["latitude"] == 12.4
        listing = client.get("/api/incidents", headers=headers).json()[0]
        assert listing["location_shared"] is True
        assert listing["latitude"] is None
        assert listing["longitude"] is None


def test_responder_only_sees_explicitly_assigned_incidents(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        owner_headers = login(client, "owner@example.com")
        incident = activate(
            client,
            owner_headers,
            share_location=True,
            latitude=1.2,
            longitude=3.4,
        ).json()
        responder_id = add_user(app, "responder@example.com", "authorized_responder")
        add_user(app, "admin@example.com", "administrator")
        responder_headers = login(client, "responder@example.com")
        admin_headers = login(client, "admin@example.com")

        assert client.get("/api/incidents", headers=responder_headers).json() == []
        assert client.get(
            f"/api/incidents/{incident['id']}",
            headers=responder_headers,
        ).status_code == 404
        assert client.get("/api/incidents", headers=admin_headers).status_code == 403

        assigned = client.post(
            f"/api/admin/incidents/{incident['id']}/assign/{responder_id}",
            headers=admin_headers,
        )
        assert assigned.status_code == 200
        assert client.post(
            f"/api/admin/incidents/{incident['id']}/assign/{responder_id}",
            headers=admin_headers,
        ).status_code == 409

        responder_history = client.get("/api/incidents", headers=responder_headers)
        assert responder_history.status_code == 200
        assert len(responder_history.json()) == 1
        assert responder_history.json()[0]["latitude"] is None
        responder_detail = client.get(
            f"/api/incidents/{incident['id']}",
            headers=responder_headers,
        )
        assert responder_detail.status_code == 200
        assert responder_detail.json()["latitude"] is None
        assert responder_detail.json()["longitude"] is None
        assert responder_detail.json()["location_shared"] is False
        assert responder_detail.json()["notifications"] == []
        assert responder_detail.json()["location_included_in_simulated_notifications"] is False
        assert all(
            not event["event_type"].startswith(
                ("EVIDENCE_", "ASSESSMENT_", "NOTIFICATION_")
            )
            for event in responder_detail.json()["events"]
        )
        assert client.get(
            f"/api/incidents/{incident['id']}",
            headers=admin_headers,
        ).status_code == 404


def test_legacy_incident_migration_preserves_rows_and_evidence_links(tmp_path):
    database_path = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{database_path}")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(320) NOT NULL UNIQUE, "
            "password_hash VARCHAR(512) NOT NULL, role VARCHAR(32) NOT NULL, "
            "is_active BOOLEAN NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO users VALUES (1, 'legacy@example.com', 'hash', 'user', 1, "
            "'2025-01-01 00:00:00', '2025-01-01 00:00:00')"
        )
        connection.exec_driver_sql(
            "CREATE TABLE incidents (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL "
            "REFERENCES users(id) ON DELETE CASCADE, title VARCHAR(160) NOT NULL, summary TEXT, "
            "status VARCHAR(16) NOT NULL CHECK(status IN ('draft','open','closed')), "
            "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO incidents VALUES (7, 1, 'Legacy incident', NULL, 'open', "
            "'2025-01-02 00:00:00', '2025-01-02 00:00:00')"
        )
        connection.exec_driver_sql(
            "CREATE TABLE evidence (id INTEGER PRIMARY KEY, incident_id INTEGER NOT NULL "
            "REFERENCES incidents(id) ON DELETE CASCADE, filename VARCHAR(255) NOT NULL, "
            "storage_key VARCHAR(512) NOT NULL UNIQUE, sha256_hash VARCHAR(64) NOT NULL, "
            "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO evidence VALUES (9, 7, 'synthetic.txt', 'legacy-key', "
            "'0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef', "
            "'2025-01-02 00:00:00', '2025-01-02 00:00:00')"
        )

    initialize_database(engine)
    with engine.connect() as connection:
        queue_owner_key = connection.execute(
            text("SELECT queue_owner_key FROM users WHERE id=1")
        ).scalar_one()
        incident = connection.execute(
            text("SELECT id, reference, status, activated_at FROM incidents WHERE id=7")
        ).one()
        evidence = connection.execute(
            text(
                "SELECT incident_id, owner_user_id, file_type, file_size, sha256_hash, "
                "status, integrity_verified_at FROM evidence WHERE id=9"
            )
        ).one()
        assert incident.id == 7
        assert len(queue_owner_key) == 36
        assert incident.reference
        assert incident.status == "ACTIVE"
        assert incident.activated_at == "2025-01-02 00:00:00"
        assert evidence.incident_id == 7
        assert evidence.owner_user_id == 1
        assert evidence.file_type == "application/octet-stream"
        assert evidence.file_size == 0
        assert evidence.sha256_hash == (
            "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        )
        assert evidence.status == "UNVERIFIED"
        assert evidence.integrity_verified_at is None
        incident_column_defaults = {
            row[1]: row[4]
            for row in connection.exec_driver_sql("PRAGMA table_info(incidents)")
        }
        assert incident_column_defaults["created_at"] == "CURRENT_TIMESTAMP"
        assert incident_column_defaults["updated_at"] == "CURRENT_TIMESTAMP"
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    engine.dispose()


def test_sos_with_legacy_incident_timestamps_rolls_back_and_retries_idempotently(
    tmp_path,
):
    database_path = tmp_path / "legacy-timestamps.db"
    engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, "
            "email VARCHAR(320) NOT NULL UNIQUE, password_hash VARCHAR(512) NOT NULL, "
            "role VARCHAR(32) NOT NULL, is_active BOOLEAN NOT NULL, "
            "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE incidents ("
            "id INTEGER NOT NULL PRIMARY KEY, reference VARCHAR(36) NOT NULL UNIQUE, "
            "user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, "
            "title VARCHAR(160) NOT NULL, summary TEXT, status VARCHAR(16) NOT NULL "
            "CHECK (status IN ('DRAFT','ACTIVE','CANCELLED','RESOLVED')), "
            "activation_source VARCHAR(32) NOT NULL, activated_at DATETIME, "
            "cancelled_at DATETIME, resolved_at DATETIME, cancellation_reason VARCHAR(500), "
            "latitude FLOAT, longitude FLOAT, created_at DATETIME NOT NULL, "
            "updated_at DATETIME NOT NULL, "
            "include_location_in_notifications BOOLEAN NOT NULL DEFAULT 0, "
            "CHECK ((latitude IS NULL AND longitude IS NULL) OR "
            "(latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)))"
        )
    engine.dispose()

    app = make_app(tmp_path, "legacy-timestamps.db")
    key = "123e4567-e89b-12d3-a456-426614174003"
    with TestClient(app, raise_server_exceptions=False) as client:
        assert register(client).status_code == 201
        headers = login(client, "owner@example.com")
        with app.state.engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TRIGGER reject_sos_insert BEFORE INSERT ON incidents "
                "BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END"
            )

        failed = client.post(
            "/api/incidents/sos",
            headers={**headers, "Idempotency-Key": key},
            json={"description": "Need help"},
        )
        assert failed.status_code == 500
        with app.state.session_factory() as session:
            assert session.query(Incident).count() == 0
            assert session.query(SosIdempotency).count() == 0

        with app.state.engine.begin() as connection:
            connection.exec_driver_sql("DROP TRIGGER reject_sos_insert")
            timestamp_defaults = {
                row[1]: row[4]
                for row in connection.exec_driver_sql("PRAGMA table_info(incidents)")
            }
        assert timestamp_defaults["created_at"] is None
        assert timestamp_defaults["updated_at"] is None

        retried = client.post(
            "/api/incidents/sos",
            headers={**headers, "Idempotency-Key": key},
            json={"description": "Need help"},
        )
        replay = client.post(
            "/api/incidents/sos",
            headers={**headers, "Idempotency-Key": key},
            json={"description": "Need help"},
        )
        assert retried.status_code == 201
        assert replay.status_code == 200
        assert replay.headers["Idempotency-Replayed"] == "true"
        assert replay.json()["id"] == retried.json()["id"]
        for timestamp_name in ("created_at", "updated_at"):
            timestamp = datetime.fromisoformat(retried.json()[timestamp_name])
            assert timestamp.utcoffset().total_seconds() == 0
        with app.state.session_factory() as session:
            assert session.query(Incident).count() == 1
            assert session.query(AuditLog).filter_by(action="sos_activated").count() == 1
            assert session.query(SosIdempotency).count() == 1
