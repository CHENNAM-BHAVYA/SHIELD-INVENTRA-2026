from sqlalchemy import inspect
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.security import create_access_token, decode_access_token, hash_password, verify_password


def make_test_app(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'shield-test.db').as_posix()}",
        secret_key="test-secret-key-that-is-at-least-32-characters",
    )
    return create_app(settings)


def test_health_and_database_tables(tmp_path):
    application = make_test_app(tmp_path)
    with TestClient(application) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "database": "connected"}
        tables = set(inspect(application.state.engine).get_table_names())
        assert {
            "users",
            "incidents",
            "evidence",
            "authorized_contacts",
            "audit_logs",
            "assessment_records",
            "sos_idempotency",
            "login_attempt_buckets",
        }.issubset(tables)
        with application.state.engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1


def test_root_and_static_assets_are_accessible(tmp_path):
    with TestClient(make_test_app(tmp_path)) as client:
        root = client.get("/")
        stylesheet = client.get("/static/styles.css")
        manifest = client.get("/static/manifest.webmanifest")
        favicon = client.get("/static/favicon.svg")
        service_worker = client.get("/sw.js")
        offline_queue = client.get("/static/offline-queue.js")
        safety_timer = client.get("/static/safety-timer.js")
        offline_page = client.get("/static/offline.html")
        private_api = client.get("/api/users/me")

        assert root.status_code == 200
        assert "SHIELD" in root.text
        assert 'id="dashboard-metrics"' in root.text
        assert 'id="dashboard-latest-activity"' in root.text
        assert 'id="incident-search"' in root.text
        assert 'id="incident-status-filter"' in root.text
        assert 'id="incident-sort"' in root.text
        assert 'id="safety-timer-duration"' in root.text
        assert 'id="safety-timer-sos"' in root.text
        assert "It never assumes an emergency" in root.text
        assert stylesheet.status_code == 200
        assert "--page:" in stylesheet.text
        assert manifest.status_code == 200
        assert favicon.status_code == 200
        assert "<svg" in favicon.text
        assert service_worker.status_code == 200
        assert 'const CACHE_NAME = "shield-shell-v12"' in service_worker.text
        assert '"/static/favicon.svg"' in service_worker.text
        assert offline_queue.status_code == 200
        assert safety_timer.status_code == 200
        assert "ShieldSafetyTimer" in safety_timer.text
        assert offline_page.status_code == 200
        assert '/static/styles.css' in offline_page.text
        assert "<style>" not in offline_page.text
        assert root.headers["x-content-type-options"] == "nosniff"
        assert root.headers["x-frame-options"] == "DENY"
        assert root.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert "default-src 'self'" in root.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in root.headers["content-security-policy"]
        assert private_api.status_code == 401
        assert private_api.headers["cache-control"] == "no-store"
        assert 'requestUrl.pathname.startsWith("/api/")' in service_worker.text
        shell_assets = service_worker.text.split("const APP_SHELL = [", 1)[1].split("];", 1)[0]
        assert "/api/" not in shell_assets
        assert "shield-offline-actions" in offline_queue.text
        assert "Authorization" not in offline_queue.text


def test_password_hashing_and_access_token_helpers():
    settings = Settings(
        secret_key="test-secret-key-that-is-at-least-32-characters",
    )
    password_hash = hash_password("a-long-demo-password")
    assert password_hash != "a-long-demo-password"
    assert verify_password("a-long-demo-password", password_hash)
    assert not verify_password("incorrect-password", password_hash)

    token = create_access_token("demo-user", settings)
    assert decode_access_token(token, settings)["sub"] == "demo-user"
