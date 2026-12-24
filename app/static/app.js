const connectionLabel = document.getElementById("connection-status");
const connectionIndicator = connectionLabel?.closest(".connection");
const offlineConnectionLabel = document.getElementById("offline-connection-status");
const dashboardConnectivityLabel = document.getElementById("dashboard-connectivity");

function updateConnectionStatus() {
  if (!connectionLabel || !connectionIndicator) return;
  const online = navigator.onLine;
  connectionLabel.textContent = online ? "Online" : "Offline";
  connectionIndicator.classList.toggle("offline", !online);
  connectionIndicator.setAttribute("aria-label", online ? "Browser reports online" : "Browser reports offline");
  if (offlineConnectionLabel) {
    offlineConnectionLabel.textContent = online ? "Browser reports online" : "OFFLINE";
  }
  if (dashboardConnectivityLabel) {
    dashboardConnectivityLabel.textContent = online
      ? "Browser reports online"
      : "Offline — queued actions stay on this device";
  }
}

window.addEventListener("online", () => {
  updateConnectionStatus();
  if (currentUser?.role === "user") void syncQueuedActions("reconnected");
});
window.addEventListener("offline", updateConnectionStatus);
updateConnectionStatus();

const tokenKey = "shield.auth.token";
const offlineUserKey = "shield.offline.user";
const dialog = document.getElementById("auth-dialog");
const authOpen = document.getElementById("auth-open");
const authClose = document.getElementById("auth-close");
const logoutButton = document.getElementById("logout-button");
const sidebarLogoutButton = document.getElementById("sidebar-logout");
const welcomeUser = document.getElementById("welcome-user");
const profileNameInput = document.getElementById("profile-name");
const profileForm = document.getElementById("profile-form");
const passwordForm = document.getElementById("password-form");
const mobileMenuButton = document.getElementById("mobile-menu-button");
const sidebarBackdrop = document.getElementById("sidebar-backdrop");
const navigationLinks = [...document.querySelectorAll(".navigation .nav-link[href^='#']")];
const appShell = document.querySelector(".app-shell");
const loginForm = document.getElementById("login-form");
const registerForm = document.getElementById("register-form");
const loginTab = document.getElementById("login-tab");
const registerTab = document.getElementById("register-tab");
const sosDialog = document.getElementById("sos-dialog");
const cancelDialog = document.getElementById("cancel-dialog");
let currentUser = null;
let sessionVerified = false;
let selectedLocation = null;
let incidentToCancel = null;
let editingContactId = null;
let queueSyncPromise = null;
let queueRetryTimer = null;
let incidentRecords = [];
let assessmentHistory = [];
const safetyTimerStoragePrefix = "shield.safety-checkin.v1.";
let safetyTimerState = null;
let safetyTimerInterval = null;
let safetyTimerStorageWarning = "";

function safetyTimerStorageKey(ownerId) {
  return `${safetyTimerStoragePrefix}${ownerId}`;
}

function setSafetyTimerFeedback(message) {
  const feedback = document.getElementById("safety-timer-feedback");
  if (feedback && feedback.textContent !== message) feedback.textContent = message;
}

function readSafetyTimerState(ownerId) {
  const key = safetyTimerStorageKey(ownerId);
  let serialized;
  try {
    serialized = sessionStorage.getItem(key);
  } catch (_) {
    safetyTimerStorageWarning = "Browser session storage is unavailable; the check-in could not be restored.";
    throw new Error("Browser session storage is unavailable; the check-in could not be restored.");
  }
  if (!serialized) return null;
  let state;
  try {
    state = JSON.parse(serialized);
  } catch (_) {
    sessionStorage.removeItem(key);
    throw new Error("Saved check-in data was invalid and has been cleared.");
  }
  if (!window.ShieldSafetyTimer.isValid(state, ownerId)) {
    sessionStorage.removeItem(key);
    throw new Error("Saved check-in data was invalid and has been cleared.");
  }
  return window.ShieldSafetyTimer.refresh(state);
}

function storeSafetyTimerState(state) {
  try {
    sessionStorage.setItem(safetyTimerStorageKey(state.ownerId), JSON.stringify(state));
    safetyTimerStorageWarning = "";
    return true;
  } catch (_) {
    safetyTimerStorageWarning = "Browser session storage is unavailable. The timer state could not be saved.";
    return false;
  }
}

