import hashlib
import pytest

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import PROJECT_ROOT, Settings
from app.main import create_app
from app.models import AuditLog, Evidence, Incident, IncidentEvent, User
from app.security import hash_password
from app.services.evidence import store_evidence_upload


PASSWORD = "StrongPass123"
JPEG_BYTES = b"\xff\xd8\xff\xe0synthetic-jpeg-data\xff\xd9"
PDF_BYTES = b"%PDF-1.7\nsynthetic PDF content\n%%EOF\n"
MP4_BYTES = b"\x00\x00\x00\x18ftypisomsynthetic-mp4-content"


def make_app(tmp_path, max_size=1024 * 1024, storage_dir=None):
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'evidence.db').as_posix()}",
        secret_key="evidence-test-secret-key-that-is-at-least-32-characters",
        evidence_storage_dir=storage_dir or tmp_path / "private-vault",
        max_evidence_size_bytes=max_size,
    )
    return create_app(settings)


def register_and_login(client, email):
    registered = client.post(
        "/api/auth/register",
        json={"full_name": "Evidence User", "email": email, "password": PASSWORD},
    )
    assert registered.status_code == 201
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_incident(client, headers):
    response = client.post("/api/incidents/sos", headers=headers, json={})
    assert response.status_code == 201
    return response.json()["id"]


def upload(client, headers, incident_id, filename, content, content_type):
    return client.post(
        f"/api/incidents/{incident_id}/evidence",
        headers=headers,
        files={"file": (filename, content, content_type)},
    )


