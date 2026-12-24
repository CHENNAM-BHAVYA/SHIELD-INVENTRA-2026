# SHIELD
## Smart Personal Safety & Digital Evidence Protection System

**INVENTRA 2026 National Innovation Hackathon**  
**Problem statement:** PS-05 – Intelligent Women Safety, Threat Detection and Emergency Evidence Preservation System  
**Document:** Final technical report, Step 10  
**Date:** 23 December 2026

**Submitting team / institution:** To be supplied by the submitting team

> SHIELD is a hackathon prototype. It does not send real alerts or contact emergency services. Its assessment is advisory, and SHA-256 verification does not establish evidence authenticity or legal admissibility.

---

## 1. Abstract

SHIELD is a user-controlled personal-safety prototype for recording incidents, reviewing safety information, and preserving digital files. It provides authenticated accounts, role-based access, deliberate SOS activation, an explainable rule-based check-in, simulated contact-notification records, a private evidence vault, and an incident dashboard with a persisted event timeline. A browser-side IndexedDB queue can hold an explicitly confirmed SOS request while offline and submit it after reconnection and authentication.

The backend is built with FastAPI, SQLAlchemy, and SQLite. A same-origin HTML/CSS/JavaScript client is served as a small progressive web application. The system emphasizes owner privacy and clear limitations: notifications are simulation records only; assessments do not predict danger; local browser storage is not encrypted by the prototype; and a matching checksum is not proof of authenticity.

## 2. Problem statement

**PS-05 – Intelligent Women Safety, Threat Detection and Emergency Evidence Preservation System.**

Personal safety workflows can involve several separate tasks: deciding whether to request help, recording an incident, sharing information with chosen contacts, and retaining related files. Connectivity may also be unreliable. SHIELD explores how a single privacy-conscious prototype can organize these tasks while keeping activation under the user's control.

This report does not claim that all existing safety products have the same shortcomings or that SHIELD provides real emergency response.

## 3. Existing system limitations

In fragmented or manual workflows, a person may need to switch between applications to record an event, manage contacts, and preserve a file. An online-only interface may also be unavailable during a connection interruption. Safety scoring can be misleading if it is presented as proof of danger, and notification interfaces can create false confidence if they do not distinguish an attempt from confirmed delivery.

These are design considerations, not measured findings about every existing system. SHIELD addresses them only within a local hackathon prototype and does not replace emergency services or established support.

## 4. Proposed SHIELD solution

SHIELD brings user-confirmed incident records, transparent self-reported assessments, private contact management, simulated communication history, evidence metadata and verification, and offline request synchronization into one web application. Server endpoints derive identity from the authenticated account and apply owner, role, or assignment checks.

### Objectives

- Keep SOS activation deliberate and user-controlled.
- Record incident status changes and available timeline events.
- Make assessment rules and their limits visible.
- Keep contact destinations, private assessments, and evidence owner-scoped.
- Let a user retain a confirmed request locally while offline and synchronize it later with the same idempotency key.
- Label simulated actions and prototype limitations clearly.

## 5. Requirements

### Functional requirements

1. Register and authenticate user accounts; allow profile and password updates.
2. Provide administrator-managed responder accounts, role management, audit access, and explicit incident assignment.
3. Allow a normal user to create one active SOS incident, optionally share a one-time location, and cancel it; allow an owner or assigned responder to resolve an active incident.
4. Evaluate and store user-reported contextual concerns using a documented deterministic rule set.
5. Let a user manage their own authorized contacts and view simulated notification attempts.
6. Store evidence files privately, expose safe metadata, and offer owner-authorized download and integrity verification.
7. Show authorized incident counts, history, latest activity, details, and persisted timeline events.
8. Queue only explicitly confirmed SOS actions in the browser and synchronize them when online and authenticated.
9. Expose a health endpoint and generated OpenAPI documentation.

### Non-functional requirements

- Enforce authentication and authorization on the backend, not only in the UI.
- Avoid exposing contact destinations, internal evidence paths, or coordinates unnecessarily.
- Validate request fields, file extensions/signatures, and upload size limits.
- Use explicit, accessible controls and responsive layouts.
- Avoid caching private API responses in the service worker.
- Preserve existing SQLite records through additive startup migrations.
- Describe the prototype's limitations honestly; no availability, threat-detection, delivery, or legal-evidence guarantees are made.