function formatSafetyTimerRemaining(milliseconds) {
  const totalSeconds = Math.ceil(milliseconds / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  return hours > 0
    ? `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`
    : `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

function renderSafetyTimer() {
  const duration = document.getElementById("safety-timer-duration");
  const description = document.getElementById("safety-timer-description");
  const start = document.getElementById("safety-timer-start");
  const remaining = document.getElementById("safety-timer-remaining");
  const journey = document.getElementById("safety-timer-journey");
  const pause = document.getElementById("safety-timer-pause");
  const complete = document.getElementById("safety-timer-safe");
  const cancel = document.getElementById("safety-timer-cancel");
  const sos = document.getElementById("safety-timer-sos");
  const canManage = currentUser?.role === "user" &&
    sessionVerified &&
    typeof currentUser.queue_owner_key === "string";
  const active = ["running", "paused", "expired"].includes(safetyTimerState?.status);
  const running = safetyTimerState?.status === "running";
  const expired = safetyTimerState?.status === "expired";

  if (duration) duration.disabled = !canManage || active;
  if (description) description.disabled = !canManage || active;
  if (start) start.disabled = !canManage || active;
  if (remaining) {
    remaining.textContent = active
      ? formatSafetyTimerRemaining(window.ShieldSafetyTimer.remaining(safetyTimerState))
      : "--:--";
  }
  if (journey) {
    journey.textContent = safetyTimerState?.description || "";
    journey.classList.toggle("hidden", !safetyTimerState?.description);
  }
  if (pause) {
    pause.classList.toggle("hidden", !running && safetyTimerState?.status !== "paused");
    pause.disabled = !active;
    pause.textContent = running ? "Pause timer" : "Resume timer";
  }
  if (complete) {
    complete.classList.toggle("hidden", !active);
    complete.disabled = !active;
  }
  if (cancel) {
    cancel.classList.toggle("hidden", !active);
    cancel.disabled = !active;
  }
  if (sos) {
    sos.classList.toggle("hidden", !expired);
    sos.disabled = !canManage || document.getElementById("open-sos-button")?.disabled;
  }
  const feedback = !canManage
    ? "Sign in as a user to start a private check-in."
    : expired
      ? "Your check-in time has ended. Are you safe? Choose an action below; no alert has been sent."
      : running
        ? "Check-in running. Expiry only displays a reminder; it will not activate SOS."
        : safetyTimerState?.status === "paused"
          ? "Check-in paused. Resume it or cancel it when you choose."
          : safetyTimerState?.status === "completed"
            ? "You confirmed that you are safe. No alert was sent."
            : safetyTimerState?.status === "cancelled"
              ? "Check-in cancelled. Nothing was sent."
              : "Start a check-in when you choose. Timer state stays in this browser session.";
  setSafetyTimerFeedback(
    safetyTimerStorageWarning
      ? `${feedback} ${safetyTimerStorageWarning}`
      : feedback,
  );
}

function stopSafetyTimerTick() {
  if (safetyTimerInterval !== null) {
    window.clearInterval(safetyTimerInterval);
    safetyTimerInterval = null;
  }
}

function tickSafetyTimer() {
  if (!safetyTimerState || safetyTimerState.status !== "running") {
    stopSafetyTimerTick();
    return;
  }
  const updated = window.ShieldSafetyTimer.refresh(safetyTimerState);
  if (updated !== safetyTimerState) {
    safetyTimerState = updated;
    storeSafetyTimerState(safetyTimerState);
    if (safetyTimerState.status === "expired") stopSafetyTimerTick();
  }
  renderSafetyTimer();
}

function refreshSafetyTimerForAccount() {
  stopSafetyTimerTick();
  safetyTimerState = null;
  if (
    currentUser?.role === "user" &&
    sessionVerified &&
    typeof currentUser.queue_owner_key === "string"
  ) {
    try {
      safetyTimerState = readSafetyTimerState(currentUser.queue_owner_key);
      if (safetyTimerState?.status === "expired") {
        storeSafetyTimerState(safetyTimerState);
      }
    } catch (error) {
      safetyTimerStorageWarning = error.message;
    }
  }
  renderSafetyTimer();
  if (safetyTimerState?.status === "running") {
    safetyTimerInterval = window.setInterval(tickSafetyTimer, 1000);
  }
}

function finishSafetyTimer(status) {
  if (!safetyTimerState || !currentUser?.queue_owner_key) return;
  try {
    sessionStorage.removeItem(safetyTimerStorageKey(currentUser.queue_owner_key));
  } catch (_) {
    safetyTimerStorageWarning = "Browser session storage is unavailable. The check-in could not be cleared.";
    renderSafetyTimer();
    return;
  }
  stopSafetyTimerTick();
  safetyTimerState = { ...safetyTimerState, status };
  renderSafetyTimer();
}

document.getElementById("safety-timer-start")?.addEventListener("click", () => {
  if (currentUser?.role !== "user" || !sessionVerified || !currentUser.queue_owner_key) return;
  const duration = Number(document.getElementById("safety-timer-duration").value);
  const description = document.getElementById("safety-timer-description").value.trim();
  let nextState;
  try {
    nextState = window.ShieldSafetyTimer.create(
      currentUser.queue_owner_key,
      duration,
      description,
    );
  } catch (error) {
    setSafetyTimerFeedback(error.message);
    return;
  }
  if (!storeSafetyTimerState(nextState)) return;
  safetyTimerState = nextState;
  refreshSafetyTimerForAccount();
});

document.getElementById("safety-timer-pause")?.addEventListener("click", () => {
  if (!safetyTimerState || !currentUser?.queue_owner_key) return;
  const nextState = safetyTimerState.status === "paused"
    ? window.ShieldSafetyTimer.resume(safetyTimerState)
    : window.ShieldSafetyTimer.pause(safetyTimerState);
  if (!storeSafetyTimerState(nextState)) return;
  safetyTimerState = nextState;
  if (nextState.status === "running") {
    stopSafetyTimerTick();
    safetyTimerInterval = window.setInterval(tickSafetyTimer, 1000);
  } else {
    stopSafetyTimerTick();
  }
  renderSafetyTimer();
});

document.getElementById("safety-timer-safe")?.addEventListener("click", () => {
  finishSafetyTimer("completed");
});
document.getElementById("safety-timer-cancel")?.addEventListener("click", () => {
  finishSafetyTimer("cancelled");
});
document.getElementById("safety-timer-sos")?.addEventListener("click", () => {
  if (safetyTimerState?.status === "expired") {
    document.getElementById("open-sos-button")?.click();
  }
});

function setError(id, message) {
  const element = document.getElementById(id);
  if (element) element.textContent = message || "";
}

function switchAuthTab(tab) {
  const registering = tab === "register";
  loginForm?.classList.toggle("hidden", registering);
  registerForm?.classList.toggle("hidden", !registering);
  loginTab?.classList.toggle("active", !registering);
  registerTab?.classList.toggle("active", registering);
  setError("login-error");
  setError("register-error");
}

async function api(path, options = {}) {
  const token = sessionStorage.getItem(tokenKey);
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { ...options, headers });
  let data = {};
  try { data = await response.json(); } catch (_) {}
  if (!response.ok) {
    const message = typeof data.detail === "string" ? data.detail : "The request could not be completed.";
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return data;
}

async function uploadApi(path, body) {
  const token = sessionStorage.getItem(tokenKey);
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  const response = await fetch(path, { method: "POST", headers, body });
  let data = {};
  try { data = await response.json(); } catch (_) {}
  if (!response.ok) {
    const message = typeof data.detail === "string"
      ? data.detail
      : "The evidence upload could not be completed.";
    throw new Error(message);
  }
  return data;
}

function readOfflineUser() {
  try {
    const cached = JSON.parse(sessionStorage.getItem(offlineUserKey) || "null");
    const roles = ["user", "authorized_responder", "administrator"];
    if (
      Number.isInteger(cached?.id) &&
      roles.includes(cached.role) &&
      typeof cached.queue_owner_key === "string" &&
      /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(cached.queue_owner_key)
    ) {
      return {
        id: cached.id,
        role: cached.role,
        queue_owner_key: cached.queue_owner_key,
      };
    }
  } catch (_) {}
  return null;
}

function updateAccount(user, verified = true) {
  const copy = document.querySelector(".account-copy");
  const avatar = document.querySelector(".avatar");
  const account = document.querySelector(".account");
  const settingsControls = document.querySelectorAll("#profile-form input, #profile-save, #password-form input, #password-save");
  currentUser = user;
  sessionVerified = Boolean(user && verified);
  if (welcomeUser) {
    welcomeUser.textContent = user
      ? verified
        ? `Welcome back, ${user.full_name || "there"}`
        : "Welcome back — offline session"
      : "Welcome to your safety workspace";
  }
  if (profileNameInput) profileNameInput.value = verified && user ? user.full_name || "" : "";
  settingsControls.forEach((control) => { control.disabled = !sessionVerified; });
  sidebarLogoutButton?.classList.toggle("hidden", !user);
  if (sidebarLogoutButton) sidebarLogoutButton.disabled = !user;
  if (user) {
    if (verified) {
      sessionStorage.setItem(offlineUserKey, JSON.stringify({
        id: user.id,
        role: user.role,
        queue_owner_key: user.queue_owner_key,
      }));
    }
    account?.setAttribute("aria-label", "Signed-in account");
    if (copy) {
      copy.innerHTML = verified
        ? `<strong>${escapeHtml(user.full_name || user.email)}</strong><small>${escapeHtml(user.role)} · ${user.is_active ? "Active" : "Inactive"}</small>`
        : sessionStorage.getItem(tokenKey)
          ? "<strong>Offline session</strong><small>Sign-in will be checked when online</small>"
          : "<strong>Sign-in required</strong><small>Queued actions are preserved</small>";
    }
    if (avatar) avatar.textContent = verified
      ? (user.full_name || user.email).slice(0, 1).toUpperCase()
      : "O";
    authOpen?.classList.add("hidden");
    logoutButton?.classList.remove("hidden");
    if (verified) {
      refreshIncidents();
      refreshAssessments();
      refreshContacts();
      if (user.role === "user") void resumeQueueForUser(user.queue_owner_key);
    } else {
      renderIncidents([]);
      renderAssessments(null, [], false);
      renderContacts([], false);
    }
  } else {
    account?.setAttribute("aria-label", "Guest account, not signed in");
    sessionStorage.removeItem(tokenKey);
    sessionStorage.removeItem(offlineUserKey);
    if (copy) copy.innerHTML = "<strong>Guest session</strong><small>Not signed in</small>";
    if (avatar) avatar.textContent = "G";
    authOpen?.classList.remove("hidden");
    logoutButton?.classList.add("hidden");
    passwordForm?.reset();
    document.getElementById("profile-feedback").textContent = "";
    document.getElementById("password-feedback").textContent = "";
    renderIncidents([]);
    renderAssessments(null, [], false);
    resetContactForm();
    renderContacts([], false);
  }
  refreshSafetyTimerForAccount();
  void refreshOfflineQueue();
}

function requireSignInForQueue() {
  sessionStorage.removeItem(tokenKey);
  const cachedUser = readOfflineUser();
  if (cachedUser) {
    updateAccount(cachedUser, false);
  } else {
    updateAccount(null);
  }
}

function markSessionVerified() {
  if (!currentUser) return;
  sessionVerified = true;
  if (currentUser.full_name || currentUser.email) return;
  const copy = document.querySelector(".account-copy");
  const avatar = document.querySelector(".avatar");
  if (copy) copy.innerHTML = "<strong>Signed-in user</strong><small>user · Active</small>";
  if (avatar) avatar.textContent = "U";
}

function setNavigationOpen(open) {
  appShell?.classList.toggle("nav-open", open);
  mobileMenuButton?.setAttribute("aria-expanded", String(open));
  mobileMenuButton?.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
}

function setActiveNavigation(link) {
  navigationLinks.forEach((item) => {
    const active = item === link;
    item.classList.toggle("active", active);
    if (active) item.setAttribute("aria-current", "location");
    else item.removeAttribute("aria-current");
  });
}

mobileMenuButton?.addEventListener("click", () => {
  setNavigationOpen(mobileMenuButton.getAttribute("aria-expanded") !== "true");
});
sidebarBackdrop?.addEventListener("click", () => setNavigationOpen(false));
navigationLinks.forEach((link) => {
  link.addEventListener("click", () => {
    setActiveNavigation(link);
    setNavigationOpen(false);
  });
});
window.addEventListener("keydown", (event) => {
  if (event.key === "Escape") setNavigationOpen(false);
});
if ("IntersectionObserver" in window) {
  const navigationObserver = new IntersectionObserver((entries) => {
    const current = entries
      .filter((entry) => entry.isIntersecting)
      .sort((left, right) => left.boundingClientRect.top - right.boundingClientRect.top)[0];
    if (!current) return;
    const link = navigationLinks.find((item) => item.hash === `#${current.target.id}`);
    if (link) setActiveNavigation(link);
  }, { rootMargin: "-18% 0px -70% 0px", threshold: 0 });
  navigationLinks.forEach((link) => {
    const target = link.hash === "#overview" ? null : document.querySelector(link.hash);
    if (target) navigationObserver.observe(target);
  });
}

function escapeHtml(value) {
  const element = document.createElement("div");
  element.textContent = value;
  return element.innerHTML;
}

authOpen?.addEventListener("click", () => {
  switchAuthTab("login");
  dialog?.showModal();
});
authClose?.addEventListener("click", () => dialog?.close());
loginTab?.addEventListener("click", () => switchAuthTab("login"));
registerTab?.addEventListener("click", () => switchAuthTab("register"));

document.querySelectorAll(".show-password").forEach((button) => {
  button.addEventListener("click", () => {
    const input = document.getElementById(button.dataset.target);
    if (!input) return;
    input.type = input.type === "password" ? "text" : "password";
    button.textContent = input.type === "password" ? "Show" : "Hide";
  });
});

loginForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  setError("login-error");
  try {
    const data = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({
        email: document.getElementById("login-email").value,
        password: document.getElementById("login-password").value,
      }),
    });
    sessionStorage.setItem(tokenKey, data.access_token);
    updateAccount(data.user);
    dialog?.close();
  } catch (error) {
    setError("login-error", error.message);
  }
});

registerForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  setError("register-error");
  const password = document.getElementById("register-password").value;
  const confirm = document.getElementById("register-confirm").value;
  if (password !== confirm) {
    setError("register-error", "Passwords do not match.");
    return;
  }
  try {
    await api("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({
        full_name: document.getElementById("register-name").value,
        email: document.getElementById("register-email").value,
        password,
      }),
    });
    switchAuthTab("login");
    document.getElementById("login-email").value = document.getElementById("register-email").value;
    setError("login-error", "Registration complete. Please log in.");
  } catch (error) {
    setError("register-error", error.message);
  }
});

async function logoutCurrentSession() {
  try {
    await api("/api/auth/logout", { method: "POST" });
  } catch {
    updateAccount(null);
    setOfflineFeedback(
      "Signed out on this device, but server-side token revocation could not be confirmed. Reconnect and sign out again to invalidate the existing session.",
    );
    return;
  }
  updateAccount(null);
  setOfflineFeedback("Signed out. The server invalidated existing access tokens.");
}
logoutButton?.addEventListener("click", logoutCurrentSession);
sidebarLogoutButton?.addEventListener("click", logoutCurrentSession);

profileForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const feedback = document.getElementById("profile-feedback");
  const button = document.getElementById("profile-save");
  if (!sessionVerified) {
    feedback.textContent = "Sign in online to update your profile.";
    feedback.classList.add("error");
    return;
  }
  button.disabled = true;
  feedback.textContent = "";
  feedback.classList.remove("error");
  try {
    const user = await api("/api/users/me", {
      method: "PATCH",
      body: JSON.stringify({ full_name: profileNameInput.value.trim() }),
    });
    updateAccount(user);
    feedback.textContent = "Profile updated.";
  } catch (error) {
    feedback.textContent = error.message;
    feedback.classList.add("error");
  } finally {
    button.disabled = !sessionVerified;
  }
});

passwordForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const feedback = document.getElementById("password-feedback");
  const button = document.getElementById("password-save");
  const currentPassword = document.getElementById("current-password").value;
  const newPassword = document.getElementById("new-password").value;
  const confirmPassword = document.getElementById("confirm-new-password").value;
  if (!sessionVerified) {
    feedback.textContent = "Sign in online to change your password.";
    feedback.classList.add("error");
    return;
  }
  if (newPassword !== confirmPassword) {
    feedback.textContent = "The new passwords do not match.";
    feedback.classList.add("error");
    return;
  }
  button.disabled = true;
  feedback.textContent = "";
  feedback.classList.remove("error");
  try {
    const result = await api("/api/users/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    });
    passwordForm.reset();
    updateAccount(null);
    feedback.textContent = result.detail || "Password changed. Please sign in again.";
    setOfflineFeedback("Password changed. The server invalidated existing sessions; sign in again to continue.");
  } catch (error) {
    feedback.textContent = error.message;
    feedback.classList.add("error");
  } finally {
    button.disabled = !sessionVerified;
  }
});

