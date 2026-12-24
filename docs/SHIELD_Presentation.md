# SHIELD — 12-slide presentation content

**INVENTRA 2026 National Innovation Hackathon · PS-05**

Use the suggested visuals as guidance. Capture genuine screenshots from the running application and synthetic test results; do not mock UI or imply delivery.

## Slide 1 — SHIELD

**Smart Personal Safety & Digital Evidence Protection System**

- INVENTRA 2026 National Innovation Hackathon
- Problem statement PS-05
- A user-controlled safety and evidence-preservation prototype
- Notifications are simulated only

**Suggested visual:** SHIELD title with a genuine dashboard screenshot, using a synthetic account.  
**Presenter explanation:** “SHIELD organizes a user-confirmed incident workflow and related records. It is a prototype, not an emergency-response service.”

## Slide 2 — Problem Statement

- Safety workflows can involve incident recording, contacting trusted people, and preserving files.
- Connectivity may not always be available.
- A user needs clear control over what information is shared.
- PS-05 asks us to explore safety support and evidence preservation.

**Suggested visual:** Simple user journey: concern → decision → record → review.  
**Presenter explanation:** “We focused on coordinating these steps without claiming to determine whether danger exists.”

## Slide 3 — Why Existing Solutions Need Improvement

- Some workflows require switching between separate tools.
- Online-only flows can be interrupted by weak connectivity.
- A status label should distinguish a simulated attempt from a delivered alert.
- A score should not be presented as proof of threat.

**Suggested visual:** A neutral workflow diagram with friction points; avoid unsupported market comparisons.  
**Presenter explanation:** “These are design concerns, not a claim that every existing product fails in these ways.”

## Slide 4 — Proposed SHIELD Solution

- One responsive interface for account, incident, assessment, and evidence tasks.
- SOS starts only after explicit user confirmation.
- Optional location is requested only after a separate user action.
- Owner-scoped evidence and timeline records.
- Browser-local queue for a confirmed SOS request while offline.

**Suggested visual:** SHIELD architecture diagram.  
**Presenter explanation:** “The server provides the authorized records; the browser queue holds a minimal request until it can synchronize.”

## Slide 5 — Key Features

- Authenticated user, responder, and administrator roles.
- Owner/assignment-scoped incident history and timeline.
- Transparent rule-based check-in.
- Private contacts and DEMO/SIMULATED communication records.
- Evidence upload, metadata, download, and SHA-256 integrity check.

**Suggested visual:** Five labeled feature cards with role and privacy icons.  
**Presenter explanation:** “Each feature is implemented in the prototype, but external notification delivery is not.”

## Slide 6 — System Architecture

- Responsive HTML/CSS/JavaScript client and service worker.
- FastAPI endpoints with server-side authentication and role checks.
- SQLAlchemy and SQLite for application records.
- Private filesystem directory for evidence bytes.
- IndexedDB is device-local and separate from server storage.

**Suggested visual:** Render [SHIELD_Architecture.mmd](SHIELD_Architecture.mmd) or show its exported diagram.  
**Presenter explanation:** “The service worker caches only the application shell. It bypasses private API responses.”

## Slide 7 — SOS and Distress Assessment Workflow

- The user reviews and confirms SOS.
- Location and notification-location sharing require distinct choices.
- The assessment uses self-reported concerns and explicit rules.
- An assessment never activates SOS or contacts anyone.
- SOS attempts are recorded as DEMO/SIMULATED.

**Suggested visual:** SOS lifecycle diagram and the assessment result panel.  
**Presenter explanation:** “The rule set is advisory, unvalidated, and not a prediction of threat probability.”

## Slide 8 — Evidence Vault and Digital Integrity

- Supported formats: JPEG, PNG, MP4, PDF, subject to the configured size limit.
- Extension/signature checks and a random private storage filename.
- Owner-only metadata, verification, and download actions.
- Recalculated SHA-256 status: INTACT, TAMPERED, or MISSING.

**Suggested visual:** Genuine screenshot of synthetic evidence metadata and INTACT status.  
**Presenter explanation:** “A hash comparison detects a change relative to the upload checksum; it does not prove authenticity or legal admissibility.”

## Slide 9 — Offline Support and Security

- Only an explicitly confirmed SOS is eligible for the local queue.
- Pending requests are not server incidents or delivered alerts.
- Reconnection requires an open dashboard, network, and valid sign-in.
- Retries reuse the same idempotency key and are bounded.
- Private API responses are not cached by the service worker.

**Suggested visual:** Genuine screenshots of PENDING and later SYNCED states.  
**Presenter explanation:** “If local storage cannot save the request, SHIELD refuses to send an untracked fallback request.”

## Slide 10 — Technology Stack and Implementation

- Python, FastAPI, Uvicorn, SQLAlchemy, and SQLite.
- Pydantic validation, Argon2 password hashing, signed expiring JWTs.
- Vanilla JavaScript, responsive CSS, IndexedDB, and service worker.
- Automated API tests use isolated databases and synthetic fixtures.

**Suggested visual:** Technology stack diagram or project tree.  
**Presenter explanation:** “The stack is intentionally small and runs locally with the provided Windows setup.”

## Slide 11 — Testing Results and Limitations

- Latest recorded suite: 44 passed; one upstream Starlette/httpx deprecation warning.
- Python compilation and three JavaScript syntax checks passed.
- Live health check returned HTTP 200 with database connected.
- Browser checks covered flows and desktop/tablet/mobile layouts.
- No independent penetration test, full screen-reader audit, or cross-browser matrix.

**Suggested visual:** Genuine terminal output and a responsive UI screenshot.  
**Presenter explanation:** “These results describe the tested prototype; they are not a certification or production-readiness claim.”

## Slide 12 — Future Scope and Conclusion

- Proposed: independent threat modeling and deployment review.
- Proposed: evidence encryption, malware scanning, and retention controls.
- Proposed: broader assistive-technology and browser testing.
- Proposed: carefully reviewed external notifications, only with consent and safeguards.
- Current outcome: a privacy-conscious, user-controlled hackathon prototype.

**Suggested visual:** “Implemented now / proposed next” two-column summary.  
**Presenter explanation:** “SHIELD demonstrates a workflow and its boundaries. Any real-world use would require substantial independent engineering and review.”