def test_image_pdf_upload_metadata_and_secure_download(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        headers = register_and_login(client, "owner@example.com")
        incident_id = create_incident(client, headers)

        image = upload(
            client,
            headers,
            incident_id,
            r"..\private\photo.jpg",
            JPEG_BYTES,
            "application/octet-stream",
        )
        pdf = upload(
            client,
            headers,
            incident_id,
            "report.pdf",
            PDF_BYTES,
            "image/png",
        )
        assert image.status_code == 201
        assert pdf.status_code == 201
        image_record = image.json()
        pdf_record = pdf.json()
        assert image_record["filename"] == "photo.jpg"
        assert image_record["file_type"] == "image/jpeg"
        assert image_record["file_size"] == len(JPEG_BYTES)
        assert image_record["sha256_hash"] == hashlib.sha256(JPEG_BYTES).hexdigest()
        assert image_record["status"] == "UNVERIFIED"
        assert image_record["uploaded_at"]
        assert pdf_record["file_type"] == "application/pdf"
        assert pdf_record["sha256_hash"] == hashlib.sha256(PDF_BYTES).hexdigest()
        assert "storage_key" not in str(image.json())
        assert str(tmp_path / "private-vault") not in str(image.json())

        listing = client.get(
            f"/api/incidents/{incident_id}/evidence",
            headers=headers,
        )
        assert listing.status_code == 200
        assert len(listing.json()) == 2
        details = client.get(
            f"/api/evidence/{image_record['id']}",
            headers=headers,
        )
        assert details.status_code == 200
        assert "storage_key" not in details.text

        downloaded = client.get(
            f"/api/evidence/{image_record['id']}/download",
            headers=headers,
        )
        assert downloaded.status_code == 200
        assert downloaded.content == JPEG_BYTES
        assert downloaded.headers["content-type"].startswith("image/jpeg")
        assert downloaded.headers["x-content-type-options"] == "nosniff"
        assert "attachment" in downloaded.headers["content-disposition"].lower()

        stored_files = list((tmp_path / "private-vault").glob("*"))
        assert len(stored_files) == 2
        assert all(path.parent == tmp_path / "private-vault" for path in stored_files)
        public_directory = (PROJECT_ROOT / "app" / "static").resolve()
        assert all(public_directory not in path.resolve().parents for path in stored_files)
        with app.state.session_factory() as session:
            actions = session.scalars(
                select(AuditLog.action).where(AuditLog.resource_type == "evidence")
            ).all()
            assert actions.count("evidence_uploaded") == 2
            assert actions.count("evidence_downloaded") == 1
            event_types = session.scalars(
                select(IncidentEvent.event_type).where(
                    IncidentEvent.incident_id == incident_id
                )
            ).all()
            assert event_types.count("EVIDENCE_UPLOADED") == 2
            assert event_types.count("EVIDENCE_DOWNLOADED") == 1


def test_mp4_upload_and_unsupported_or_mismatched_signatures(tmp_path):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        headers = register_and_login(client, "owner@example.com")
        incident_id = create_incident(client, headers)
        video = upload(
            client, headers, incident_id, "clip.mp4", MP4_BYTES, "text/plain"
        )
        assert video.status_code == 201
        assert video.json()["file_type"] == "video/mp4"

        unsupported = upload(
            client,
            headers,
            incident_id,
            "program.exe",
            b"MZ\x00\x00not executable",
            "application/octet-stream",
        )
        invalid_signature = upload(
            client,
            headers,
            incident_id,
            "fake.jpg",
            b"not a jpeg",
            "image/jpeg",
        )
        mismatch = upload(
            client,
            headers,
            incident_id,
            "wrong.png",
            JPEG_BYTES,
            "image/png",
        )
        assert unsupported.status_code == 415
        assert invalid_signature.status_code == 415
        assert mismatch.status_code == 415
        assert len(
            client.get(
                f"/api/incidents/{incident_id}/evidence",
                headers=headers,
            ).json()
        ) == 1


def test_configured_maximum_upload_size_is_enforced(tmp_path):
    app = make_app(tmp_path, max_size=10)
    with TestClient(app) as client:
        headers = register_and_login(client, "owner@example.com")
        incident_id = create_incident(client, headers)
        response = upload(
            client,
            headers,
            incident_id,
            "large.png",
            b"\x89PNG\r\n\x1a\n" + b"x" * 20,
            "image/png",
        )
        assert response.status_code == 413
        assert list((tmp_path / "private-vault").glob("*")) == []


def test_interrupted_upload_removes_temporary_file(tmp_path):
    class InterruptedStream:
        def __init__(self):
            self.read_count = 0

        def read(self, _size):
            self.read_count += 1
            if self.read_count == 1:
                return JPEG_BYTES
            raise OSError("synthetic interrupted upload")

    storage_root = tmp_path / "private-vault"
    storage_root.mkdir()
    with pytest.raises(OSError, match="synthetic interrupted upload"):
        store_evidence_upload(
            InterruptedStream(),
            "interrupted.jpg",
            storage_root,
            max_size_bytes=1024,
        )
    assert list(storage_root.iterdir()) == []


def test_only_incident_owner_can_access_evidence_and_responder_admin_are_denied(
    tmp_path,
):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        owner_headers = register_and_login(client, "owner@example.com")
        other_headers = register_and_login(client, "other@example.com")
        incident_id = create_incident(client, owner_headers)
        evidence = upload(
            client,
            owner_headers,
            incident_id,
            "photo.jpg",
            JPEG_BYTES,
            "image/jpeg",
        ).json()
        evidence_id = evidence["id"]

        assert client.post(
            f"/api/incidents/{incident_id}/evidence",
            files={"file": ("anonymous.jpg", JPEG_BYTES, "image/jpeg")},
        ).status_code == 401
        assert client.post(
            f"/api/incidents/{incident_id}/evidence",
            headers=other_headers,
            files={"file": ("other.pdf", PDF_BYTES, "application/pdf")},
        ).status_code == 404
        assert client.get(
            f"/api/incidents/{incident_id}/evidence",
            headers=other_headers,
        ).status_code == 404
        for endpoint, method in (
            (f"/api/evidence/{evidence_id}", "get"),
            (f"/api/evidence/{evidence_id}/download", "get"),
            (f"/api/evidence/{evidence_id}/verify", "post"),
        ):
            assert getattr(client, method)(endpoint, headers=other_headers).status_code == 404
            assert getattr(client, method)(endpoint).status_code == 401

        with app.state.session_factory() as session:
            responder = User(
                full_name="Assigned Responder",
                email="responder@example.com",
                password_hash=hash_password(PASSWORD),
                role="authorized_responder",
                is_active=True,
                token_version=0,
            )
            administrator = User(
                full_name="Administrator",
                email="admin@example.com",
                password_hash=hash_password(PASSWORD),
                role="administrator",
                is_active=True,
                token_version=0,
            )
            session.add_all([responder, administrator])
            session.commit()
            responder_id = responder.id
            administrator_id = administrator.id
        responder_headers = {
            "Authorization": "Bearer "
            + client.post(
                "/api/auth/login",
                json={"email": "responder@example.com", "password": PASSWORD},
            ).json()["access_token"]
        }
        admin_headers = {
            "Authorization": "Bearer "
            + client.post(
                "/api/auth/login",
                json={"email": "admin@example.com", "password": PASSWORD},
            ).json()["access_token"]
        }
        assignment = client.post(
            f"/api/admin/incidents/{incident_id}/assign/{responder_id}",
            headers=admin_headers,
        )
        assert assignment.status_code == 200
        assert administrator_id
        assert client.get(
            f"/api/evidence/{evidence_id}",
            headers=responder_headers,
        ).status_code == 403
        assert client.post(
            f"/api/evidence/{evidence_id}/verify",
            headers=responder_headers,
        ).status_code == 403
        assert client.get(
            f"/api/evidence/{evidence_id}/download",
            headers=admin_headers,
        ).status_code == 403


def test_storage_directory_cannot_be_configured_inside_public_static(tmp_path):
    public_static = PROJECT_ROOT / "app" / "static"
    app = make_app(tmp_path, storage_dir=public_static)
    with TestClient(app) as client:
        headers = register_and_login(client, "owner@example.com")
        incident_id = create_incident(client, headers)
        response = upload(
            client,
            headers,
            incident_id,
            "photo.jpg",
            JPEG_BYTES,
            "image/jpeg",
        )
        assert response.status_code == 500
        assert client.get(
            f"/api/incidents/{incident_id}/evidence",
            headers=headers,
        ).json() == []


def test_integrity_verification_detects_intact_tampered_and_missing_files(tmp_path):
    app = make_app(tmp_path)
    storage_root = tmp_path / "private-vault"
    with TestClient(app) as client:
        headers = register_and_login(client, "owner@example.com")
        incident_id = create_incident(client, headers)
        uploaded = upload(
            client,
            headers,
            incident_id,
            "proof.pdf",
            PDF_BYTES,
            "application/pdf",
        ).json()
        evidence_id = uploaded["id"]
        with app.state.session_factory() as session:
            row = session.get(Evidence, evidence_id)
            storage_key = row.storage_key
            original_hash = row.sha256_hash
        stored_path = storage_root / storage_key

        intact = client.post(
            f"/api/evidence/{evidence_id}/verify",
            headers=headers,
        )
        assert intact.status_code == 200
        assert intact.json()["status"] == "INTACT"
        assert intact.json()["sha256_hash"] == original_hash
        assert intact.json()["verified_at"]

        stored_path.write_bytes(PDF_BYTES + b"modified")
        tampered = client.post(
            f"/api/evidence/{evidence_id}/verify",
            headers=headers,
        )
        assert tampered.status_code == 200
        assert tampered.json()["status"] == "TAMPERED"
        with app.state.session_factory() as session:
            assert session.get(Evidence, evidence_id).sha256_hash == original_hash
            assert session.get(Evidence, evidence_id).status == "TAMPERED"
        stored_path.unlink()
        missing = client.post(
            f"/api/evidence/{evidence_id}/verify",
            headers=headers,
        )
        assert missing.status_code == 200
        assert missing.json()["status"] == "MISSING"

        with app.state.session_factory() as session:
            audit_actions = session.scalars(
                select(AuditLog.action).where(AuditLog.resource_id == str(evidence_id))
            ).all()
            assert audit_actions.count("evidence_uploaded") == 1
            assert audit_actions.count("evidence_integrity_verification_requested") == 3
            assert audit_actions.count("evidence_integrity_intact") == 1
            assert audit_actions.count("evidence_integrity_tampered") == 1
            assert audit_actions.count("evidence_integrity_missing") == 1
            event_types = session.scalars(
                select(IncidentEvent.event_type).where(
                    IncidentEvent.incident_id == incident_id
                )
            ).all()
            assert "EVIDENCE_UPLOADED" in event_types
            assert "EVIDENCE_VERIFICATION_TAMPERED" in event_types
            assert "EVIDENCE_VERIFICATION_MISSING" in event_types
            assert session.get(Incident, incident_id) is not None