async function restoreSession() {
  if (!sessionStorage.getItem(tokenKey)) return;
  try {
    updateAccount(await api("/api/users/me"));
  } catch (error) {
    if (error.status === 401 || error.status === 403) {
      requireSignInForQueue();
      return;
    }
    const cachedUser = readOfflineUser();
    if (cachedUser) {
      updateAccount(cachedUser, false);
      setOfflineFeedback(
        "Your saved session could not be checked. Queued actions remain on this device; synchronization requires a valid sign-in.",
      );
      if (navigator.onLine) void syncQueuedActions("session revalidation failed");
    }
  }
}
restoreSession();
void refreshOfflineQueue();

function formatTime(value) {
  if (!value) return "Not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Not recorded" : date.toLocaleString();
}

function getLinkedAssessments(incidentId) {
  return currentUser?.role === "user"
    ? assessmentHistory.filter((item) => item.incident_id === incidentId)
    : [];
}

function getLatestIncidentActivity(incident) {
  const activities = [];
  (incident.events || []).forEach((event) => {
    activities.push({
      at: event.created_at,
      label: event.event_type.replaceAll("_", " "),
    });
  });
  (incident.notifications || []).forEach((notification) => {
    activities.push({
      at: notification.created_at,
      label: `Notification ${notification.status || "attempt"}`,
    });
  });
  getLinkedAssessments(incident.id).forEach((assessment) => {
    activities.push({
      at: assessment.assessed_at,
      label: `Assessment ${assessment.level.replaceAll("_", " ")}`,
    });
  });
  activities.push({
    at: incident.updated_at || incident.created_at,
    label: "Incident record",
  });
  return activities
    .filter((activity) => Number.isFinite(Date.parse(activity.at || "")))
    .sort((left, right) => Date.parse(right.at) - Date.parse(left.at))[0] || null;
}

function renderDashboardMetrics(incidents = incidentRecords) {
  const metrics = document.getElementById("dashboard-metrics");
  const scope = document.getElementById("dashboard-scope");
  const note = document.getElementById("dashboard-scope-note");
  const latest = document.getElementById("dashboard-latest-activity");
  if (!metrics || !note || !latest) return;

  const values = {
    total: document.getElementById("metric-total"),
    active: document.getElementById("metric-active"),
    cancelled: document.getElementById("metric-cancelled"),
    resolved: document.getElementById("metric-resolved"),
  };
  const setValues = (value) => Object.values(values).forEach((element) => {
    if (element) element.textContent = value;
  });
  if (!currentUser) {
    setValues("—");
    note.textContent = "Sign in to load incident metrics from your authorized records.";
    latest.textContent = "Sign in to view incident activity.";
    if (scope) scope.textContent = "PRIVATE TO YOUR ACCOUNT";
  } else if (!sessionVerified && currentUser.role !== "administrator") {
    setValues("—");
    note.textContent = "Incident metrics require a verified connection. Locally queued actions are shown separately.";
    latest.textContent = "Server incident activity is unavailable until your session is verified.";
    if (scope) scope.textContent = currentUser.role === "authorized_responder"
      ? "ASSIGNED INCIDENTS ONLY"
      : "PRIVATE TO YOUR ACCOUNT";
  } else if (currentUser.role === "administrator") {
    setValues("—");
    note.textContent = "Incident details and private incident totals are not available to administrator accounts.";
    latest.textContent = "No private incident activity is available in this role.";
    if (scope) scope.textContent = "PRIVATE INCIDENTS RESTRICTED";
  } else {
    if (values.total) values.total.textContent = String(incidents.length);
    if (values.active) values.active.textContent = String(incidents.filter((item) => item.status === "ACTIVE").length);
    if (values.cancelled) values.cancelled.textContent = String(incidents.filter((item) => item.status === "CANCELLED").length);
    if (values.resolved) values.resolved.textContent = String(incidents.filter((item) => item.status === "RESOLVED").length);
    note.textContent = currentUser.role === "authorized_responder"
      ? "Counts include only incidents explicitly assigned to this responder."
      : "Counts are calculated from your authenticated incident records.";
    if (scope) scope.textContent = currentUser.role === "authorized_responder"
      ? "ASSIGNED INCIDENTS ONLY"
      : "PRIVATE TO YOUR ACCOUNT";
    const mostRecent = incidents
      .map((incident) => ({ incident, activity: getLatestIncidentActivity(incident) }))
      .filter((item) => item.activity)
      .sort((left, right) =>
        Date.parse(right.activity.at) - Date.parse(left.activity.at)
      )[0];
    latest.textContent = mostRecent
      ? `Incident ${mostRecent.incident.reference} · ${mostRecent.activity.label} · ${formatTime(mostRecent.activity.at)}`
      : incidents.length
        ? "No timeline activity has been recorded."
        : "No incident activity yet. A user-confirmed incident will appear here.";
  }
  metrics.setAttribute("aria-busy", "false");
}

function filterIncidentRecords(incidents) {
  const query = document.getElementById("incident-search")?.value.trim().toLowerCase() || "";
  const statusFilter = document.getElementById("incident-status-filter")?.value || "ALL";
  const sortOrder = document.getElementById("incident-sort")?.value || "newest";
  return incidents
    .filter((incident) =>
      (!query || incident.reference.toLowerCase().includes(query)) &&
      (statusFilter === "ALL" || incident.status === statusFilter)
    )
    .sort((left, right) => {
      const leftTime = Date.parse(left.created_at || left.activated_at || "") || 0;
      const rightTime = Date.parse(right.created_at || right.activated_at || "") || 0;
      return sortOrder === "oldest" ? leftTime - rightTime : rightTime - leftTime;
    });
}

