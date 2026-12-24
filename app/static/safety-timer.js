(function (root) {
  const MIN_DURATION_MINUTES = 5;
  const MAX_DURATION_MINUTES = 120;
  const VALID_OWNER_KEY = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

  function create(ownerId, durationMinutes, description, now = Date.now()) {
    if (!VALID_OWNER_KEY.test(ownerId) ||
        !Number.isInteger(durationMinutes) ||
        durationMinutes < MIN_DURATION_MINUTES ||
        durationMinutes > MAX_DURATION_MINUTES ||
        !Number.isFinite(now) ||
        typeof description !== "string" ||
        description.length > 200) {
      throw new TypeError("Invalid safety check-in details.");
    }
    const durationMs = durationMinutes * 60_000;
    return {
      version: 1,
      ownerId,
      status: "running",
      durationMs,
      remainingMs: durationMs,
      startedAt: now,
      endsAt: now + durationMs,
      description,
    };
  }

  function isValid(state, ownerId) {
    return Boolean(
      state &&
      state.version === 1 &&
      state.ownerId === ownerId &&
      VALID_OWNER_KEY.test(state.ownerId) &&
      ["running", "paused", "expired", "completed", "cancelled"].includes(state.status) &&
      Number.isFinite(state.durationMs) &&
      state.durationMs >= MIN_DURATION_MINUTES * 60_000 &&
      state.durationMs <= MAX_DURATION_MINUTES * 60_000 &&
      Number.isFinite(state.remainingMs) &&
      state.remainingMs >= 0 &&
      state.remainingMs <= state.durationMs &&
      Number.isFinite(state.startedAt) &&
      (state.endsAt === null || Number.isFinite(state.endsAt)) &&
      typeof state.description === "string" &&
      state.description.length <= 200
    );
  }

  function remaining(state, now = Date.now()) {
    if (!state || state.status === "expired") return 0;
    if (state.status === "paused") return state.remainingMs;
    return Math.max(0, state.endsAt - now);
  }

  function refresh(state, now = Date.now()) {
    if (state.status === "running" && state.endsAt <= now) {
      return { ...state, status: "expired", remainingMs: 0, endsAt: null };
    }
    return state;
  }

  function pause(state, now = Date.now()) {
    const updated = refresh(state, now);
    if (updated.status !== "running") return updated;
    const remainingMs = remaining(updated, now);
    return remainingMs === 0
      ? { ...updated, status: "expired", remainingMs: 0, endsAt: null }
      : { ...updated, status: "paused", remainingMs, endsAt: null };
  }

  function resume(state, now = Date.now()) {
    if (state.status !== "paused") return refresh(state, now);
    if (state.remainingMs <= 0) {
      return { ...state, status: "expired", remainingMs: 0, endsAt: null };
    }
    return {
      ...state,
      status: "running",
      endsAt: now + state.remainingMs,
    };
  }

  const api = Object.freeze({ create, isValid, remaining, refresh, pause, resume });
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.ShieldSafetyTimer = api;
})(typeof window !== "undefined" ? window : globalThis);
