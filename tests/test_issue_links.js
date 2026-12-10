const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { manifestVersion, issueUrl } = require("../IssueLinks.js");

const root = path.join(__dirname, "..");
const version = manifestVersion(fs.readFileSync(path.join(root, "manifest.json"), "utf8"));

for (const [kind, file, heading] of [
  ["bug", "bug_report.md", "What happened?"],
  ["feature", "feature_request.md", "What problem would this solve?"],
]) {
  test(`${kind} report contains the actual version and selected template`, () => {
    const template = fs.readFileSync(path.join(root, ".github", "ISSUE_TEMPLATE", file), "utf8");
    const url = new URL(issueUrl(kind, version, template));
    assert.equal(url.origin, "https://github.com");
    assert.equal(url.searchParams.get("template"), file);
    const body = url.searchParams.get("body");
    assert.ok(body.includes(`### Plugin version\n${version}`));
    assert.ok(body.includes(heading));
    assert.ok(!body.includes("<!-- plugin-version -->"));
    assert.ok(!body.startsWith("---"));
  });
}

test("invalid versions and templates cannot produce a report URL", () => {
  assert.equal(manifestVersion("{"), "");
  assert.equal(manifestVersion('{"version":"1.0\\nInjected"}'), "");
  assert.equal(issueUrl("bug", "", "---\nname: Bug\n---\n<!-- plugin-version -->"), "");
  assert.equal(issueUrl("unknown", "1.0", "---\nname: Bug\n---\n<!-- plugin-version -->"), "");
  assert.equal(issueUrl("bug", "1.0", "missing template"), "");
});