function makeIdempotencyKey() {
  if (!window.crypto?.getRandomValues) {
    throw new Error("Secure random IDs are unavailable; the SOS request was not queued.");
  }
  if (typeof window.crypto.randomUUID === "function") return window.crypto.randomUUID();
  const bytes = new Uint8Array(16);
  window.crypto.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

function setOfflineFeedback(message) {
  const feedback = document.getElementById("offline-sync-feedback");
  if (feedback) feedback.textContent = message || "";
}

function setOfflineStorageError(message) {
  const error = document.getElementById("offline-storage-error");
  if (error) error.textContent = message || "";
}

function isQueueActionEligible(item, now = Date.now()) {
  if (item.authRequired) return false;
  if (item.status === "PENDING") {
    return Number(item.nextAttemptAt || 0) <= now;
  }
  return item.status === "SYNCING" && Number(item.syncLeaseUntil || 0) <= now;
}

function renderOfflineQueue(items, available = true) {
  const list = document.getElementById("offline-queue-list");
  const pendingCount = document.getElementById("offline-pending-count");
  const syncingCount = document.getElementById("offline-syncing-count");
  const syncedCount = document.getElementById("offline-synced-count");
  const failedCount = document.getElementById("offline-failed-count");
  const cancelledCount = document.getElementById("offline-cancelled-count");
  const lastSync = document.getElementById("offline-last-sync");
  const syncButton = document.getElementById("offline-sync-now");
  const signInButton = document.getElementById("offline-sign-in");
  const authPrompt = document.getElementById("offline-auth-prompt");
  if (!list || !pendingCount || !syncedCount || !failedCount || !lastSync) return;

  const isUser = currentUser?.role === "user";
  const hasToken = Boolean(sessionStorage.getItem(tokenKey));
  const needsLogin = !isUser || !hasToken || !currentUser?.queue_owner_key ||
    items.some((item) => item.status === "PENDING" && item.authRequired);
  const canSync = isUser && hasToken && !needsLogin;
  const pendingItems = items.filter((item) => item.status === "PENDING");
  const syncingItems = items.filter((item) => item.status === "SYNCING");
  const syncedItems = items.filter((item) => item.status === "SYNCED");
  const failedItems = items.filter((item) => item.status === "FAILED");
  const cancelledItems = items.filter((item) => item.status === "CANCELLED");
  const countValue = (count) => isUser && available ? String(count) : "—";
  pendingCount.textContent = countValue(pendingItems.length);
  if (syncingCount) syncingCount.textContent = countValue(syncingItems.length);
  syncedCount.textContent = countValue(syncedItems.length);
  failedCount.textContent = countValue(failedItems.length);
  if (cancelledCount) cancelledCount.textContent = countValue(cancelledItems.length);
  const dashboardPending = document.getElementById("dashboard-queue-pending");
  const dashboardSynced = document.getElementById("dashboard-queue-synced");
  const dashboardFailed = document.getElementById("dashboard-queue-failed");
  if (dashboardPending) dashboardPending.textContent = countValue(pendingItems.length + syncingItems.length);
  if (dashboardSynced) dashboardSynced.textContent = countValue(syncedItems.length);
  if (dashboardFailed) dashboardFailed.textContent = countValue(failedItems.length);

  const syncTimes = items
    .map((item) => Number(item.lastSyncAt || 0))
    .filter((timestamp) => timestamp > 0);
  lastSync.textContent = !isUser || !available
    ? "—"
    : syncTimes.length
    ? formatTime(new Date(Math.max(...syncTimes)).toISOString())
    : "Not yet synchronized";

  if (syncButton) {
    syncButton.disabled = !navigator.onLine || !canSync ||
      !items.some((item) => isQueueActionEligible(item));
  }
  if (signInButton) signInButton.classList.toggle("hidden", canSync);
  if (authPrompt) {
    authPrompt.classList.toggle("hidden", canSync);
    authPrompt.textContent = isUser && !hasToken
      ? "Your sign-in expired. Sign in with the same account to review and synchronize its queued actions."
      : isUser && !currentUser?.queue_owner_key
        ? "Sign in online to verify this account before accessing its local queue."
      : isUser && items.some((item) => item.authRequired)
        ? "Sign in again to synchronize your queued SOS requests."
      : "Sign in with the normal user account that created a queued action to review and synchronize it.";
  }

  if (!currentUser) {
    list.innerHTML = "<p>Sign in with the account that created a queued action to view it. Queue contents are not shown to other accounts.</p>";
    return;
  }
  if (!available) {
    list.innerHTML = "<p class=\"auth-error\">Offline queue data is unavailable. No action status can be confirmed.</p>";
    return;
  }
  if (!isUser) {
    list.innerHTML = "<p>Only normal user accounts can create or synchronize queued SOS requests.</p>";
    return;
  }
  if (!items.length) {
    list.innerHTML = "<p>No queued SOS actions for this account on this device.</p>";
    return;
  }

  const labels = {
    PENDING: "PENDING",
    SYNCING: "SYNCING",
    SYNCED: "SYNCED",
    FAILED: "FAILED",
    CANCELLED: "CANCELLED LOCALLY",
  };
  list.innerHTML = items.map((item) => {
    const statusText = labels[item.status] || "UNKNOWN";
    let detail = "Confirmed SOS request saved on this device; waiting for a connection and sign-in.";
    if (item.status === "SYNCING") {
      detail = "Submitting the confirmed request to SHIELD; no delivery is implied.";
    } else if (item.status === "SYNCED") {
      detail = `SHIELD confirmed incident ${escapeHtml(item.incidentReference || "creation")}. Notifications remain DEMO/SIMULATED.`;
    } else if (item.status === "FAILED") {
      detail = escapeHtml(item.errorMessage || "The request was not synchronized.");
    } else if (item.status === "CANCELLED") {
      detail = item.mayHaveReachedServer
        ? "Future local retries were stopped. Check incident history; any incident already created must be cancelled separately."
        : "Removed from this device before synchronization. No server incident was created by this queued item.";
    } else if (item.authRequired) {
      detail = "Sign in again before synchronization can continue.";
    } else if (item.mayHaveReachedServer) {
      detail = "The previous result was not confirmed. Retrying uses the same key to avoid duplicate incidents.";
    }
    const canCancel = item.status === "PENDING" || item.status === "FAILED";
    const canRetry = item.status === "FAILED" && item.retryable;
    return `
      <article class="offline-queue-item">
        <div class="offline-queue-heading">
          <div><strong>Confirmed SOS request</strong><span>Created ${escapeHtml(formatTime(new Date(item.createdAt).toISOString()))}</span></div>
          <span class="offline-status offline-status-${escapeHtml(item.status.toLowerCase())}">${escapeHtml(statusText)}</span>
        </div>
        <p>${detail}</p>
        ${item.errorCode ? `<small>Result: ${escapeHtml(item.errorCode)}</small>` : ""}
        <div class="offline-item-actions">
          ${canRetry ? `<button class="secondary-button retry-offline-action" type="button" data-action-id="${escapeHtml(item.id)}" aria-label="Retry synchronizing queued SOS request">Retry synchronization</button>` : ""}
          ${canCancel ? `<button class="secondary-button cancel-offline-action" type="button" data-action-id="${escapeHtml(item.id)}" aria-label="Remove queued SOS request from this device">${item.status === "FAILED" ? "Remove local copy" : "Cancel local request"}</button>` : ""}
        </div>
      </article>`;
  }).join("");

  list.querySelectorAll(".cancel-offline-action").forEach((button) => {
    button.addEventListener("click", () => cancelQueuedAction(button.dataset.actionId));
  });
  list.querySelectorAll(".retry-offline-action").forEach((button) => {
    button.addEventListener("click", () => retryQueuedAction(button.dataset.actionId));
  });
}

async function refreshOfflineQueue() {
  const list = document.getElementById("offline-queue-list");
  if (list) list.setAttribute("aria-busy", "true");
  try {
    await window.ShieldOfflineQueue.open();
    setOfflineStorageError("");
    const items = currentUser?.role === "user" && currentUser.queue_owner_key
      ? await window.ShieldOfflineQueue.list(currentUser.queue_owner_key)
      : [];
    renderOfflineQueue(items);
    scheduleQueueRetry(items);
  } catch (error) {
    setOfflineStorageError(error.message);
    renderOfflineQueue([], false);
  } finally {
    list?.removeAttribute("aria-busy");
  }
}

async function resumeQueueForUser(queueOwnerKey) {
  try {
    await window.ShieldOfflineQueue.resume(queueOwnerKey);
    await refreshOfflineQueue();
    if (navigator.onLine && currentUser?.queue_owner_key === queueOwnerKey) {
      await syncQueuedActions("session restored");
    }
  } catch (error) {
    setOfflineStorageError(error.message);
  }
}

function scheduleQueueRetry(items) {
  if (queueRetryTimer) window.clearTimeout(queueRetryTimer);
  queueRetryTimer = null;
  if (!navigator.onLine || currentUser?.role !== "user" ||
      !sessionStorage.getItem(tokenKey)) return;
  const nextTime = items
    .filter((item) =>
      !item.authRequired &&
      ((item.status === "PENDING" && Number(item.nextAttemptAt || 0) > Date.now()) ||
        (item.status === "SYNCING" && Number(item.syncLeaseUntil || 0) > Date.now()))
    )
    .map((item) => item.status === "SYNCING"
      ? Number(item.syncLeaseUntil)
      : Number(item.nextAttemptAt || 0))
    .filter((timestamp) => timestamp > Date.now())
    .sort((left, right) => left - right)[0];
  if (nextTime) {
    queueRetryTimer = window.setTimeout(
      () => void syncQueuedActions("scheduled retry"),
      Math.min(nextTime - Date.now(), 300000),
    );
  }
}

async function postQueuedSos(item) {
  const token = sessionStorage.getItem(tokenKey);
  if (!token || !item.payload || item.action !== "SOS_ACTIVATION") {
    const error = new Error("Sign in again before synchronizing this SOS request.");
    error.status = 401;
    throw error;
  }
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 20000);
  try {
    const response = await fetch("/api/incidents/sos", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        "Idempotency-Key": item.idempotencyKey,
      },
      body: JSON.stringify(item.payload),
      signal: controller.signal,
    });
    let data = {};
    try { data = await response.json(); } catch (_) {}
    if (!response.ok) {
      const error = new Error(
        typeof data.detail === "string" ? data.detail : "The SOS request was rejected.",
      );
      error.status = response.status;
      throw error;
    }
    if (!Number.isInteger(data.id) || typeof data.reference !== "string") {
      const error = new Error("The server response could not confirm the SOS result.");
      error.status = 502;
      throw error;
    }
    return data;
  } finally {
    window.clearTimeout(timeout);
  }
}

async function syncQueuedActions(reason) {
  if (queueSyncPromise) return queueSyncPromise;
  queueSyncPromise = (async () => {
    if (!navigator.onLine) {
      setOfflineFeedback("Offline. Confirmed SOS requests remain on this device and have not been synchronized.");
      await refreshOfflineQueue();
      return;
    }
    if (currentUser?.role !== "user" || !sessionStorage.getItem(tokenKey)) {
      setOfflineFeedback("Sign in with the account that created a queued request before synchronizing.");
      await refreshOfflineQueue();
      return;
    }
    setOfflineFeedback(reason === "manual"
      ? "Checking for eligible queued SOS requests…"
      : "Synchronizing user-confirmed requests while the dashboard is open…");
    try {
      await window.ShieldOfflineQueue.open();
      const queueOwnerKey = currentUser.queue_owner_key;
      if (!queueOwnerKey) {
        setOfflineFeedback("Sign in online to verify this account before synchronizing local actions.");
        await refreshOfflineQueue();
        return;
      }
      let items = await window.ShieldOfflineQueue.list(queueOwnerKey);
      renderOfflineQueue(items);
      const readyItems = items.filter((item) => isQueueActionEligible(item));
      if (!readyItems.length) {
        setOfflineFeedback(items.some((item) => item.status === "PENDING" && item.authRequired)
          ? "Sign in again before the preserved SOS request can synchronize."
          : items.some((item) => item.status === "SYNCING")
            ? "A synchronization claim is active in another tab; it will be retried if the claim expires."
            : "No pending SOS actions are ready to synchronize.");
        scheduleQueueRetry(items);
        return;
      }
      const workerId = `tab-${Date.now()}-${Math.random().toString(36).slice(2)}`;
      const ownerId = queueOwnerKey;
      for (const item of items) {
        if (currentUser?.queue_owner_key !== ownerId || !sessionStorage.getItem(tokenKey)) break;
        if (!isQueueActionEligible(item)) continue;
        const claimed = await window.ShieldOfflineQueue.claim(
          item.id,
          ownerId,
          workerId,
          Date.now(),
          30000,
        );
        if (!claimed) continue;
        renderOfflineQueue(await window.ShieldOfflineQueue.list(ownerId));
        try {
          const result = await postQueuedSos(claimed);
          const now = Date.now();
          await window.ShieldOfflineQueue.finish(
            claimed.id,
            ownerId,
            workerId,
            {
              status: "SYNCED",
              payload: null,
              incidentReference: result.reference,
              lastSyncAt: now,
              syncedAt: now,
              nextAttemptAt: 0,
              authRequired: false,
              retryable: false,
              errorCode: null,
              errorMessage: null,
            },
          );
          markSessionVerified();
          setOfflineFeedback("SHIELD confirmed the incident. Notifications remain DEMO/SIMULATED; no emergency delivery is guaranteed.");
          await Promise.all([refreshIncidents(), refreshAssessments()]);
        } catch (error) {
          const now = Date.now();
          if (error.status === 401) {
            await window.ShieldOfflineQueue.finish(
              claimed.id,
              ownerId,
              workerId,
              {
                status: "PENDING",
                lastSyncAt: now,
                nextAttemptAt: 0,
                authRequired: true,
                retryable: false,
                errorCode: "AUTH_REQUIRED",
                errorMessage: "Sign in again to synchronize this confirmed request.",
              },
            );
            setOfflineFeedback("Sign-in expired. The queued request is preserved; sign in again to synchronize it.");
            requireSignInForQueue();
            break;
          }
          const transient = error.status === undefined ||
            [408, 425, 429].includes(error.status) ||
            error.status >= 500;
          const attempts = Number(claimed.attemptCount || 1);
          const automaticRetry = transient && attempts < 5;
          const retryDelay = Math.min(1000 * (2 ** Math.max(0, attempts - 1)), 30000);
          await window.ShieldOfflineQueue.finish(
            claimed.id,
            ownerId,
            workerId,
            {
              status: transient && automaticRetry ? "PENDING" : "FAILED",
              lastSyncAt: now,
              nextAttemptAt: automaticRetry ? now + retryDelay : 0,
              authRequired: false,
              retryable: transient,
              errorCode: error.status ? `HTTP_${error.status}` : "NETWORK_OR_TIMEOUT",
              errorMessage: transient
                ? (automaticRetry
                  ? "Temporary network/server failure. A bounded retry is scheduled with the same idempotency key."
                  : "Automatic retries are paused after repeated temporary failures. You may manually retry.")
                : error.message,
            },
          );
          setOfflineFeedback(transient
            ? "A temporary synchronization failure occurred. The same idempotency key will prevent duplicate incidents on retry."
            : "The server rejected this queued request. Review its status; it will not be retried automatically.");
        }
        items = await window.ShieldOfflineQueue.list(ownerId);
        renderOfflineQueue(items);
      }
      items = await window.ShieldOfflineQueue.list(ownerId);
      renderOfflineQueue(items);
      scheduleQueueRetry(items);
    } catch (error) {
      setOfflineStorageError(error.message);
      setOfflineFeedback("The local queue could not be read or updated. No synchronization success is claimed.");
    }
  })();
  try {
    await queueSyncPromise;
  } finally {
    queueSyncPromise = null;
  }
}