## 6. System architecture

The application is a same-origin FastAPI service that serves the frontend and JSON endpoints. The service worker caches a static application shell only. Private API requests bypass its cache. The IndexedDB queue is browser-local and separate from server persistence.

See [SHIELD_Architecture.mmd](SHIELD_Architecture.mmd) for the system boundary diagram and [SHIELD_SOS_Lifecycle.mmd](SHIELD_SOS_Lifecycle.mmd) for the online/offline workflow.

### Technology stack

| Area | Implemented technology |
| --- | --- |
| Backend/API | Python 3.11+, FastAPI, Uvicorn |
| Persistence/ORM | SQLite, SQLAlchemy 2 |
| Validation | Pydantic |
| Passwords and tokens | Argon2 via `pwdlib`; signed JWT via `python-jose` |
| Frontend | HTML, CSS, vanilla JavaScript |
| Offline/PWA | IndexedDB, service worker, web app manifest |
| Tests | Pytest and FastAPI TestClient |

## 7. Backend architecture

`app/main.py` creates the FastAPI application, initializes the SQLAlchemy engine and schema at startup, serves static files, configures CORS and security headers, and sanitizes validation and unexpected error responses. Routers separate authentication, administration, incidents, assessment, contacts, communications, evidence, and health. Assessment and evidence operations are implemented in service modules.

The application exposes generated API documentation at `/docs` while running. The `/health` endpoint checks database connectivity. SQLite is the development default; database configuration is supplied through environment-backed settings.

## 8. Database design

The SQLAlchemy models cover:

- `users`: account identity, role, active state, token version, and a stable opaque queue-owner UUID.
- `incidents`: owner, public reference, status, timestamps, optional description, and optional consented coordinates.
- `incident_assignments`: explicit administrator-approved responder assignment.
- `incident_events`: persisted incident, assignment, notification, and evidence activity.
- `sos_idempotency`: authenticated owner/action/key uniqueness, normalized payload digest, and resulting incident.
- `assessment_records`: user-reported signals, rule-set version, explanation, recommendation, and timestamp.
- `authorized_contacts` and `notification_attempts`: owner-only destinations and simulated attempt records.
- `evidence`: owner and incident links, display filename, detected type, size, SHA-256, status, and verification time.
- `audit_logs` and `login_attempt_buckets`: operational audit references and HMAC-keyed failed-login state.

Evidence bytes are stored in a configured private filesystem directory, not in SQLite or the public static directory. SQLite startup migrations preserve supported legacy rows and add/backfill fields. The project does not use a separate migration framework; production schema changes would require reviewed, versioned migrations.

## 9. Authentication and role-based access control

Passwords are hashed with Argon2. Login returns a signed, expiring JWT with issuer, audience, role, and token-version claims. Protected endpoints compare these claims with the current active database account. Logout, password changes, role changes, and responder activation changes invalidate earlier tokens by incrementing the account token version. Login failures are throttled using HMAC-keyed account and direct-peer buckets.

| Role | Implemented access |
| --- | --- |
| `user` | Own incidents, contacts, assessment history, communications, and evidence. May activate/cancel own SOS through permitted lifecycle routes. |
| `authorized_responder` | Only incidents explicitly assigned to that responder; private owner evidence, contacts, communications, and assessment history remain unavailable. |
| `administrator` | Existing responder, assignment, role, status, and audit administration. Administrator status does not automatically grant private incident, contact, assessment, or evidence access. |

Server dependencies enforce these boundaries. The frontend hides private panels for other roles, but those UI controls are not the authorization boundary.

## 10. SOS lifecycle

The user opens the SOS dialog, reviews its explanation, and explicitly confirms. The frontend first persists a minimal action to IndexedDB with a UUID idempotency key. While online and signed in, it submits the action to `POST /api/incidents/sos`. The server derives the owner from the token, validates the request, prevents a second active incident, records the incident and timeline events, and creates simulated notification-attempt records in the same workflow.

