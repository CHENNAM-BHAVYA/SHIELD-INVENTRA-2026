# SHIELD

**INVENTRA 2026 National Innovation Hackathon · PS-05**

**Smart Personal Safety & Digital Evidence Protection System** is a hackathon prototype for user-controlled safety workflows. It includes a rule-based, user-reported assessment, user-confirmed SOS incidents with a device-local offline queue, and an owner-only evidence vault with checksum verification; emergency notification activity is simulated only.

> **Important:** SHIELD does not contact emergency services, send real alerts, or notify real people. Location is only captured following an explicit user action and browser permission. Evidence is stored locally without antivirus scanning or encryption at rest. A matching SHA-256 checksum is not proof of authenticity or legal admissibility. Use synthetic data only; do not rely on this prototype for emergency response.

> **Assessment limitation:** Distress assessments are transparent rule-based advice, not a validated medical, security, or predictive AI system. They do not prove a threat, replace user judgment, or automatically activate SOS.

## Problem and objectives

People need privacy-conscious ways to organize safety information. SHIELD provides secure account authentication and role checks, user-confirmed incident activation/cancellation, consent-based one-time location capture, explicit responder assignments, an auditable incident timeline, and private incident evidence storage. Real-world notification is not implemented.

## Technology stack

- Python 3.11+
- FastAPI and Uvicorn
- SQLAlchemy 2 and SQLite
- Pydantic through FastAPI request handling
- Argon2 password hashing and signed access-token helpers
- HTML5, CSS3, and vanilla JavaScript
- Progressive Web App manifest and application-shell service worker
- IndexedDB queue for explicitly confirmed SOS requests, with authenticated idempotent foreground synchronization
- Pytest and FastAPI TestClient

## Project structure

```text
SHIELD/
├── app/
│   ├── config.py
│   ├── database.py
│   ├── main.py
│   ├── models.py
│   ├── security.py
│   ├── routers/
│   ├── services/
│   └── static/
├── data/evidence/
├── docs/
│   ├── architecture.md
│   ├── database.md
│   ├── security-validation.md
│   ├── SHIELD_Architecture.mmd
│   ├── SHIELD_Demo_Script.md
│   ├── SHIELD_Presentation.md
│   ├── SHIELD_SOS_Lifecycle.mmd
│   ├── SHIELD_Submission_Checklist.md
│   └── SHIELD_Technical_Report.md
├── submission/             # Document-only copies; no database or evidence
├── tests/
├── .env.example
├── .gitignore
└── requirements.txt
```

## Setup on Windows (PowerShell)

Run these commands in PowerShell:

```powershell
Set-Location "C:\Users\chbha\OneDrive\Desktop\MY PROJECTS\WOMEN"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Use Python 3.11 or newer. The activation path above is the PowerShell path for a `.venv` created in the project root. If script execution is blocked, follow your organization's PowerShell policy rather than changing the script.

The copied `.env.example` leaves `SHIELD_SECRET_KEY` blank. Local development generates a per-process random key; existing sessions are invalidated when the app restarts unless you configure a local key. Before deployment, set `SHIELD_ENV=production` and configure a unique secret of at least 32 characters (for example, generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`). Production startup rejects a missing, short, or obvious placeholder key. Never commit `.env`. Configure `SHIELD_DATABASE_URL`, `SHIELD_ALLOWED_ORIGINS`, `SHIELD_EVIDENCE_STORAGE_DIR`, and `SHIELD_MAX_EVIDENCE_SIZE_BYTES` for the environment. The default evidence limit is 20 MiB and the default directory is `data/evidence`, outside the public static mount.

Database tables and additive SQLite compatibility migrations run when the application starts; there is no separate database-initialization command. The default database path is `data/shield.db`. Local database files and evidence are excluded by `.gitignore` and must not be copied into a submission.

## Run the application

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload --reload-dir app --port 8000
```

Open the dashboard at <http://127.0.0.1:8000>. The health check is at <http://127.0.0.1:8000/health>; interactive API documentation is at <http://127.0.0.1:8000/docs>.
If port 8000 is occupied, use `--port 8001` and open <http://127.0.0.1:8001>.

## Run tests

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -q
python -m compileall -q app tests
node --check app\static\app.js
node --check app\static\offline-queue.js
node --check app\static\sw.js
```