async function cancelQueuedAction(actionId) {
  if (currentUser?.role !== "user") return;
  try {
    const ownerId = currentUser.queue_owner_key;
    if (!ownerId) return;
    const item = (await window.ShieldOfflineQueue.list(ownerId))
      .find((entry) => entry.id === actionId);
    if (!item || !["PENDING", "FAILED"].includes(item.status)) return;
    const warning = item.mayHaveReachedServer
      ? "Stop local retries and remove this request from the device? This does not cancel an incident the server may already have created. Check incident history and use its separate server-side Cancel SOS action if needed."
      : "Remove this not-yet-synchronized SOS request from this device? It will not be sent.";
    if (!window.confirm(warning)) return;
    const cancelled = await window.ShieldOfflineQueue.cancel(actionId, ownerId);
    if (!cancelled) {
      setOfflineFeedback("This request is already synchronizing or has changed; no local cancellation was made.");
      return;
    }
    setOfflineFeedback(cancelled.mayHaveReachedServer
      ? "Local retries stopped. Any server incident already created remains active; check incident history and cancel it separately."
      : "Pending local SOS request cancelled. It will not be synchronized.");
    await refreshOfflineQueue();
    if (cancelled.mayHaveReachedServer && navigator.onLine && sessionStorage.getItem(tokenKey)) {
      await refreshIncidents();
    }
  } catch (error) {
    setOfflineStorageError(error.message);
  }
}

async function retryQueuedAction(actionId) {
  if (currentUser?.role !== "user") return;
  try {
    if (!currentUser.queue_owner_key) return;
    const retried = await window.ShieldOfflineQueue.retry(
      actionId,
      currentUser.queue_owner_key,
    );
    if (!retried) return;
    setOfflineFeedback("Manual retry started. The original idempotency key is reused.");
    await syncQueuedActions("manual retry");
  } catch (error) {
    setOfflineStorageError(error.message);
  }
}

document.getElementById("offline-sync-now")?.addEventListener("click", () => {
  void syncQueuedActions("manual");
});
document.getElementById("offline-sign-in")?.addEventListener("click", () => {
  switchAuthTab("login");
  dialog?.showModal();
});

function renderIncidents(incidents) {
  const history = document.getElementById("incident-history");
  const activePanel = document.getElementById("active-incident-panel");
  const sosButton = document.getElementById("open-sos-button");
  const feedback = document.getElementById("incident-feedback");
  if (!history || !activePanel || !sosButton || !feedback) return;
  const isUser = currentUser?.role === "user";
  const canViewIncidents = ["user", "authorized_responder"].includes(currentUser?.role);
  renderDashboardMetrics(incidents);
  sosButton.disabled = !isUser || !sessionStorage.getItem(tokenKey) ||
    incidents.some((incident) => incident.status === "ACTIVE");
  renderSafetyTimer();
  feedback.textContent = !currentUser
    ? "Sign in to manage your incidents."
    : isUser
      ? "Only you can see your private incident history."
      : currentUser.role === "authorized_responder"
        ? "Only incidents explicitly assigned to you are shown."
        : "Incident access is not granted to administrator accounts.";

  if (!canViewIncidents || !sessionVerified) {
    activePanel.classList.add("hidden");
    activePanel.innerHTML = "";
    if (!currentUser) {
      history.innerHTML = "<article class=\"feature-card compact-card\"><div class=\"feature-copy\"><h3>Sign in to view your history</h3><p>Your incident history is private to your account.</p></div></article>";
    } else if (currentUser.role === "administrator") {
      history.innerHTML = "<article class=\"feature-card compact-card\"><div class=\"feature-copy\"><h3>Private incident history</h3><p>Administrator accounts do not receive default access to user incidents, evidence, contacts, or assessments.</p></div></article>";
    } else {
      history.innerHTML = "<p class=\"dashboard-help\">Incident details need a verified connection. Locally queued actions remain in Offline &amp; sync.</p>";
    }
    return;
  }

  const active = incidents.find((incident) => incident.status === "ACTIVE");
  if (active) {
    activePanel.classList.remove("hidden");
    activePanel.innerHTML = `
      <div><p class="eyebrow">ACTIVE INCIDENT</p><h3>SOS ${escapeHtml(active.reference)}</h3>
      <p>Status: <strong>${escapeHtml(active.status)}</strong> · Activated ${escapeHtml(formatTime(active.activated_at))}</p>
      <p>${isUser
        ? `Notification: <strong>${escapeHtml(active.notification_status || "NO ATTEMPT RECORDED")}</strong> (DEMO/SIMULATED only)`
        : "Notification details are private to the incident owner."}</p></div>
      <div class="incident-actions">
        ${isUser ? '<button id="cancel-sos-button" class="secondary-button" type="button">Cancel SOS</button>' : ""}
        <button id="resolve-sos-button" class="secondary-button" type="button">Mark resolved</button>
      </div>`;
    document.getElementById("cancel-sos-button")?.addEventListener("click", () => {
      incidentToCancel = active.id;
      document.getElementById("cancel-reason").value = "";
      setError("cancel-error");
      cancelDialog?.showModal();
    });
    document.getElementById("resolve-sos-button")?.addEventListener("click", () => resolveIncident(active.id));
  } else {
    activePanel.classList.add("hidden");
    activePanel.innerHTML = "";
  }

  if (!incidents.length) {
    history.innerHTML = `<article class="feature-card compact-card"><div class="feature-icon blue-icon" aria-hidden="true">◷</div><div class="feature-copy"><h3>No incidents yet</h3><p>${isUser ? "Your user-confirmed incident history will appear here. SOS remains a separate manual action." : "No incidents have been explicitly assigned to this responder."}</p></div></article>`;
    return;
  }
  const visibleIncidents = filterIncidentRecords(incidents);
  if (!visibleIncidents.length) {
    history.innerHTML = "<article class=\"feature-card compact-card\"><div class=\"feature-copy\"><h3>No matching incidents</h3><p>Try a different reference or status filter.</p></div></article>";
    return;
  }
  history.innerHTML = visibleIncidents.map((incident) => {
    const linkedAssessments = getLinkedAssessments(incident.id)
      .slice()
      .sort((left, right) => Date.parse(right.assessed_at) - Date.parse(left.assessed_at));
    const latestActivity = getLatestIncidentActivity(incident);
    return `
    <article class="history-card">
      <div class="history-heading"><div><p class="eyebrow">INCIDENT REFERENCE</p><h3>${escapeHtml(incident.reference)}</h3></div><span class="status-tag">STATUS · ${escapeHtml(incident.status)}</span></div>
      <p class="history-description">${escapeHtml(incident.description || "No description provided.")}</p>
      <p class="history-meta">Created: ${escapeHtml(formatTime(incident.created_at))} · Latest activity: ${escapeHtml(latestActivity ? formatTime(latestActivity.at) : "Not recorded")}</p>
      ${isUser ? `<p class="history-meta">Location included in simulated notification: ${incident.location_included_in_simulated_notifications ? "Yes" : "No"} · Assessment: ${linkedAssessments[0] ? escapeHtml(linkedAssessments[0].level.replaceAll("_", " ")) : "No linked assessment"}</p>` : ""}
      ${incident.cancelled_at ? `<p class="history-meta">Cancelled: ${escapeHtml(formatTime(incident.cancelled_at))}</p>` : ""}
      ${incident.resolved_at ? `<p class="history-meta">Resolved: ${escapeHtml(formatTime(incident.resolved_at))}</p>` : ""}
      <button class="secondary-button incident-detail-button" type="button" data-incident-id="${escapeHtml(incident.id)}" aria-label="View timeline and details for incident ${escapeHtml(incident.reference)}">View timeline and details</button>
      <div class="incident-detail-output" id="incident-detail-${incident.id}" data-owner-view="${isUser}"></div>
    </article>`;
  }).join("");
  history.querySelectorAll(".incident-detail-button").forEach((button) => {
    button.addEventListener("click", () => showIncidentDetails(button.dataset.incidentId));
  });
}

async function refreshIncidents() {
  if (!currentUser) return;
  if (currentUser.role === "administrator") {
    incidentRecords = [];
    renderIncidents(incidentRecords);
    return;
  }
  const history = document.getElementById("incident-history");
  const metrics = document.getElementById("dashboard-metrics");
  if (history) history.setAttribute("aria-busy", "true");
  if (metrics) metrics.setAttribute("aria-busy", "true");
  history && (history.innerHTML = "<p class=\"dashboard-loading\" role=\"status\">Loading authorized incident records…</p>");
  try {
    const incidents = await api("/api/incidents");
    incidentRecords = incidents;
    renderIncidents(incidentRecords);
  } catch (error) {
    if (error.status === 401) {
      requireSignInForQueue();
      return;
    }
    if (error.status === 403) {
      incidentRecords = [];
      renderDashboardMetrics(incidentRecords);
      if (history) history.innerHTML = "<p class=\"auth-error\" role=\"alert\">This account is not permitted to view incident history.</p>";
      return;
    }
    if (history) history.innerHTML = `<p class="auth-error" role="alert">${escapeHtml(error.message)} <button id="incident-retry-load" class="secondary-button" type="button">Try again</button></p>`;
    document.getElementById("incident-retry-load")?.addEventListener("click", () => void refreshIncidents());
    const note = document.getElementById("dashboard-scope-note");
    if (note) note.textContent = `Incident data could not be refreshed: ${error.message}`;
  } finally {
    history?.removeAttribute("aria-busy");
    metrics?.setAttribute("aria-busy", "false");
  }
}