The backend supports optional `Idempotency-Key` UUID replay for existing callers and offline retry safety. A matching key and payload return the original incident; a changed payload with that key is rejected. Owner cancellation is limited to active incidents. Resolution is available to the owner or an explicitly assigned responder. The lifecycle and offline branch are illustrated in [SHIELD_SOS_Lifecycle.mmd](SHIELD_SOS_Lifecycle.mmd).

## 11. Contextual distress assessment

The implemented version, `rule-based-v1`, considers five user-reported concerns: feeling unsafe, believing someone is following them, unwanted repeated contact, an unusual situation, and an unexpected journey change. No selected concerns maps to `NORMAL`; one maps to `CAUTION`; two or more map to `ELEVATED`. A `USER_DECLARED_EMERGENCY` result is associated with an explicit active SOS, not inferred by the assessment.

GPS movement may be reported for display but is marked as unused for classification. The rules are not statistically validated, do not estimate threat probability, and cannot determine whether a threat exists. The assessment never automatically activates SOS.

## 12. Emergency contact and communication workflow

Users manage their own contact display names, channels, and validated email or international-phone destinations. The application does not send SMS, WhatsApp, email, phone calls, or emergency-service requests. Instead, it stores a `SIMULATED` record per saved contact, or a generic DEMO record when no contacts are configured.

Communication history is owner-only and labels attempts as simulated. The API does not expose contact destinations in incident or communication history responses. Eligible retry actions create another simulated record and do not represent a delivery attempt or receipt.

## 13. Location consent and privacy

The browser requests one-time geolocation only after the user activates the location control and the browser grants permission. The user can continue without location or remove the selected location before submitting. Including location in simulated notifications requires a separate opt-in. Coordinates are omitted from incident lists and responder responses; the UI does not render coordinates in incident details.

The prototype has no background location tracking. Consent controls do not establish legal consent or prove location accuracy.

## 14. Evidence preservation and SHA-256 verification

The owner may upload JPEG, PNG, MP4, or PDF files up to the configured size limit (20 MiB by default). The service streams file bytes, checks the filename extension against a recognized signature, calculates an initial SHA-256, and writes to a random server-generated filename outside the static directory. API responses expose safe metadata, not internal storage paths.

Owner-only verification recalculates the hash and reports `INTACT`, `TAMPERED`, or `MISSING`. A matching hash shows only that current stored bytes match the hash recorded at upload. It does not prove who created the file, when the original was created, authenticity, chain of custody, or legal admissibility. Signature checks are not full content parsing or malware scanning. Evidence is not encrypted at rest.

## 15. Offline queue and synchronization

The IndexedDB `shield-offline-actions` store holds only explicitly confirmed SOS actions. Each item is partitioned locally by a stable account UUID; the server still derives the owner from the bearer token. Items do not store passwords, tokens, contacts, or evidence content. Explicitly consented coordinates may remain in the pending payload until synchronization or cancellation.

Queue states are `PENDING`, `SYNCING`, `SYNCED`, `FAILED`, and `CANCELLED`. The open dashboard attempts foreground synchronization when online and authenticated, on reconnection while open, or through the manual Sync action. Retries reuse the same idempotency key and are bounded. Authentication failures preserve the request pending sign-in. If IndexedDB cannot store a confirmed request, the client refuses to send an untracked SOS.

The service worker caches only the static shell and bypasses `/api/` requests. It does not run background sync. A queued request is not yet a server incident and is not a delivered alert. IndexedDB is not encrypted, may be cleared, and is device/browser-local. Legacy queue rows keyed only by numeric IDs are ignored rather than migrated to a potentially incorrect account.

## 16. Incident dashboard and timeline

The dashboard derives total, active, cancelled, and resolved counts from the authorized `GET /api/incidents` response. It includes latest activity, reference search, status filtering, sort order, refresh, loading/error/empty states, and a local queue panel. Responders receive only assigned incident records; administrators do not receive private incident totals by default.

Incident detail uses the existing incident endpoint plus owner-only communications, assessment, and evidence APIs. The timeline combines persisted `IncidentEvent` records with actual notification-attempt and linked-assessment timestamps. Evidence actions produce persisted events. The dashboard does not invent an offline-sync timestamp because synchronization confirmation is stored only in IndexedDB. UTC timestamps are formatted in the browser's local timezone.