Last verification (23 December 2026): **44 passed**, with one upstream Starlette/httpx deprecation warning. Python compilation and all three JavaScript syntax checks passed. Live checks returned HTTP 200 for `/health`, `/`, and `/docs`; `/health` reported a connected database. Browser checks from Step 9 covered dashboard activity, timeline and evidence, offline synchronization, storage-failure handling, logout, and desktop/tablet/mobile layouts. See [docs/security-validation.md](docs/security-validation.md) for the Step 9 validation record and limitations. Step 10 submission materials are linked below.

## Current implementation status

- FastAPI app factory, lifecycle, JSON-formatted logging, configured CORS, sanitized validation and internal error responses.
- SQLite/SQLAlchemy setup, request-scoped sessions, startup table initialization, and `/health` readiness endpoint.
- User, incident, evidence metadata, authorized contact, assignment, incident event, notification-simulation, login-throttling, and audit log models.
- Argon2 password hashing, signed expiring JWT bearer authentication, persistent login throttling, token-version revocation, profile/password APIs, responder administration, and server-side role dependencies.
- Same-origin Content Security Policy, frame/content-type/referrer protections, and `Cache-Control: no-store` for API responses.
- Responsive dashboard with login/registration, deliberately confirmed SOS, optional one-shot location sharing, active-incident cancellation/resolution, history, and timeline.
- SQLite migration preserves existing incident and evidence records while extending the incident lifecycle.
- Rule-based assessment evaluates user-reported concerns, provides explanations and suggested user-controlled next steps, and stores private per-user history.
- User-owned emergency contact management with validated email/international phone destinations and audit events.
- SOS notification simulation per saved contact, optional separately consented location inclusion, owner-only communication history, and duplicate-safe retry records. No outbound communication integration exists.
- Owner-only JPEG, PNG, MP4, and PDF uploads to a configurable private directory; metadata-preserving SQLite migration, signature/extension checks, configured size limit, SHA-256 verification, secure download, and audit/timeline events.
- IndexedDB queue for explicitly confirmed SOS requests, stable opaque account scoping, authenticated foreground synchronization, bounded retries, same-key idempotency, and device-local cancellation. The service worker caches only the static shell and bypasses private APIs.
- Step 2 authentication, Argon2 password verification, signed JWT bearer sessions, profile management, password change invalidation, role enforcement, responder administration, and security audit logging.
- Login and registration forms integrated into the existing responsive dashboard; tokens are held in `sessionStorage`, never `localStorage`.
- Incident dashboard overview derives counts and latest activity from authenticated incident and assessment records; history supports reference search, status filtering, sorting, and refresh.
- Incident details combine persisted incident events with owner-only simulated communication attempts, evidence metadata, and linked assessment records. Timestamps are displayed in the browser's local timezone.
- The dashboard reuses existing incident, communication, evidence, assessment, and IndexedDB queue APIs. It adds no incident database table or alternate synchronization flow.

## Authentication API

