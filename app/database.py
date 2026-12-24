"""SQLAlchemy engine, session dependency, and schema initialization."""

from collections.abc import Generator
from pathlib import Path
import uuid

from fastapi import Request
from sqlalchemy import MetaData, create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def create_database_engine(database_url: str) -> Engine:
    url = make_url(database_url)
    connect_args = {}
    if url.get_backend_name() == "sqlite":
        connect_args["check_same_thread"] = False
        if url.database and url.database not in (":memory:",):
            Path(url.database).expanduser().resolve().parent.mkdir(
                parents=True, exist_ok=True
            )
    engine = create_engine(
        database_url,
        connect_args=connect_args,
        pool_pre_ping=True,
    )
    if url.get_backend_name() == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_sqlite_foreign_keys(connection, _record) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def initialize_database(engine: Engine) -> None:
    # Importing models registers their tables on Base.metadata.
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)

    # Preserve existing SQLite records while adding Step 2 account fields.
    if engine.dialect.name == "sqlite":
        with engine.begin() as connection:
            existing = {
                row[1] for row in connection.exec_driver_sql("PRAGMA table_info(users)")
            }
            migrations = {
                "full_name": "ALTER TABLE users ADD COLUMN full_name VARCHAR(120)",
                "last_login_at": "ALTER TABLE users ADD COLUMN last_login_at DATETIME",
                "token_version": "ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0",
                "queue_owner_key": "ALTER TABLE users ADD COLUMN queue_owner_key VARCHAR(36)",
            }
            for column, statement in migrations.items():
                if column not in existing:
                    connection.exec_driver_sql(statement)
            queue_owner_rows = connection.exec_driver_sql(
                "SELECT id FROM users WHERE queue_owner_key IS NULL OR queue_owner_key = ''"
            ).all()
            for row in queue_owner_rows:
                connection.exec_driver_sql(
                    "UPDATE users SET queue_owner_key = ? WHERE id = ?",
                    (str(uuid.uuid4()), row[0]),
                )
            connection.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_queue_owner_key "
                "ON users (queue_owner_key)"
            )
        _migrate_sqlite_incidents(engine)
        _migrate_sqlite_contacts(engine)
        _migrate_sqlite_notifications(engine)
        _migrate_sqlite_evidence(engine)


def _migrate_sqlite_incidents(engine: Engine) -> None:
    required = {
        "reference", "activation_source", "activated_at", "cancelled_at",
        "resolved_at", "cancellation_reason", "latitude", "longitude",
    }
    with engine.connect() as connection:
        columns = {
            row[1] for row in connection.exec_driver_sql("PRAGMA table_info(incidents)")
        }
    if not required.issubset(columns):
        raw_connection = engine.raw_connection()
        cursor = raw_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=OFF")
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute(
                "CREATE TABLE incidents_step3 ("
                "id INTEGER NOT NULL PRIMARY KEY, "
                "reference VARCHAR(36) NOT NULL UNIQUE, "
                "user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, "
                "title VARCHAR(160) NOT NULL, summary TEXT, "
                "status VARCHAR(16) NOT NULL CHECK "
                "(status IN ('DRAFT','ACTIVE','CANCELLED','RESOLVED')), "
                "activation_source VARCHAR(32) NOT NULL, activated_at DATETIME, "
                "cancelled_at DATETIME, resolved_at DATETIME, "
                "cancellation_reason VARCHAR(500), latitude FLOAT, longitude FLOAT, "
                "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
                "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
                "CHECK ((latitude IS NULL AND longitude IS NULL) OR "
                "(latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)))"
            )
            cursor.execute(
                "SELECT id, user_id, title, summary, status, created_at, updated_at "
                "FROM incidents"
            )
            rows = cursor.fetchall()
            cursor.executemany(
                "INSERT INTO incidents_step3 "
                "(id, reference, user_id, title, summary, status, activation_source, "
                "activated_at, cancelled_at, resolved_at, cancellation_reason, latitude, "
                "longitude, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'legacy', ?, NULL, ?, NULL, NULL, NULL, ?, ?)",
                [
                    (
                        row[0],
                        str(uuid.uuid4()),
                        row[1],
                        row[2],
                        row[3],
                        {"draft": "DRAFT", "open": "ACTIVE", "closed": "RESOLVED"}.get(
                            row[4], row[4]
                        ),
                        row[5] if row[4] == "open" else None,
                        row[6] if row[4] == "closed" else None,
                        row[5],
                        row[6],
                    )
                    for row in rows
                ],
            )
            cursor.execute("DROP TABLE incidents")
            cursor.execute("ALTER TABLE incidents_step3 RENAME TO incidents")
            cursor.execute("CREATE INDEX ix_incidents_user_id ON incidents (user_id)")
            cursor.execute(
                "CREATE UNIQUE INDEX ix_incidents_reference ON incidents (reference)"
            )
            cursor.execute("PRAGMA foreign_key_check")
            if cursor.fetchall():
                raise RuntimeError("SQLite incident migration left invalid foreign keys.")
            cursor.execute("COMMIT")
            cursor.execute("PRAGMA foreign_keys=ON")
        except Exception:
            raw_connection.rollback()
            cursor.execute("PRAGMA foreign_keys=ON")
            raise
        finally:
            cursor.close()
            raw_connection.close()

    with engine.connect() as connection:
        columns = {
            row[1] for row in connection.exec_driver_sql("PRAGMA table_info(incidents)")
        }
    if "include_location_in_notifications" not in columns:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE incidents ADD COLUMN include_location_in_notifications "
                "BOOLEAN NOT NULL DEFAULT 0"
            )