## 17. Security validation

The Step 9 validation found and fixed four code-level gaps: token revocation on logout, login throttling, fail-closed SOS behavior when local queue storage is unavailable, and safe local queue ownership across database ID reuse. The review was not an independent penetration test or certification.

Other tested protections include backend owner/assignment checks, no-store API responses, CSP and browser security headers, strict extension/signature/size checks for evidence, storage outside static files, and escaping of user-provided dashboard text. See [security-validation.md](security-validation.md) for the detailed test record and limitations.

## 18. Testing methodology and results

Tests use isolated temporary SQLite databases, synthetic accounts and contacts, and harmless file fixtures. They exercise authentication and token invalidation, login throttling, role/assignment boundaries, SOS idempotency and concurrent replay, location consent, assessment behavior, simulated communication retries, evidence validation and integrity states, legacy migrations, and dashboard empty/private views.

| Check | Final Step 10 result (23 December 2026) |
| --- | --- |
| Baseline `python -m pytest -q` | 38 passed |
| Final `python -m pytest -q` | 44 passed; one upstream Starlette/httpx deprecation warning |
| `python -m compileall -q app tests` | Passed |
| `node --check app\static\app.js` | Passed |
| `node --check app\static\offline-queue.js` | Passed |
| `node --check app\static\sw.js` | Passed |
| Live `/health`, `/`, `/docs` | HTTP 200; health reported database connected |
| Browser checks | Step 9 checks covered sign-in/out, dashboard/timeline, synthetic evidence, offline sync, storage failure, and responsive widths; browser download event and screen-reader audit remain unverified |

These are prototype validation results and not evidence of production readiness. The Step 10 commands were rerun against the final documentation tree; the application source was not changed during submission preparation.

## 19. Known limitations

- Notifications remain simulated. No real person or emergency service is contacted, and delivery is not guaranteed.
- Assessment rules are advisory and unvalidated; they do not prove danger or predict threat probability.
- SHA-256 does not prove evidence authenticity, provenance, chain of custody, or legal admissibility.
- Evidence is not malware-scanned, encrypted at rest, or governed by a retention/deletion policy.
- Browser `sessionStorage` and IndexedDB are not encrypted; browser data can be cleared or lost.
- Login source throttling uses the direct ASGI peer address and is not sufficient edge protection for a reverse-proxy deployment.
- The project has not undergone independent penetration testing, formal certification, a full screen-reader audit, or cross-browser validation.
- The local database and evidence directory may contain machine-local content and must not be included in the submission pack.

## 20. Future enhancements (proposed, not implemented)

- Independent threat modeling, deployment review, monitoring, and versioned migrations.
- Reviewed at-rest encryption, malware scanning, and evidence retention/deletion controls.
- Broader screen-reader, keyboard, and supported-browser testing.
- Carefully designed external notification integrations, only after explicit consent, threat modeling, and independent review.
- Operational backup, recovery, privacy, and account-recovery procedures.

These are proposals only. No external notification provider, predictive AI, encryption, or malware scanner is implemented.

## 21. Conclusion

SHIELD demonstrates a user-controlled workflow that joins incident records, advisory self-reported assessments, explicit contact choices, simulated communications, private evidence handling, and offline request synchronization. Its security boundaries and limitations are visible in the interface and documentation. The result is a hackathon prototype for demonstrating design choices, not a production emergency-response service.

## 22. References and attribution

Project behavior and test results are documented from the SHIELD source tree and test suite. Framework and platform references:

1. FastAPI documentation: <https://fastapi.tiangolo.com/>
2. SQLAlchemy documentation: <https://docs.sqlalchemy.org/>
3. Python documentation: <https://docs.python.org/3/>
4. SQLite documentation: <https://www.sqlite.org/docs.html>
5. MDN Web Docs, IndexedDB API: <https://developer.mozilla.org/docs/Web/API/IndexedDB_API>
6. MDN Web Docs, Service Worker API: <https://developer.mozilla.org/docs/Web/API/Service_Worker_API>
7. Mermaid documentation: <https://mermaid.js.org/intro/>

SHIELD-specific implementation details are original to this project. The listed libraries and platforms remain the property of their respective maintainers and are declared in `requirements.txt`.