| Method | Endpoint | Permission |
| --- | --- | --- |
| `POST` | `/api/auth/register` | Public; creates a `user` account |
| `POST` | `/api/auth/login` | Public active accounts; throttled with `429` and `Retry-After` after repeated failures |
| `POST` | `/api/auth/logout` | Authenticated user; increments token version to invalidate existing access tokens |
| `GET` | `/api/users/me` | Authenticated active account |
| `PATCH` | `/api/users/me` | Authenticated active account |
| `POST` | `/api/users/change-password` | Authenticated active account |
| `POST` | `/api/admin/responders` | Administrator |
| `GET` | `/api/admin/responders` | Administrator |
| `PATCH` | `/api/admin/responders/{responder_id}/status` | Administrator |
| `PATCH` | `/api/admin/users/{user_id}/role` | Administrator |
| `GET` | `/api/admin/audit` | Administrator |
| `POST` | `/api/incidents/sos` | Authenticated user; optional `Idempotency-Key: <UUID>` for safe request replay |
| `GET` | `/api/incidents` | Owner or explicitly assigned responder |
| `GET` | `/api/incidents/{incident_id}` | Owner or explicitly assigned responder |
| `POST` | `/api/incidents/{incident_id}/cancel` | Incident owner; active incidents only |
| `POST` | `/api/incidents/{incident_id}/resolve` | Owner or explicitly assigned responder; active incidents only |
| `POST` | `/api/admin/incidents/{incident_id}/assign/{responder_id}` | Administrator; grants explicit responder access |
| `POST` | `/api/assessment/evaluate` | Authenticated user; stores a private assessment |
| `GET` | `/api/assessment/current` | Authenticated user; latest private assessment or `null` |
| `GET` | `/api/assessment/history?limit=50` | Authenticated user; private history (limit 1–100) |
| `POST` | `/api/contacts` | Authenticated user; create a private authorized contact |
| `GET` | `/api/contacts` | Authenticated user; list only their own contacts |
| `PATCH` | `/api/contacts/{contact_id}` | Authenticated contact owner |
| `DELETE` | `/api/contacts/{contact_id}` | Authenticated contact owner |
| `GET` | `/api/incidents/{incident_id}/communications` | Incident owner; notification simulation history |
| `POST` | `/api/incidents/{incident_id}/notifications/{notification_id}/retry` | Incident owner; retry eligible PENDING/FAILED records while incident is active |
| `POST` | `/api/incidents/{incident_id}/evidence` | Incident owner; upload supported evidence |
| `GET` | `/api/incidents/{incident_id}/evidence` | Incident owner; list evidence metadata |
| `GET` | `/api/evidence/{evidence_id}` | Evidence owner; get metadata |
| `GET` | `/api/evidence/{evidence_id}/download` | Evidence owner; download as an attachment |
| `POST` | `/api/evidence/{evidence_id}/verify` | Evidence owner; recalculate and compare SHA-256 |

Roles are exactly `user`, `authorized_responder`, and `administrator`. Public registration cannot assign elevated roles. Users see only their own incidents; responders see only incidents explicitly assigned by an administrator. Administrators do not receive incident or evidence access merely by role. Incident list responses omit coordinates; incident details expose coordinates only to the incident owner. Responder responses omit location metadata, notification attempts, and owner-only assessment/evidence/communication timeline events.

### Step 8 incident dashboard

The overview counts are derived from the authenticated `GET /api/incidents` response: users see their own records and responders see only explicitly assigned incidents. Administrator accounts do not receive incident totals or private incident details by default. Reference search, status filters, and newest/oldest sorting operate on the authorized records already loaded by the dashboard; Refresh requests the current server state. Latest activity is calculated from persisted incident events, notification attempt timestamps, incident timestamps, and (for owners only) linked assessment records.

No new dashboard endpoint or database table was added. The dashboard reuses `GET /api/incidents` and `GET /api/incidents/{incident_id}`; owner-only detail panels reuse `/api/incidents/{incident_id}/communications`, `/api/incidents/{incident_id}/evidence`, `/api/evidence/{evidence_id}/verify`, `/api/evidence/{evidence_id}/download`, and `/api/assessment/history`. The incident response adds the boolean `location_included_in_simulated_notifications`; it reveals no coordinates or contact destinations and is false for responder views.

Incident timelines display persisted `IncidentEvent` records, owner-visible simulated notification attempts, and assessment records associated with that incident. Evidence uploads and integrity checks appear through their existing timeline events and owner-only evidence metadata. Offline queue confirmations remain device-local; no server timeline event is fabricated when a queue item syncs. All timestamps are rendered with the browser's local timezone; the backend continues to store and return UTC timestamps.

The dashboard is advisory and informational. Responder access is assignment-scoped and excludes coordinates, assessment history, evidence metadata/files, and owner-only evidence/assessment timeline events. Contact destinations and full communication records remain owner-only. Administrators keep their existing administration APIs but do not gain access to private incident information through the dashboard.

SOS requires a deliberate UI confirmation. A user can request one-time browser geolocation separately and proceed without it. A second, separate opt-in is required before the one-time location can be marked as included in per-contact simulated alerts. Contacts and communication history are owner-only; destinations are never included in incident or communication history responses to responders or administrators. Notifications are persisted as `SIMULATED`; no SMS, email, WhatsApp, phone-call, or emergency-service integration is configured. A retry creates a new simulated record, never a delivery attempt. `PENDING` and `FAILED` may be retried once; `DELIVERED` is not a supported status.

