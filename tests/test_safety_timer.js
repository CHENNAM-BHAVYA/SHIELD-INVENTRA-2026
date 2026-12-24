const test = require("node:test");
const assert = require("node:assert/strict");
const timer = require("../app/static/safety-timer.js");

const ownerId = "123e4567-e89b-42d3-a456-426614174000";

test("creates a valid account-scoped timer without an SOS action", () => {
  const state = timer.create(ownerId, 15, "Walk home", 1_000);

  assert.equal(state.status, "running");
  assert.equal(state.endsAt, 901_000);
  assert.equal(timer.remaining(state, 31_000), 870_000);
  assert.equal(timer.isValid(state, ownerId), true);
  assert.equal(Object.hasOwn(state, "sos"), false);
});

test("pause and resume preserve remaining time", () => {
  const state = timer.create(ownerId, 15, "", 1_000);
  const paused = timer.pause(state, 91_000);
  const resumed = timer.resume(paused, 300_000);

  assert.equal(paused.status, "paused");
  assert.equal(paused.remainingMs, 810_000);
  assert.equal(resumed.status, "running");
  assert.equal(resumed.endsAt, 1_110_000);
});

test("expiry only changes timer state and never activates SOS", () => {
  const state = timer.create(ownerId, 5, "", 1_000);
  const expired = timer.refresh(state, 301_000);

  assert.equal(expired.status, "expired");
  assert.equal(timer.remaining(expired, 400_000), 0);
  assert.equal(Object.hasOwn(expired, "sos"), false);
});

test("rejects malformed or out-of-range timer data", () => {
  assert.throws(() => timer.create(ownerId, 1, ""), TypeError);
  assert.throws(() => timer.create("not-an-owner", 15, ""), TypeError);
  assert.equal(timer.isValid({ ...timer.create(ownerId, 15, ""), ownerId: "other" }, ownerId), false);
});