document.getElementById("incident-search")?.addEventListener("input", () => renderIncidents(incidentRecords));
document.getElementById("incident-status-filter")?.addEventListener("change", () => renderIncidents(incidentRecords));
document.getElementById("incident-sort")?.addEventListener("change", () => renderIncidents(incidentRecords));
document.getElementById("incident-refresh")?.addEventListener("click", () => void refreshIncidents());

const assessmentSignalLabels = {
  feeling_unsafe: "I feel unsafe",
  thinks_followed: "I think someone is following me",
  unwanted_repeated_contact: "Unwanted repeated contact",
  unusual_situation: "An unusual situation",
  journey_changed: "My journey changed unexpectedly",
  gps_movement: "GPS movement (ignored for classification)",
  explicit_sos: "Explicit SOS activation",
};

function renderAssessments(current, history, isUser) {
  const fieldset = document.getElementById("assessment-signals");
  const submitButton = document.getElementById("submit-assessment-button");
  const result = document.getElementById("assessment-result");
  const historyList = document.getElementById("assessment-history");
  if (!fieldset || !submitButton || !result || !historyList) return;
  fieldset.disabled = !isUser;
  submitButton.disabled = !isUser;
  if (!isUser) {
    result.innerHTML = "<p>Assessment history is private and available to user accounts only.</p>";
    historyList.innerHTML = "";
    return;
  }
  if (current) {
    const reported = current.signals_considered
      .filter((signal) => signal.reported)
      .map((signal) => `<li>${escapeHtml(assessmentSignalLabels[signal.signal] || signal.signal)}${signal.used_for_classification ? "" : " — not used to classify"}</li>`)
      .join("");
    result.innerHTML = `
      <div class="assessment-level assessment-${escapeHtml(current.level.toLowerCase())}">
        <p class="eyebrow">CURRENT ASSESSMENT</p><h3>${escapeHtml(current.level.replaceAll("_", " "))}</h3>
      </div>
      <p><strong>Why:</strong> ${escapeHtml(current.explanation)}</p>
      <p><strong>Suggested next step:</strong> ${escapeHtml(current.recommended_action)}</p>
      <p class="assessment-meta">Assessed ${escapeHtml(formatTime(current.assessed_at))} · Method ${escapeHtml(current.method_version)}</p>
      <details class="assessment-signals"><summary>Signals considered</summary><ul>${reported || "<li>No concerns reported; GPS movement alone is not used.</li>"}</ul></details>`;
  } else {
    result.innerHTML = "<p>No assessment submitted yet. Your selections are evaluated only after you submit.</p>";
  }
  if (!history.length) {
    historyList.innerHTML = "<p class=\"assessment-meta\">No saved assessment history.</p>";
    return;
  }
  historyList.innerHTML = history.map((entry) => `
    <article class="assessment-history-item">
      <div><strong>${escapeHtml(entry.level.replaceAll("_", " "))}</strong><span>${escapeHtml(formatTime(entry.assessed_at))}</span></div>
      <p>${escapeHtml(entry.explanation)}</p>
      <p><strong>Reported concerns:</strong> ${escapeHtml(entry.signals_considered
        .filter((signal) => signal.reported)
        .map((signal) => `${assessmentSignalLabels[signal.signal] || signal.signal}${signal.used_for_classification ? "" : " (not used for classification)"}`)
        .join(", ") || "None")}</p>
      <small>Method ${escapeHtml(entry.method_version)}</small>
    </article>`).join("");
}

async function refreshAssessments() {
  if (!currentUser) return;
  if (currentUser.role !== "user") {
    assessmentHistory = [];
    renderAssessments(null, [], false);
    renderDashboardMetrics();
    renderIncidents(incidentRecords);
    return;
  }
  try {
    const [current, history] = await Promise.all([
      api("/api/assessment/current"),
      api("/api/assessment/history?limit=100"),
    ]);
    assessmentHistory = history;
    renderAssessments(current, history, true);
    renderDashboardMetrics();
    renderIncidents(incidentRecords);
  } catch (error) {
    if (error.status === 401) {
      requireSignInForQueue();
      return;
    }
    setError("assessment-error", error.message);
  }
}

document.getElementById("submit-assessment-button")?.addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  setError("assessment-error");
  const payload = {
    feeling_unsafe: document.getElementById("signal-feeling-unsafe").checked,
    thinks_followed: document.getElementById("signal-followed").checked,
    unwanted_repeated_contact: document.getElementById("signal-repeated-contact").checked,
    unusual_situation: document.getElementById("signal-unusual").checked,
    journey_changed: document.getElementById("signal-journey").checked,
  };
  try {
    const current = await api("/api/assessment/evaluate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const history = await api("/api/assessment/history?limit=100");
    assessmentHistory = history;
    renderAssessments(current, history, true);
    renderDashboardMetrics();
    renderIncidents(incidentRecords);
  } catch (error) {
    setError("assessment-error", error.message);
  } finally {
    button.disabled = currentUser?.role !== "user";
  }
});

document.getElementById("open-sos-button")?.addEventListener("click", () => {
  selectedLocation = null;
  document.getElementById("sos-description").value = "";
  document.getElementById("include-location-notifications").checked = false;
  document.getElementById("include-location-notifications").disabled = true;
  document.getElementById("location-status").textContent = "Location will not be shared.";
  document.getElementById("share-location-button").classList.remove("hidden");
  document.getElementById("clear-location-button").classList.add("hidden");
  setError("sos-error");
  sosDialog?.showModal();
});
document.getElementById("sos-close")?.addEventListener("click", () => sosDialog?.close());
document.getElementById("cancel-close")?.addEventListener("click", () => cancelDialog?.close());

document.getElementById("share-location-button")?.addEventListener("click", () => {
  const status = document.getElementById("location-status");
  const requestButton = document.getElementById("share-location-button");
  if (!navigator.geolocation) {
    status.textContent = "Location is unavailable in this browser. You can continue without sharing it.";
    return;
  }
  requestButton.disabled = true;
  status.textContent = "Waiting for your one-time browser permission and location…";
  navigator.geolocation.getCurrentPosition(
    (position) => {
      const latitude = position.coords.latitude;
      const longitude = position.coords.longitude;
      if (!Number.isFinite(latitude) || !Number.isFinite(longitude) ||
          latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180) {
        selectedLocation = null;
        status.textContent = "The browser returned invalid coordinates. You can continue without sharing location.";
        document.getElementById("include-location-notifications").checked = false;
        document.getElementById("include-location-notifications").disabled = true;
        requestButton.disabled = false;
        return;
      }
      selectedLocation = { latitude, longitude };
      status.textContent = "Location permission granted. Coordinates will be included in this incident only.";
      document.getElementById("share-location-button").classList.add("hidden");
      document.getElementById("clear-location-button").classList.remove("hidden");
      document.getElementById("include-location-notifications").disabled = false;
      requestButton.disabled = false;
    },
    (error) => {
      selectedLocation = null;
      const messages = {
        1: "Location permission was denied. You can continue without sharing location.",
        2: "Your location is unavailable. You can continue without sharing it.",
        3: "Location request timed out. You can continue without sharing it.",
      };
      status.textContent = messages[error.code] || "Location could not be obtained. You can continue without sharing it.";
      document.getElementById("include-location-notifications").checked = false;
      document.getElementById("include-location-notifications").disabled = true;
      requestButton.disabled = false;
    },
    { enableHighAccuracy: false, timeout: 10000, maximumAge: 0 },
  );
});
document.getElementById("clear-location-button")?.addEventListener("click", () => {
  selectedLocation = null;
  document.getElementById("location-status").textContent = "Location removed. It will not be shared.";
  document.getElementById("include-location-notifications").checked = false;
  document.getElementById("include-location-notifications").disabled = true;
  document.getElementById("share-location-button").classList.remove("hidden");
  document.getElementById("clear-location-button").classList.add("hidden");
});

document.getElementById("confirm-sos-button")?.addEventListener("click", async (event) => {
  const button = event.currentTarget;
  if (currentUser?.role !== "user") {
    setError("sos-error", "Sign in as a normal user before confirming SOS.");
    return;
  }
  if (!currentUser.queue_owner_key) {
    setError("sos-error", "Sign in online to verify this account before creating a queued request.");
    return;
  }
  button.disabled = true;
  setError("sos-error");
  const payload = {
    description: document.getElementById("sos-description").value.trim() || null,
    share_location: Boolean(selectedLocation),
    include_location_in_notifications: Boolean(
      selectedLocation && document.getElementById("include-location-notifications").checked
    ),
    ...(selectedLocation || {}),
  };
  let idempotencyKey;
  try {
    idempotencyKey = makeIdempotencyKey();
    const queuedAction = {
      id: idempotencyKey,
      idempotencyKey,
      action: "SOS_ACTIVATION",
      ownerId: currentUser.queue_owner_key,
      payload,
      createdAt: Date.now(),
      status: "PENDING",
      attemptCount: 0,
      nextAttemptAt: 0,
      mayHaveReachedServer: false,
      authRequired: false,
      retryable: true,
    };
    try {
      await window.ShieldOfflineQueue.enqueue(queuedAction);
    } catch (storageError) {
      setOfflineStorageError(storageError.message);
      setError(
        "sos-error",
        "Private offline storage is unavailable. The request was not sent or queued; restore storage access and try again.",
      );
      return;
    }

    sosDialog?.close();
    selectedLocation = null;
    await refreshOfflineQueue();
    if (navigator.onLine && sessionStorage.getItem(tokenKey)) {
      await syncQueuedActions("confirmed SOS");
    } else {
      setOfflineFeedback("Confirmed SOS request is saved on this device and is pending synchronization. It has not yet been confirmed by the server.");
    }
    await refreshOfflineQueue();
  } catch (error) {
    setError("sos-error", error.message);
  } finally {
    button.disabled = false;
  }
});

document.getElementById("confirm-cancel-button")?.addEventListener("click", async (event) => {
  const button = event.currentTarget;
  if (!incidentToCancel) return;
  button.disabled = true;
  setError("cancel-error");
  try {
    await api(`/api/incidents/${incidentToCancel}/cancel`, {
      method: "POST",
      body: JSON.stringify({ reason: document.getElementById("cancel-reason").value.trim() || null }),
    });
    cancelDialog?.close();
    incidentToCancel = null;
    await refreshIncidents();
  } catch (error) {
    setError("cancel-error", error.message);
  } finally {
    button.disabled = false;
  }
});

async function resolveIncident(incidentId) {
  const incident = incidentRecords.find((item) => item.id === Number(incidentId));
  if (!incident || !window.confirm(`Mark incident ${incident.reference} as resolved?`)) return;
  try {
    await api(`/api/incidents/${incidentId}/resolve`, { method: "POST", body: "{}" });
    await refreshIncidents();
  } catch (error) {
    const feedback = document.getElementById("incident-feedback");
    if (feedback) feedback.textContent = error.message;
  }
}

