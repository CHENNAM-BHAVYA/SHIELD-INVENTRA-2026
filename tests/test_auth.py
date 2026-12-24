from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.models import AuditLog, LoginAttemptBucket, User
from app.security import hash_password


def make_app(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'auth-test.db').as_posix()}",
        secret_key="test-secret-key-that-is-at-least-32-characters",
        access_token_expire_minutes=15,
    )
    return create_app(settings)


def register(client, email="user@example.com", password="StrongPass123"):
    return client.post("/api/auth/register", json={
        "full_name": "Test User",
        "email": email,
        "password": password,
    })


def login(client, email="user@example.com", password="StrongPass123"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_registration_login_profile_and_password_change(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        response = register(client)
        assert response.status_code == 201
        assert "password_hash" not in response.json()
        queue_owner_key = response.json()["queue_owner_key"]
        assert len(queue_owner_key) == 36
        other_account = register(client, "other@example.com")
        assert other_account.status_code == 201
        assert other_account.json()["queue_owner_key"] != queue_owner_key

        duplicate = register(client)
        assert duplicate.status_code == 409

        weak = register(client, "weak@example.com", "weak")
        assert weak.status_code == 422

        logged_in = login(client)
        assert logged_in.status_code == 200
        assert logged_in.json()["user"]["queue_owner_key"] == queue_owner_key
        token = logged_in.json()["access_token"]
        profile = client.get("/api/users/me", headers=auth_headers(token))
        assert profile.status_code == 200
        assert profile.json()["role"] == "user"

        wrong = login(client, password="WrongPass123")
        assert wrong.status_code == 401

        patch = client.patch("/api/users/me", headers=auth_headers(token), json={"full_name": "Updated Name"})
        assert patch.status_code == 200
        assert patch.json()["full_name"] == "Updated Name"

        changed = client.post("/api/users/change-password", headers=auth_headers(token), json={
            "current_password": "StrongPass123",
            "new_password": "DifferentPass456",
        })
        assert changed.status_code == 200
        assert client.get("/api/users/me", headers=auth_headers(token)).status_code == 401


def test_invalid_expired_and_unauthenticated_tokens(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/users/me").status_code == 401
        assert client.get("/api/users/me", headers=auth_headers("invalid.token")).status_code == 401

        now = datetime.now(timezone.utc)
        expired = jwt.encode({
            "sub": "1",
            "role": "user",
            "tv": 0,
            "iat": now - timedelta(minutes=20),
            "exp": now - timedelta(minutes=5),
            "iss": "shield",
            "aud": "shield-api",
        }, app.state.settings.secret_key, algorithm="HS256")
        assert client.get("/api/users/me", headers=auth_headers(expired)).status_code == 401


def test_role_restrictions_and_responder_management(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        user_login = login(client).json()

        assert client.get("/api/admin/responders", headers=auth_headers(user_login["access_token"])).status_code == 403
        profile_attempt = client.patch("/api/users/me", headers=auth_headers(user_login["access_token"]), json={"role": "administrator"})
        assert profile_attempt.status_code == 422

        with app.state.session_factory() as session:
            admin = User(
                full_name="Administrator",
                email="admin@example.com",
                password_hash="$argon2id$test",
                role="administrator",
                is_active=True,
                token_version=0,
            )
            # Use the real hasher through the registration helper after a direct model setup.
            from app.security import hash_password
            admin.password_hash = hash_password("AdminPass123")
            session.add(admin)
            session.commit()
            session.refresh(admin)

        admin_login = client.post("/api/auth/login", json={
            "email": "admin@example.com",
            "password": "AdminPass123",
        })
        assert admin_login.status_code == 200
        admin_token = admin_login.json()["access_token"]

        created = client.post("/api/admin/responders", headers=auth_headers(admin_token), json={
            "full_name": "Responder One",
            "email": "responder@example.com",
            "password": "ResponderPass123",
        })
        assert created.status_code == 201
        responder_id = created.json()["id"]

        listed = client.get("/api/admin/responders", headers=auth_headers(admin_token))
        assert listed.status_code == 200
        assert len(listed.json()) == 1

        responder_login = client.post("/api/auth/login", json={
            "email": "responder@example.com",
            "password": "ResponderPass123",
        })
        assert responder_login.status_code == 200
        responder_token = responder_login.json()["access_token"]
        assert client.get("/api/admin/responders", headers=auth_headers(responder_token)).status_code == 403

        deactivated = client.patch(
            f"/api/admin/responders/{responder_id}/status",
            headers=auth_headers(admin_token),
            json={"is_active": False},
        )
        assert deactivated.status_code == 200
        assert client.post("/api/auth/login", json={
            "email": "responder@example.com",
            "password": "ResponderPass123",
        }).status_code == 403


def test_password_change_requires_current_password(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        token = login(client).json()["access_token"]
        response = client.post("/api/users/change-password", headers=auth_headers(token), json={
            "current_password": "WrongPass123",
            "new_password": "NewStrongPass456",
        })
        assert response.status_code == 400


def test_logout_revokes_all_existing_access_tokens(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        first_token = login(client).json()["access_token"]
        second_token = login(client).json()["access_token"]

        assert client.post(
            "/api/auth/logout",
            headers=auth_headers(first_token),
        ).status_code == 200
        assert client.get(
            "/api/users/me",
            headers=auth_headers(first_token),
        ).status_code == 401
        assert client.get(
            "/api/users/me",
            headers=auth_headers(second_token),
        ).status_code == 401


def test_login_is_throttled_after_repeated_failures(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        for _attempt in range(5):
            assert login(client, password="IncorrectPass123").status_code == 401

        blocked = login(client)
        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) > 0
        assert blocked.json()["detail"] == "Too many sign-in attempts. Try again later."
        with app.state.session_factory() as session:
            login_targets = session.scalars(
                select(AuditLog.resource_id).where(
                    AuditLog.action == "failed_login"
                )
            ).all()
            bucket_keys = session.scalars(
                select(LoginAttemptBucket.bucket_key)
            ).all()
            assert "user@example.com" not in login_targets
            assert len(bucket_keys) == 2
            assert all("user@example.com" not in key for key in bucket_keys)
            assert all("testclient" not in key for key in bucket_keys)


def test_concurrent_failed_logins_are_counted_atomically(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        barrier = Barrier(5)

        def fail_login(_index):
            barrier.wait(timeout=5)
            return login(client, password="IncorrectPass123").status_code

        with ThreadPoolExecutor(max_workers=5) as executor:
            statuses = list(executor.map(fail_login, range(5)))

        assert all(status in {401, 429} for status in statuses)
        assert login(client).status_code == 429


def test_modified_role_issuer_and_audience_claims_are_rejected(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        token = login(client).json()["access_token"]
        claims = jwt.get_unverified_claims(token)

        modified_role = dict(claims, role="administrator")
        forged_role_token = jwt.encode(
            modified_role,
            "attacker-controlled-secret",
            algorithm="HS256",
        )
        wrong_issuer_token = jwt.encode(
            dict(claims, iss="attacker"),
            app.state.settings.secret_key,
            algorithm="HS256",
        )
        wrong_audience_token = jwt.encode(
            dict(claims, aud="another-api"),
            app.state.settings.secret_key,
            algorithm="HS256",
        )

        for forged_token in (
            forged_role_token,
            wrong_issuer_token,
            wrong_audience_token,
        ):
            assert client.get(
                "/api/users/me",
                headers=auth_headers(forged_token),
            ).status_code == 401


def test_role_and_responder_status_changes_invalidate_old_tokens(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        register(client)
        user_token = login(client).json()["access_token"]
        with app.state.session_factory() as session:
            administrator = User(
                full_name="Administrator",
                email="admin@example.com",
                password_hash=hash_password("AdminPass123"),
                role="administrator",
                is_active=True,
                token_version=0,
            )
            session.add(administrator)
            session.commit()
        admin_token = login(
            client,
            email="admin@example.com",
            password="AdminPass123",
        ).json()["access_token"]

        with app.state.session_factory() as session:
            user_id = session.scalar(
                select(User.id).where(User.email == "user@example.com")
            )
        for role in ("administrator", "user"):
            changed = client.patch(
                f"/api/admin/users/{user_id}/role",
                headers=auth_headers(admin_token),
                json={"role": role},
            )
            assert changed.status_code == 200
        assert client.get(
            "/api/users/me",
            headers=auth_headers(user_token),
        ).status_code == 401

        created = client.post(
            "/api/admin/responders",
            headers=auth_headers(admin_token),
            json={
                "full_name": "Responder",
                "email": "responder@example.com",
                "password": "ResponderPass123",
            },
        )
        responder_id = created.json()["id"]
        responder_token = login(
            client,
            email="responder@example.com",
            password="ResponderPass123",
        ).json()["access_token"]
        for is_active in (False, True):
            changed = client.patch(
                f"/api/admin/responders/{responder_id}/status",
                headers=auth_headers(admin_token),
                json={"is_active": is_active},
            )
            assert changed.status_code == 200
        assert client.get(
            "/api/users/me",
            headers=auth_headers(responder_token),
        ).status_code == 401
        assert login(
            client,
            email="responder@example.com",
            password="ResponderPass123",
        ).status_code == 200