### Emergency contacts and simulated communications

Users may save contacts with a name, optional relationship, channel (`EMAIL`, `SMS`, or `WHATSAPP`), and a validated destination. Phone channels require international `+` format; email channels are validated as email addresses. The values are available only to their owner and are never passed to an external service. Adding, editing, removing, simulating, and retrying writes audit records without copying contact destinations into the audit log.

Each user-confirmed SOS creates a `SIMULATED` attempt for every saved authorized contact. With no saved contacts, SHIELD preserves a single generic DEMO simulation record. Attempts include a timestamp, channel, safe diagnostic, contact-name snapshot, and a boolean indicating whether the owner explicitly allowed the stored one-time location to be included in that simulation. Neither coordinates nor contact destinations are copied into notification rows. The communication history is restricted to the incident owner and does not provide a delivery receipt. Retrying a `PENDING` or `FAILED` record while its incident remains active creates at most one child `SIMULATED` record and an audit/timeline entry. The current simulator itself generates only `SIMULATED` outcomes.

The browser requests geolocation only after the user activates the one-time location button. Permission denial, unavailable coordinates, timeout, or invalid coordinates leave the user able to activate SOS without location. A separate checkbox is required to include the incident's location in simulated notifications. There is no background location collection.

### Offline queue and synchronization

After the user confirms SOS, the browser first stores one minimal action in IndexedDB (`shield-offline-actions`, `actions` store). Each record contains a random UUID idempotency key, a stable opaque queue-owner UUID assigned to that account, action type, creation time, explicit consent flags and optional consented coordinates, request status, bounded retry metadata, and a minimal result/error summary. It never contains an authentication token, password, evidence file/content, or general incident/API response. The queue-owner UUID partitions local records only; it is not sent as an authorization claim, and the API derives ownership from the bearer token. A queued location is retained only when the user explicitly requested and consented to share it, and is cleared after server confirmation or local cancellation.

The states are `PENDING`, `SYNCING`, `SYNCED`, `FAILED`, and `CANCELLED`. Pending actions synchronize only from the open dashboard when online and authenticated, including after the browser reports a reconnect. The browser online indicator is advisory; the actual request result determines synchronization. A successful response is labelled server-confirmed, never delivered. HTTP 401 preserves the pending action, removes the unusable token, and prompts the user to sign in again. Temporary network/time-out and 408/425/429/5xx failures retry with the same idempotency key using bounded exponential delays (1, 2, 4, then 8 seconds; maximum delay 30 seconds; at most five automatic attempts per cycle). Further retries require an explicit user action. Validation/authorization and other permanent 4xx failures are not retried automatically.

`POST /api/incidents/sos` accepts an optional UUID `Idempotency-Key`, preserving compatibility with existing callers. The additive `sos_idempotency` table uniquely scopes each key to authenticated user and action, stores a SHA-256 digest of the normalized request payload, and refers to the resulting incident. A matching retry returns the original incident with `Idempotency-Replayed: true`; a changed payload with the same key returns `409`. A SQLite unique constraint prevents concurrent replays from creating duplicate incident, notification, or assessment records.

Users may cancel or remove an eligible pending/failed action on this device. That stops future local retries and clears its queued payload; it does not cancel a server incident that may already have been created after an uncertain timeout. Such an incident must be checked in incident history and cancelled using the existing server-side incident cancellation workflow. A `SYNCING` or `SYNCED` action cannot be cancelled locally.

The service worker caches only the static application shell and never intercepts `/api/` requests. It does not run background sync or create SOS requests. If IndexedDB is unavailable or rejects a confirmed action, SHIELD does not send an untracked fallback request; the dashboard reports that nothing was sent or queued. IndexedDB can also be cleared or exhausted; queued requests require the dashboard to run again, an online connection, and valid authentication. Legacy queue records created before stable account scoping cannot be safely associated after database IDs are reused, so updated clients leave them untouched but do not display or synchronize them. This feature does not guarantee delivery or replace emergency services.

