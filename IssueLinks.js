var issueBase = "https://github.com/kelmankenberg/Plugin-Compatibility-and-Rollback-Manager/issues/new"
var templates = { bug: "bug_report.md", feature: "feature_request.md" }

function manifestVersion(text) {
  try {
    var manifest = JSON.parse(text)
    return typeof manifest.version === "string"
      && /^[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}$/.test(manifest.version)
      ? manifest.version : ""
  } catch (error) {
    return ""
  }
}

function issueUrl(kind, version, template) {
  if (!Object.prototype.hasOwnProperty.call(templates, kind)
      || typeof version !== "string"
      || !/^[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}$/.test(version)
      || typeof template !== "string" || template.length > 16384) return ""
  var marker = "<!-- plugin-version -->"
  var body = template.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, "")
  if (body === template || body.indexOf(marker) === -1
      || body.indexOf(marker) !== body.lastIndexOf(marker)) return ""
  body = body.replace(marker, version)
  return issueBase + "?template=" + encodeURIComponent(templates[kind])
    + "&body=" + encodeURIComponent(body)
}

if (typeof module !== "undefined") module.exports = { manifestVersion, issueUrl }
