# SHIELD — screenshot and evidence checklist

Capture screenshots from the actual running application and actual test output. Use only synthetic accounts, contacts, descriptions, and evidence. Do not manufacture UI states, alter status text, or present a mockup as application output.

## Application screenshots

- [ ] Login dialog and registration form. Hide any typed password before capture.
- [ ] User dashboard with account-derived counts and empty state or synthetic incident data.
- [ ] SOS confirmation dialog showing simulated-only language and optional location controls.
- [ ] Active incident with reference, status, and simulated notification label.
- [ ] Communication history visibly labelled `DEMO/SIMULATED`.
- [ ] Assessment result with advisory rule-set explanation and method version.
- [ ] Evidence upload form using a harmless synthetic file.
- [ ] Evidence metadata and actual integrity-verification result (`INTACT`, `TAMPERED`, or `MISSING` as observed).
- [ ] Incident details and persisted timeline events.
- [ ] Offline queue showing an actual `PENDING` request while disconnected.
- [ ] Queue after reconnect with actual `SYNCED` server confirmation.
- [ ] Responsive mobile interface at a documented viewport width.
- [ ] User cancellation or resolution shown with the persisted status.

## Verification screenshots

- [ ] Full test-suite output showing the actual command, final pass/fail count, and any warning.
- [ ] Python compilation and JavaScript syntax-check output.
- [ ] `/health` response from the application actually running.
- [ ] API documentation at `/docs`, with no authenticated secrets or private responses visible.

## Privacy and authenticity review before sharing

- [ ] Use a synthetic account; remove or obscure account email and other identifiers if they are not needed.
- [ ] Do not capture passwords, bearer tokens, browser storage, request headers, or private API payloads.
- [ ] Do not include real contact destinations, addresses, coordinates, personal evidence, or real incident data.
- [ ] Keep all communication attempts visibly marked as simulated; do not crop away prototype warnings.
- [ ] Do not imply that a screenshot proves message delivery, threat detection, evidence authenticity, or legal admissibility.
- [ ] Keep the original capture unaltered. If a crop is needed for layout, retain the original and label the crop as such.
- [ ] Store only approved screenshots in the submission package; never include the local database, evidence directory, `.env`, or tokens.

## Capture record

For each submitted screenshot, record:

| Item | Record |
| --- | --- |
| Screenshot filename | |
| Date and time captured | |
| Application URL/route | |
| Viewport dimensions | |
| Synthetic data used | |
| Any crop or annotation | |