### Evidence vault and integrity verification

The evidence vault accepts JPEG, PNG, MP4, and PDF files up to `SHIELD_MAX_EVIDENCE_SIZE_BYTES` (default 20 MiB). The service streams each upload to temporary storage while calculating SHA-256, checks the filename extension against the file signature, then stores it under an exclusive random server-generated filename in `SHIELD_EVIDENCE_STORAGE_DIR`. The original display name is reduced to a normalized basename. Browser MIME types are ignored. The default `data/evidence` directory is not mounted by FastAPI; downloads require owner authentication and are returned as attachments with `nosniff` and `no-store` headers.

Evidence metadata records its incident and owner, safe display filename, detected media type, byte size, original SHA-256, upload timestamp, verification status, and last verification timestamp. `POST /api/evidence/{evidence_id}/verify` re-hashes the stored bytes without changing the original hash and returns `INTACT`, `TAMPERED`, or `MISSING`. Upload, download, verification requests, and outcomes create audit and incident timeline records without file contents or internal paths. Legacy evidence rows are preserved and assigned their incident owner during migration.

A matching SHA-256 only indicates that the currently stored bytes match the checksum recorded at upload. It does not establish who created the file, when the original was created, authenticity, chain of custody, or legal admissibility. The prototype does not scan for malware, encrypt evidence at rest, implement retention/deletion policy, or support remote/object storage.

### Assessment rules

The assessment uses method version `rule-based-v1`. A confirmed active SOS incident sets `USER_DECLARED_EMERGENCY`; that classification is derived from the server-side incident, not a client-supplied flag. No reported concern yields `NORMAL`, one distinct user-reported concern yields `CAUTION`, and two or more yield `ELEVATED`. All five concerns have equal weight. A user-reported GPS-movement flag is displayed but ignored for classification; no coordinates, continuous movement, proximity, audio, video, contacts, or other people’s identities are used. Each result includes all considered signals, the rationale, a suggested user-controlled action, UTC time, and method version.

Assessment history is available only to the authenticated user who submitted it; responders and administrators do not receive access. Assessment never blocks the separate manual SOS control.

Database tables are initialized with SQLAlchemy metadata, with a transactional SQLite migration for legacy incident records. Use reviewed, versioned migrations before deploying or evolving a persistent database.

## Security limitations

This is a hackathon prototype, not a production-ready safety or security system. Login throttling uses five failures per account or 30 per direct source address in a 15-minute window, then a 15-minute block; it is not a substitute for edge protection against distributed attacks. Behind a reverse proxy, trusted client-IP handling must be configured outside this application; forwarded headers are not trusted by default. The assessment rules are unvalidated and do not measure actual threat probability; user reports may be incomplete or mistaken. Notifications are simulated only and do not reach any person or emergency service. Evidence is not antivirus-scanned or encrypted at rest; there is no retention/deletion policy, external security review, or deployment hardening. Browser geolocation consent is a client-side prompt and should not be treated as proof of real-world consent. Authentication tokens are held in `sessionStorage` for this prototype. Offline actions and any explicitly consented coordinates are stored locally in browser IndexedDB, which is not encrypted by this prototype and may be cleared by the user or browser. Do not use real personal information or rely on SHIELD during an emergency.

## Roadmap

1. Add evidence malware scanning, encryption at rest, and retention/deletion controls.
2. Connect notification delivery only after consent, threat modeling, and security review.
3. Evaluate deployment, accessibility, offline data retention, and external review before real-world use.

See [docs/architecture.md](docs/architecture.md) and [docs/database.md](docs/database.md) for design details.

## Hackathon submission materials

- [Technical report](docs/SHIELD_Technical_Report.md)
- [System architecture diagram](docs/SHIELD_Architecture.mmd)
- [SOS lifecycle diagram](docs/SHIELD_SOS_Lifecycle.mmd)
- [12-slide presentation content](docs/SHIELD_Presentation.md)
- [5–7 minute demo script](docs/SHIELD_Demo_Script.md)
- [Screenshot and evidence checklist](docs/SHIELD_Submission_Checklist.md)
- [Submission directory](submission/)