async function showIncidentDetails(incidentId) {
  const output = document.getElementById(`incident-detail-${incidentId}`);
  if (!output) return;
  output.setAttribute("aria-busy", "true");
  output.textContent = "Loading incident details…";
  try {
    const incident = await api(`/api/incidents/${incidentId}`);
    const ownerView = output.dataset.ownerView === "true";
    const attempts = ownerView
      ? await api(`/api/incidents/${incidentId}/communications`)
      : [];
    const linkedAssessments = ownerView
      ? getLinkedAssessments(incident.id)
      : [];
    const timeline = renderIncidentTimeline(incident, attempts, linkedAssessments, ownerView);
    let markup = `
      <section class="incident-detail-summary">
        <h4>Incident details</h4>
        <p><strong>Reference:</strong> ${escapeHtml(incident.reference)} · <strong>Status:</strong> ${escapeHtml(incident.status)}</p>
        <p><strong>Created:</strong> ${escapeHtml(formatTime(incident.created_at))}</p>
        <p><strong>Description:</strong> ${escapeHtml(incident.description || "No description provided.")}</p>
        ${ownerView ? `<p>Location shared with incident: ${incident.location_shared ? "Yes" : "No"} · Included in a simulated notification: ${incident.location_included_in_simulated_notifications ? "Yes" : "No"}. Coordinates are not displayed.</p>` : ""}
      </section>
      ${ownerView ? `<div class="incident-report-action"><button class="secondary-button incident-report-download" type="button" data-incident-id="${incidentId}">Download incident report (PDF)</button></div>` : ""}
      ${timeline}`;
    if (ownerView) {
      markup += `<section class="communication-history"><h4>Communication history <span>DEMO/SIMULATED ONLY</span></h4>`;
      markup += attempts.length
        ? attempts.map((attempt) => {
          const retryCount = attempts.filter((candidate) =>
            candidate.retry_of_id === attempt.notification_id
          ).length;
          return `
          <article class="communication-attempt">
            <div><strong>${escapeHtml(attempt.contact_name || "No saved contact")}</strong><span>DEMO/SIMULATED · ${escapeHtml(attempt.channel)} · ${escapeHtml(attempt.status)}</span></div>
            <p>${escapeHtml(formatTime(attempt.attempted_at))} · Location ${attempt.location_included ? "included in simulation" : "not included"}</p>
            <p>Retry attempts recorded: ${retryCount}</p>
            <small>${escapeHtml(attempt.diagnostic_message || "No diagnostic message.")} This is not a delivery receipt.</small>
            ${attempt.can_retry ? `<button class="secondary-button retry-notification-button" type="button" data-notification-id="${attempt.notification_id}">Retry simulation</button>` : ""}
          </article>`;
        }).join("")
        : "<p>No communication attempts recorded.</p>";
      markup += "</section>";
      markup += `
        <section class="assessment-detail-history">
          <h4>Assessment history <span>ADVISORY · RULE-BASED</span></h4>
          <p>Assessments reflect user-reported concerns. They are not proof of danger or a validated prediction of threat probability. Movement or proximity is not proof of danger.</p>
          ${linkedAssessments.length
            ? `<ol>${linkedAssessments.map((assessment) => {
              const concerns = assessment.signals_considered
                .filter((signal) => signal.reported)
                .map((signal) => `${assessmentSignalLabels[signal.signal] || signal.signal}${signal.used_for_classification ? "" : " (not used for classification)"}`);
              return `<li><strong>${escapeHtml(assessment.level.replaceAll("_", " "))}</strong><span>${escapeHtml(formatTime(assessment.assessed_at))} · ${escapeHtml(assessment.method_version)}</span><p>${escapeHtml(concerns.join(", ") || "No concerns reported.")}</p></li>`;
            }).join("")}</ol>`
            : "<p>No assessment is associated with this incident.</p>"}
        </section>`;
      markup += `
        <section class="evidence-vault" aria-label="Private evidence vault">
          <h4>Evidence vault <span>OWNER ONLY</span></h4>
          <p>Supported formats: JPEG, PNG, MP4, PDF. A matching SHA-256 checksum does not prove authenticity.</p>
          <form id="evidence-upload-form-${incidentId}" class="evidence-upload-form">
            <label>Choose an evidence file
              <input id="evidence-file-${incidentId}" type="file" accept=".jpg,.jpeg,.png,.mp4,.pdf,image/jpeg,image/png,video/mp4,application/pdf" required>
            </label>
            <p id="evidence-feedback-${incidentId}" class="evidence-feedback" role="status" aria-live="polite"></p>
            <button class="secondary-button" type="submit">Upload evidence</button>
          </form>
          <div id="evidence-list-${incidentId}" class="evidence-list" aria-live="polite">Loading evidence…</div>
        </section>`;
    } else {
      markup += "<p class=\"dashboard-help\">Communication history, evidence, contacts, and assessment history are private to the incident owner.</p>";
    }
    output.innerHTML = markup;
    output.querySelectorAll(".incident-report-download").forEach((button) => {
      button.addEventListener("click", () => {
        void downloadIncidentReport(incidentId, button);
      });
    });
    output.querySelectorAll(".retry-notification-button").forEach((button) => {
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          await api(`/api/incidents/${incidentId}/notifications/${button.dataset.notificationId}/retry`, {
            method: "POST",
            body: "{}",
          });
          await refreshIncidents();
          await showIncidentDetails(incidentId);
        } catch (error) {
          button.disabled = false;
          const errorMessage = document.createElement("p");
          errorMessage.className = "auth-error";
          errorMessage.textContent = error.message;
          button.after(errorMessage);
        }
      });
    });
    if (output.dataset.ownerView === "true") {
      setupEvidenceUpload(incidentId);
      await refreshEvidenceList(incidentId);
    }
  } catch (error) {
    output.innerHTML = `<p class="auth-error" role="alert">${escapeHtml(error.message)}</p>`;
  } finally {
    output.removeAttribute("aria-busy");
  }
}

async function downloadIncidentReport(incidentId, button) {
  button.disabled = true;
  try {
    const token = sessionStorage.getItem(tokenKey);
    const response = await fetch(`/api/incidents/${incidentId}/report`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!response.ok) {
      let data = {};
      try { data = await response.json(); } catch (_) {}
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "The incident report could not be generated.",
      );
    }
    const objectUrl = URL.createObjectURL(await response.blob());
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = "SHIELD-Incident-Report.pdf";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  } catch (error) {
    const message = document.createElement("p");
    message.className = "auth-error";
    message.setAttribute("role", "alert");
    message.textContent = error.message;
    button.after(message);
  } finally {
    button.disabled = false;
  }
}

function renderIncidentTimeline(incident, attempts, assessments, ownerView) {
  const entries = (incident.events || [])
    .filter((event) =>
      !ownerView || !event.event_type.startsWith("NOTIFICATION_")
    )
    .map((event) => ({
      at: event.created_at,
      label: event.event_type.replaceAll("_", " "),
      detail: event.detail,
    }));

  if (ownerView) {
    attempts.forEach((attempt) => {
      const retries = attempts.filter((candidate) =>
        candidate.retry_of_id === attempt.notification_id
      ).length;
      entries.push({
        at: attempt.attempted_at,
        label: attempt.retry_of_id
          ? "Simulated notification retry"
          : "Simulated notification attempt",
        detail: `${attempt.status} · ${attempt.location_included ? "Consented location included" : "Location not included"} · ${retries} retry attempt${retries === 1 ? "" : "s"} recorded · No delivery confirmed.`,
      });
    });
    assessments.forEach((assessment) => {
      const concerns = assessment.signals_considered
        .filter((signal) => signal.reported)
        .map((signal) => `${assessmentSignalLabels[signal.signal] || signal.signal}${signal.used_for_classification ? "" : " (not used for classification)"}`);
      entries.push({
        at: assessment.assessed_at,
        label: `Assessment · ${assessment.level.replaceAll("_", " ")}`,
        detail: `${concerns.length ? `Reported: ${concerns.join(", ")}. ` : "No concerns reported. "}${assessment.method_version}; advisory only.`,
      });
    });
  }

  entries.sort((left, right) => Date.parse(left.at) - Date.parse(right.at));
  if (!entries.length) {
    return `<section class="incident-timeline"><h4>Incident timeline</h4><p>No timeline events have been recorded.</p></section>`;
  }
  return `
    <section class="incident-timeline">
      <h4>Incident timeline</h4>
      <ol>${entries.map((entry) => `
        <li>
          <strong>${escapeHtml(entry.label)}</strong>
          <span>${escapeHtml(formatTime(entry.at))}</span>
          ${entry.detail ? `<p>${escapeHtml(entry.detail)}</p>` : ""}
        </li>`).join("")}
      </ol>
    </section>`;
}

function formatFileSize(size) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

async function refreshEvidenceList(incidentId) {
  const list = document.getElementById(`evidence-list-${incidentId}`);
  if (!list) return;
  list.setAttribute("aria-busy", "true");
  try {
    const records = await api(`/api/incidents/${incidentId}/evidence`);
    if (!records.length) {
      list.innerHTML = "<p>No evidence uploaded for this incident.</p>";
      return;
    }
    list.innerHTML = records.map((record) => `
      <article class="evidence-record">
        <div class="evidence-record-heading">
          <div><strong>${escapeHtml(record.filename)}</strong><span>${escapeHtml(record.file_type)} · ${formatFileSize(record.file_size)} · Uploaded ${escapeHtml(formatTime(record.uploaded_at))}</span></div>
          <span class="evidence-status evidence-status-${escapeHtml(record.status.toLowerCase())}">${escapeHtml(record.status)}</span>
        </div>
        <p class="evidence-checksum">SHA-256 <code>${escapeHtml(record.sha256_hash)}</code></p>
        <p class="evidence-verified">${record.integrity_verified_at ? `Last checked ${escapeHtml(formatTime(record.integrity_verified_at))}` : "Integrity has not been checked."}</p>
        <div class="evidence-actions">
          <button class="secondary-button verify-evidence-button" type="button" data-evidence-id="${record.id}">Verify integrity</button>
          <button class="secondary-button download-evidence-button" type="button" data-evidence-id="${record.id}">Download</button>
        </div>
      </article>`).join("");
    list.querySelectorAll(".verify-evidence-button").forEach((button) => {
      button.addEventListener("click", async () => {
        const feedback = document.getElementById(`evidence-feedback-${incidentId}`);
        button.disabled = true;
        if (feedback) feedback.textContent = "Recalculating SHA-256 from the stored file…";
        try {
          const result = await api(`/api/evidence/${button.dataset.evidenceId}/verify`, {
            method: "POST",
            body: "{}",
          });
          if (feedback) {
            feedback.textContent = `Integrity result: ${result.status}. A matching hash does not prove authenticity.`;
          }
          await refreshEvidenceList(incidentId);
        } catch (error) {
          if (feedback) feedback.textContent = error.message;
        } finally {
          if (button.isConnected) button.disabled = false;
        }
      });
    });
    list.querySelectorAll(".download-evidence-button").forEach((button) => {
      button.addEventListener("click", async () => {
        const feedback = document.getElementById(`evidence-feedback-${incidentId}`);
        button.disabled = true;
        if (feedback) feedback.textContent = "Preparing secure download…";
        try {
          const record = records.find((item) => item.id === Number(button.dataset.evidenceId));
          if (!record) throw new Error("Evidence record is unavailable.");
          await downloadEvidence(record);
          if (feedback) feedback.textContent = "Download started.";
        } catch (error) {
          if (feedback) feedback.textContent = error.message;
        } finally {
          if (button.isConnected) button.disabled = false;
        }
      });
    });
  } catch (error) {
    list.innerHTML = `<p class="auth-error">${escapeHtml(error.message)}</p>`;
  } finally {
    list.removeAttribute("aria-busy");
  }
}

