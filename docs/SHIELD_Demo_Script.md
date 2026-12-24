# SHIELD — live demonstration script

**Target duration:** 6 minutes 30 seconds  
**Environment:** Local application, synthetic account, synthetic contact, and harmless synthetic file only.

## Before the judges arrive

- Start SHIELD locally using the Windows instructions in [README.md](../README.md).
- Confirm `/health` is healthy and `/docs` loads.
- Use a new synthetic user account; never use a real password or contact destination.
- Prepare a harmless test file. The following creates a 20-byte JPEG-signature fixture in the Windows temporary directory; it is not a real photograph:

```powershell
$demoFile = Join-Path $env:TEMP 'shield-synthetic.jpg'
[System.IO.File]::WriteAllBytes($demoFile, [byte[]](255,216,255,224,115,121,110,116,104,101,116,105,99,45,106,112,101,103,255,217))
```

- Keep notifications simulated. Do not enable a real integration or use personal information.
- Keep browser DevTools ready to toggle network offline/online for the queue demonstration.

## Timed demonstration

### 1. Introduce the safety problem — 0:00–0:20

- **Click:** No interaction; show the project title.
- **Judges observe:** SHIELD name, event, and problem statement.
- **Explain:** “This prototype organizes user-controlled incident and evidence workflows. It does not send alerts or contact emergency services.”

### 2. Register and sign in — 0:20–0:50

- **Click:** Select **Register**, enter a synthetic name, an `example.com` email, and a demo-only strong password; register, then sign in.
- **Judges observe:** Authenticated account and role.
- **Explain:** “Registration creates a normal user account. Elevated roles are not self-selected at registration.”

### 3. Show dashboard and incident history — 0:50–1:10

- **Click:** Review Overview and Incident history; use the empty state if this is a fresh account.
- **Judges observe:** Counts come from the signed-in account's records; empty states are informative.
- **Explain:** “The dashboard is based on server-authorized incident data, not sample statistics.”

### 4. Add a synthetic authorized contact — 1:10–1:35

- **Click:** In Authorized contacts, add a label such as `Demo contact`, relationship `Test`, channel SMS, and a reserved synthetic number such as `+14155550123`.
- **Judges observe:** Contact is shown only in the signed-in user's workspace.
- **Explain:** “This destination is test data. SHIELD stores it for the simulator and never sends it.”

### 5. Show the user-controlled assessment — 1:35–2:00

- **Click:** Select one concern and submit the assessment.
- **Judges observe:** Level, explanation, reported concerns, method version, and advisory message.
- **Explain:** “This is a deterministic rule-based check-in, not validated threat prediction. It does not trigger SOS.”

### 6. Deliberately activate SOS — 2:00–2:35

- **Click:** Select Activate SOS, leave location off, enter a synthetic description, and confirm.
- **Judges observe:** Confirmation dialog, active incident, reference, and changed dashboard counts.
- **Explain:** “Activation requires confirmation. Location is optional, and the request is associated with the authenticated user.”

### 7. Show simulated communications — 2:35–2:55

- **Click:** Open the incident details and communication history.
- **Judges observe:** `DEMO/SIMULATED` labels, attempt timestamp, retry count, and no delivery receipt.
- **Explain:** “These are persisted simulation records. No SMS, WhatsApp, email, or emergency-service message was delivered.”

### 8. Upload harmless synthetic evidence — 2:55–3:20

- **Click:** In the incident's owner-only evidence vault, choose `$demoFile` and upload.
- **Judges observe:** Safe filename, detected type, size, and SHA-256 metadata; no storage path.
- **Explain:** “The fixture is synthetic. The server stores bytes outside the public static directory.”

### 9. Verify integrity — 3:20–3:40

- **Click:** Select **Verify integrity**.
- **Judges observe:** `INTACT` and the verification timestamp.
- **Explain:** “This confirms the stored bytes match the checksum recorded at upload. It does not prove authenticity or legal admissibility.”

### 10. Review incident timeline — 3:40–4:00

- **Click:** Review the timeline and assessment history.
- **Judges observe:** Persisted SOS, notification-simulation, and assessment timestamps formatted for local display.
- **Explain:** “The timeline uses recorded events. Offline queue activity remains local and is not invented as a server event.”

### 11. Cancel the online incident — 4:00–4:20

- **Click:** Choose **Cancel SOS**, confirm cancellation, and return to the dashboard.
- **Judges observe:** Cancellation confirmation and recorded `CANCELLED` status.
- **Explain:** “This makes another user-confirmed SOS available for the offline demonstration.”

### 12. Demonstrate offline queueing — 4:20–4:55

- **Click:** In browser DevTools, set the current page's network to **Offline**. Confirm a second synthetic SOS.
- **Judges observe:** The request appears as `PENDING`; the dashboard still has no new server incident for it.
- **Explain:** “The action is stored only on this device. It is not yet a server incident and is not an alert.”

### 13. Reconnect and synchronize — 4:55–5:20

- **Click:** Set DevTools network back to **Online** and wait for the open dashboard to synchronize.
- **Judges observe:** Queue status becomes `SYNCED`; server incident history shows the new incident.
- **Explain:** “The authenticated request reuses the same idempotency key. A server confirmation means record creation only, not delivery.”

### 14. Cancel and explain privacy controls — 5:20–5:55

- **Click:** Cancel the new server incident. Point out the account role, owner-only evidence panel, and distinct location-consent controls.
- **Judges observe:** Lifecycle result and visible DEMO/SIMULATED privacy language.
- **Explain:** “Responders require explicit assignment and do not inherit owner evidence, contacts, or private assessments.”

### 15. Close with limitations and future scope — 5:55–6:30

- **Click:** Show the README or technical report.
- **Judges observe:** Security validation results and documented limitations.
- **Explain:** “The assessment is advisory, notifications are simulated, and evidence hashes do not establish authenticity. Independent review, storage protections, and broader accessibility testing remain future work.”

## Fallback plan

- **If internet access fails:** The application is local. Use the cached shell only if it is already available; show the pending queue and explain that synchronization requires connectivity. Do not claim server confirmation.
- **If the browser or service worker fails:** Continue with the local API docs and terminal test output. Explain that this is a fallback, not a live UI demonstration.
- **If offline DevTools are unavailable:** Show the existing queue panel and describe the tested transition. Do not fabricate a `PENDING` or `SYNCED` screenshot.
- **If evidence upload fails:** Skip verification, explain the storage/signature requirement, and use genuine existing automated test output. Do not substitute a fabricated UI state.
- **If an active incident blocks a second SOS:** Cancel or resolve the active synthetic incident through the application before attempting the offline scenario.

Do not use real phone numbers, addresses, passwords, private evidence, or emergency services during the demonstration.