def _migrate_sqlite_contacts(engine: Engine) -> None:
    with engine.connect() as connection:
        columns = {
            row[1]
            for row in connection.exec_driver_sql(
                "PRAGMA table_info(authorized_contacts)"
            )
        }
    migrations = {
        "channel": (
            "ALTER TABLE authorized_contacts ADD COLUMN channel VARCHAR(16) "
            "NOT NULL DEFAULT 'EMAIL' CHECK "
            "(channel IN ('EMAIL', 'SMS', 'WHATSAPP'))"
        ),
        "is_verified": (
            "ALTER TABLE authorized_contacts ADD COLUMN is_verified "
            "BOOLEAN NOT NULL DEFAULT 0"
        ),
        "verified_at": (
            "ALTER TABLE authorized_contacts ADD COLUMN verified_at DATETIME"
        ),
        "verification_code_digest": (
            "ALTER TABLE authorized_contacts ADD COLUMN "
            "verification_code_digest VARCHAR(64)"
        ),
        "verification_expires_at": (
            "ALTER TABLE authorized_contacts ADD COLUMN "
            "verification_expires_at DATETIME"
        ),
        "verification_attempts": (
            "ALTER TABLE authorized_contacts ADD COLUMN "
            "verification_attempts INTEGER NOT NULL DEFAULT 0"
        ),
    }
    with engine.begin() as connection:
        for column, statement in migrations.items():
            if column not in columns:
                connection.exec_driver_sql(statement)


def _migrate_sqlite_notifications(engine: Engine) -> None:
    required = {
        "contact_id",
        "contact_name",
        "diagnostic_message",
        "location_included",
        "retry_of_id",
    }
    with engine.connect() as connection:
        columns = {
            row[1]
            for row in connection.exec_driver_sql(
                "PRAGMA table_info(notification_attempts)"
            )
        }
    if required.issubset(columns):
        return

    raw_connection = engine.raw_connection()
    cursor = raw_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=OFF")
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            "CREATE TABLE notification_attempts_step5 ("
            "id INTEGER NOT NULL PRIMARY KEY, "
            "incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE, "
            "contact_id INTEGER REFERENCES authorized_contacts(id) ON DELETE SET NULL, "
            "contact_name VARCHAR(120), channel VARCHAR(24) NOT NULL "
            "CHECK (channel IN ('DEMO','EMAIL','SMS','WHATSAPP')), "
            "status VARCHAR(16) NOT NULL "
            "CHECK (status IN ('SIMULATED','PENDING','FAILED')), "
            "diagnostic_message TEXT, location_included BOOLEAN NOT NULL DEFAULT 0, "
            "retry_of_id INTEGER UNIQUE REFERENCES notification_attempts_step5(id) "
            "ON DELETE SET NULL, created_at DATETIME NOT NULL)"
        )
        cursor.execute(
            "SELECT id, incident_id, channel, status, created_at "
            "FROM notification_attempts"
        )
        rows = cursor.fetchall()
        cursor.executemany(
            "INSERT INTO notification_attempts_step5 "
            "(id, incident_id, contact_id, contact_name, channel, status, "
            "diagnostic_message, location_included, retry_of_id, created_at) "
            "VALUES (?, ?, NULL, NULL, ?, ?, ?, 0, NULL, ?)",
            [
                (
                    row[0],
                    row[1],
                    row[2] if row[2] in {"DEMO", "EMAIL", "SMS", "WHATSAPP"} else "DEMO",
                    row[3] if row[3] in {"SIMULATED", "PENDING", "FAILED"} else "SIMULATED",
                    "Legacy simulated attempt; no communication was sent.",
                    row[4],
                )
                for row in rows
            ],
        )
        cursor.execute("DROP TABLE notification_attempts")
        cursor.execute(
            "ALTER TABLE notification_attempts_step5 RENAME TO notification_attempts"
        )
        cursor.execute(
            "CREATE INDEX ix_notification_attempts_incident_id "
            "ON notification_attempts (incident_id)"
        )
        cursor.execute(
            "CREATE INDEX ix_notification_attempts_contact_id "
            "ON notification_attempts (contact_id)"
        )
        cursor.execute("PRAGMA foreign_key_check")
        if cursor.fetchall():
            raise RuntimeError("SQLite notification migration left invalid foreign keys.")
        cursor.execute("COMMIT")
        cursor.execute("PRAGMA foreign_keys=ON")
    except Exception:
        raw_connection.rollback()
        cursor.execute("PRAGMA foreign_keys=ON")
        raise
    finally:
        cursor.close()
        raw_connection.close()


