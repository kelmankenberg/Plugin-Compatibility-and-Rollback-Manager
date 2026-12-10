const test = require("node:test");
const assert = require("node:assert/strict");
const { textAction, escapeAction } = require("../HelpNavigation.js");

test("question mark opens and closes help; Escape returns to the list", () => {
  assert.equal(textAction(false, false, "?"), "showHelp");
  assert.equal(textAction(true, false, "?"), "closeHelp");
  assert.equal(escapeAction(true, false), "closeHelp");
  assert.equal(escapeAction(false, false), "close");
});

test("help prevents plugin actions and cannot bypass a pending confirmation", () => {
  for (const key of ["c", "s", "r", "g", "y", "n"]) {
    assert.equal(textAction(true, false, key), "");
  }
  assert.equal(textAction(false, true, "?"), "");
  assert.equal(textAction(false, true, "s"), "");
  assert.equal(textAction(false, true, "g"), "");
  assert.equal(textAction(false, false, "g"), "showSettings");
  assert.equal(textAction(false, true, "y"), "confirmRestore");
  assert.equal(textAction(false, true, "n"), "cancelRestore");
  assert.equal(escapeAction(false, true), "cancelRestore");
});

test("delete requires the same confirmation flow as restore", () => {
  assert.equal(textAction(false, false, "d"), "delete");
  assert.equal(textAction(false, true, "d"), "");
  assert.equal(textAction(false, true, "y"), "confirmRestore");
  assert.equal(escapeAction(false, true), "cancelRestore");
});