function setupEvidenceUpload(incidentId) {
  const form = document.getElementById(`evidence-upload-form-${incidentId}`);
  if (!form) return;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const fileInput = document.getElementById(`evidence-file-${incidentId}`);
    const feedback = document.getElementById(`evidence-feedback-${incidentId}`);
    const button = form.querySelector('button[type="submit"]');
    const file = fileInput.files?.[0];
    if (!file) {
      if (feedback) feedback.textContent = "Select a file to upload.";
      return;
    }
    button.disabled = true;
    if (feedback) feedback.textContent = "Uploading and calculating the initial SHA-256 checksum…";
    const body = new FormData();
    body.append("file", file, file.name);
    try {
      const record = await uploadApi(`/api/incidents/${incidentId}/evidence`, body);
      fileInput.value = "";
      if (feedback) {
        feedback.textContent = `${record.filename} uploaded. Verify integrity to compare its stored bytes with the original checksum.`;
      }
      await refreshEvidenceList(incidentId);
    } catch (error) {
      if (feedback) feedback.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
}

async function downloadEvidence(record) {
  const token = sessionStorage.getItem(tokenKey);
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  const response = await fetch(`/api/evidence/${record.id}/download`, { headers });
  if (!response.ok) {
    let data = {};
    try { data = await response.json(); } catch (_) {}
    throw new Error(typeof data.detail === "string" ? data.detail : "Evidence download failed.");
  }
  const objectUrl = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = record.filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

function renderContacts(contacts, isUser) {
  const list = document.getElementById("contact-list");
  const form = document.getElementById("contact-form");
  if (!list || !form) return;
  form.querySelectorAll("input, select, button").forEach((control) => {
    control.disabled = !isUser;
  });
  if (!isUser) {
    list.innerHTML = "<p>Sign in as a user to manage private contacts. Responders and administrators cannot access this list.</p>";
    return;
  }
  if (!contacts.length) {
    list.innerHTML = "<p>No authorized contacts saved. SOS remains available and can be activated without contacts.</p>";
    return;
  }
  const verifiedContacts = contacts.filter((contact) => contact.is_verified === true);
  const unverifiedContacts = contacts.filter((contact) => contact.is_verified !== true);
  const renderGroup = (title, items, verified) => items.length
    ? `<section class="contact-group"><h3>${title} (${items.length})</h3>${items.map((contact) => `
      <article class="contact-item">
        <div class="contact-details">
          <strong>${escapeHtml(contact.display_name)}</strong>
          <span>${escapeHtml(contact.relationship_label || "Relationship not specified")} · ${escapeHtml(contact.channel)}</span>
          <small>${escapeHtml(contact.contact_reference)}</small>
          <span class="contact-verification-status ${verified ? "contact-verified" : "contact-unverified"}">${verified ? "Verified in SHIELD simulator" : "Unverified"}</span>
          ${verified ? "<small>Simulator workflow only; no real email or SMS verification occurred.</small>" : `
            <div class="contact-verification-panel">
              <button class="secondary-button start-contact-verification" type="button" data-contact-id="${contact.id}">Start simulated verification</button>
              <div id="contact-verification-panel-${contact.id}" class="contact-verification-code hidden">
                <p id="contact-verification-code-${contact.id}" class="verification-demo-code" role="status"></p>
                <form class="contact-verification-form" data-contact-id="${contact.id}">
                  <label for="contact-verification-input-${contact.id}">Enter the 6-digit demo code
                    <input id="contact-verification-input-${contact.id}" name="code" type="text" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" required>
                  </label>
                  <button class="secondary-button" type="submit">Verify in simulator</button>
                </form>
              </div>
            </div>`}
        </div>
        <div class="contact-actions">
          <button class="secondary-button edit-contact-button" type="button" data-contact-id="${contact.id}">Edit</button>
          <button class="secondary-button delete-contact-button" type="button" data-contact-id="${contact.id}">Remove</button>
        </div>
      </article>`).join("")}</section>`
    : "";
  list.innerHTML = `${renderGroup("Verified contacts", verifiedContacts, true)}${renderGroup("Unverified contacts", unverifiedContacts, false)}`;
  list.querySelectorAll(".start-contact-verification").forEach((button) => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      const contactId = button.dataset.contactId;
      const panel = document.getElementById(`contact-verification-panel-${contactId}`);
      const output = document.getElementById(`contact-verification-code-${contactId}`);
      try {
        const result = await api(`/api/contacts/${contactId}/verification`, {
          method: "POST",
          body: "{}",
        });
        output.textContent = `${result.message} Demo code: ${result.verification_code}. Expires ${formatTime(result.expires_at)}.`;
        panel.classList.remove("hidden");
        document.getElementById(`contact-verification-input-${contactId}`).focus();
      } catch (error) {
        output.textContent = error.message;
        panel.classList.remove("hidden");
        button.disabled = false;
      }
    });
  });
  list.querySelectorAll(".contact-verification-form").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const contactId = form.dataset.contactId;
      const input = form.elements.namedItem("code");
      const output = document.getElementById(`contact-verification-code-${contactId}`);
      const verifyButton = form.querySelector('button[type="submit"]');
      verifyButton.disabled = true;
      try {
        const contact = await api(`/api/contacts/${contactId}/verify`, {
          method: "POST",
          body: JSON.stringify({ code: input.value.trim() }),
        });
        if (contact.is_verified) {
          await refreshContacts();
        }
      } catch (error) {
        output.textContent = error.message;
        verifyButton.disabled = false;
      }
    });
  });
  list.querySelectorAll(".edit-contact-button").forEach((button) => {
    button.addEventListener("click", () => {
      const contact = contacts.find((item) => item.id === Number(button.dataset.contactId));
      if (!contact) return;
      editingContactId = contact.id;
      document.getElementById("contact-name").value = contact.display_name;
      document.getElementById("contact-relationship").value = contact.relationship_label || "";
      document.getElementById("contact-channel").value = contact.channel;
      updateContactDestinationInput();
      document.getElementById("contact-destination").value = contact.contact_reference;
      document.getElementById("contact-submit").textContent = "Save changes";
      document.getElementById("contact-edit-cancel").classList.remove("hidden");
      setError("contact-error");
    });
  });
  list.querySelectorAll(".delete-contact-button").forEach((button) => {
    button.addEventListener("click", async () => {
      const contact = contacts.find((item) => item.id === Number(button.dataset.contactId));
      if (!contact || !window.confirm(`Remove ${contact.display_name} from your authorized contacts?`)) return;
      button.disabled = true;
      try {
        await api(`/api/contacts/${contact.id}`, { method: "DELETE" });
        if (editingContactId === contact.id) resetContactForm();
        await refreshContacts();
      } catch (error) {
        setError("contact-error", error.message);
        button.disabled = false;
      }
    });
  });
}

async function refreshContacts() {
  if (!currentUser) {
    renderContacts([], false);
    return;
  }
  if (currentUser.role !== "user") {
    renderContacts([], false);
    return;
  }
  const list = document.getElementById("contact-list");
  if (list) list.setAttribute("aria-busy", "true");
  try {
    renderContacts(await api("/api/contacts"), true);
  } catch (error) {
    if (list) list.innerHTML = `<p class="auth-error">${escapeHtml(error.message)}</p>`;
  } finally {
    list?.removeAttribute("aria-busy");
  }
}

function updateContactDestinationInput() {
  const channel = document.getElementById("contact-channel").value;
  const input = document.getElementById("contact-destination");
  const label = document.getElementById("contact-destination-label");
  const email = channel === "EMAIL";
  input.type = email ? "email" : "tel";
  input.placeholder = email ? "contact@example.com" : "+14155550123";
  label.firstChild.textContent = email ? "Email address" : "Phone number";
}

function resetContactForm() {
  editingContactId = null;
  document.getElementById("contact-form").reset();
  document.getElementById("contact-submit").textContent = "Add contact";
  document.getElementById("contact-edit-cancel").classList.add("hidden");
  updateContactDestinationInput();
  setError("contact-error");
}

document.getElementById("contact-channel")?.addEventListener("change", updateContactDestinationInput);
document.getElementById("contact-edit-cancel")?.addEventListener("click", resetContactForm);
document.getElementById("contact-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (currentUser?.role !== "user") return;
  const button = document.getElementById("contact-submit");
  button.disabled = true;
  setError("contact-error");
  const payload = {
    display_name: document.getElementById("contact-name").value.trim(),
    relationship_label: document.getElementById("contact-relationship").value.trim() || null,
    channel: document.getElementById("contact-channel").value,
    contact_reference: document.getElementById("contact-destination").value.trim(),
  };
  try {
    if (editingContactId) {
      await api(`/api/contacts/${editingContactId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
    } else {
      await api("/api/contacts", { method: "POST", body: JSON.stringify(payload) });
    }
    resetContactForm();
    await refreshContacts();
  } catch (error) {
    setError("contact-error", error.message);
  } finally {
    button.disabled = false;
  }
});

updateContactDestinationInput();

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch((error) => {
      console.error("Service worker registration failed.", error);
    });
  });
}