def _migrate_sqlite_evidence(engine: Engine) -> None:
    required = {
        "owner_user_id",
        "file_type",
        "file_size",
        "status",
        "integrity_verified_at",
    }
    with engine.connect() as connection:
        columns = {
            row[1] for row in connection.exec_driver_sql("PRAGMA table_info(evidence)")
        }
    if required.issubset(columns):
        return

    raw_connection = engine.raw_connection()
    cursor = raw_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=OFF")
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            "CREATE TABLE evidence_step6 ("
            "id INTEGER NOT NULL PRIMARY KEY, "
            "incident_id INTEGER NOT NULL REFERENCES incidents(id) ON DELETE CASCADE, "
            "owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, "
            "filename VARCHAR(255) NOT NULL, storage_key VARCHAR(512) NOT NULL UNIQUE, "
            "file_type VARCHAR(100) NOT NULL, file_size INTEGER NOT NULL "
            "CHECK (file_size >= 0), sha256_hash VARCHAR(64) NOT NULL "
            "CHECK (length(sha256_hash) = 64), status VARCHAR(16) NOT NULL "
            "DEFAULT 'UNVERIFIED' CHECK "
            "(status IN ('UNVERIFIED','INTACT','TAMPERED','MISSING')), "
            "integrity_verified_at DATETIME, created_at DATETIME NOT NULL, "
            "updated_at DATETIME NOT NULL)"
        )

        owner_expr = (
            "COALESCE(e.owner_user_id, i.user_id)"
            if "owner_user_id" in columns
            else "i.user_id"
        )
        file_type_expr = (
            "e.file_type"
            if "file_type" in columns
            else "'application/octet-stream'"
        )
        file_size_expr = "e.file_size" if "file_size" in columns else "0"
        status_expr = "e.status" if "status" in columns else "'UNVERIFIED'"
        verified_expr = (
            "e.integrity_verified_at"
            if "integrity_verified_at" in columns
            else "NULL"
        )
        cursor.execute(
            "SELECT e.id, e.incident_id, "
            + owner_expr
            + ", e.filename, e.storage_key, "
            + file_type_expr
            + ", "
            + file_size_expr
            + ", e.sha256_hash, "
            + status_expr
            + ", "
            + verified_expr
            + ", e.created_at, e.updated_at "
            "FROM evidence e JOIN incidents i ON i.id = e.incident_id"
        )
        rows = cursor.fetchall()
        cursor.executemany(
            "INSERT INTO evidence_step6 "
            "(id, incident_id, owner_user_id, filename, storage_key, file_type, "
            "file_size, sha256_hash, status, integrity_verified_at, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        cursor.execute("DROP TABLE evidence")
        cursor.execute("ALTER TABLE evidence_step6 RENAME TO evidence")
        cursor.execute(
            "CREATE INDEX ix_evidence_incident_id ON evidence (incident_id)"
        )
        cursor.execute(
            "CREATE INDEX ix_evidence_owner_user_id ON evidence (owner_user_id)"
        )
        cursor.execute("PRAGMA foreign_key_check('evidence')")
        if cursor.fetchall():
            raise RuntimeError("SQLite evidence migration left invalid foreign keys.")
        cursor.execute("COMMIT")
        cursor.execute("PRAGMA foreign_keys=ON")
    except Exception:
        raw_connection.rollback()
        cursor.execute("PRAGMA foreign_keys=ON")
        raise
    finally:
        cursor.close()
        raw_connection.close()


def get_db(request: Request) -> Generator[Session, None, None]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()
