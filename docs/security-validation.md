# Step 9 security validation

## Scope and limits

This validation covered the current SHIELD prototype's authentication, role boundaries, incident lifecycle and idempotency, evidence handling, input/rendering behavior, offline queue, browser headers, and basic responsive/accessibility behavior. It used synthetic accounts and a harmless 20-byte JPEG-signature test file against an isolated local database. No real contacts, location, emergency services, or notifications were used.

This was application-level code and test validation, not an independent penetration test, formal threat assessment, certification, or production-readiness review. A passing test does not establish that the system is safe for real emergency use.

## Findings and remediation

No evidence of actual compromise was found. The review identified code-level gaps:

| Finding | Severity | Remediation | Status |
| --- | --- | --- | --- |
| Logout left previously issued JWTs usable until expiry. | Medium | Logout increments the account token version; authentication rejects tokens from an earlier version. Password, role, and activation-state changes also invalidate earlier tokens. | Fixed; automated tests cover revocation and stale account-state tokens. |
| Login had no persistent account/source throttling. | Medium | Added HMAC-keyed failure buckets, bounded failure windows and temporary blocks, atomic SQLite updates, and `Retry-After` responses. Raw emails and source IPs are not stored in these buckets. | Fixed; threshold and concurrent-failure tests pass. |
| If local queue storage failed, the SOS client could not safely associate a request with its stable idempotency key. | Medium | The client now fails closed: it reports that the request was neither sent nor queued and does not issue the SOS API request. | Fixed; automated and live browser failure-path checks pass. |
| Queue records scoped only to a numeric database user ID could be shown under a different account after a database reset reused that ID. | Medium | Added a stable opaque server-generated UUID per account for IndexedDB partitioning. Legacy numeric-key entries are ignored rather than attributed to an account or deleted. | Fixed for new records; legacy records cannot be safely recovered automatically. |

## Automated results

- Baseline before the Step 9 fixes: **38 passed**.
- Final `python -m pytest -q`: **44 passed**, with one upstream Starlette/httpx deprecation warning.
- `python -m compileall -q app tests`: passed.
- `node --check app\static\app.js`: passed.
- `node --check app\static\offline-queue.js`: passed.
- `node --check app\static\sw.js`: passed.

The automated suite exercises invalid/expired and modified JWTs, logout revocation, login throttling including concurrent failures, role/account-state invalidation, owner-only and assignment-scoped incident access, responder/admin denial for private evidence and contacts, assessment privacy, SOS idempotency and concurrent retries, notification retry idempotency, upload signature/type/size validation, interrupted-upload cleanup, private evidence storage, and intact/tampered/missing-file verification.

## Live application checks

The isolated app ran on port 8001 because port 8000 was occupied by another process. `/health` returned `{"status":"ok","database":"connected"}`. Live response checks confirmed the configured CSP, frame protection, and `Cache-Control: no-store` behavior for private API responses.

Browser checks used a synthetic user and verified:

- Registration/sign-in, authenticated dashboard counts, incident details and local-time timeline presentation, SOS cancellation, and sign-out feedback.
- An HTML-looking incident description rendered as text; it did not create an image element.
- A harmless synthetic JPEG uploaded, displayed only safe metadata and its SHA-256, and verified as `INTACT`. No storage path was displayed.
- The download control displayed “Download started”; the browser automation did not capture a download event. Authorized download and role-denial behavior are covered by automated API tests.
- While offline, an explicitly confirmed request appeared as `PENDING` and caused no SOS API request. After reconnect, it became `SYNCED` and the server dashboard showed the resulting incident.
- A simulated local-storage/enqueue failure reported that the SOS request was not sent or queued; zero SOS API requests were observed.
- Logout cleared the signed-in view and showed the signed-out state.
- At 1365px desktop, 768px tablet, and 390px mobile widths, the page had no horizontal overflow after fixing the tablet incident-history controls. A keyboard-tab check showed a visible focus outline.

The live browser session did not exercise separate responder and administrator accounts; their API authorization boundaries were tested through the automated suite. No full screen-reader audit or cross-browser matrix was performed.

## Security boundaries and remaining risks

- Notifications remain simulated. SHIELD does not contact emergency services and cannot guarantee delivery.
- Evidence validation checks file signatures and configured size limits; it does not parse content or scan for malware. Evidence is not encrypted at rest. SHA-256 confirms only a match to the recorded upload hash, not authenticity, source, chain of custody, or legal admissibility.
- Browser `sessionStorage` and IndexedDB are not encrypted by this prototype. Users or browsers may clear local queue data. Legacy queue records keyed by numeric IDs are intentionally not migrated to UUID ownership keys; they remain untouched but are not shown or synchronized.
- Login source throttling uses the direct ASGI peer address and does not trust forwarded headers. Reverse-proxy deployments need correctly configured trusted-proxy handling and independent edge throttling.
- No retention/deletion policy, formal external security review, production monitoring, or deployment hardening is included.
- Geolocation and notification consent require appropriate user interaction in the UI, but this validation is not evidence of consent or location accuracy.

## Manual checks before any non-demo use

Perform a deployment-specific threat model and independent security review; configure secrets, TLS, trusted proxy handling, edge rate limits, backups, monitoring, and retention; review browser storage and account-recovery expectations; and conduct keyboard, assistive-technology, and supported-browser testing. Do not use the prototype for real emergency response or real personal data.
