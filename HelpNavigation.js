function textAction(helpOpen, confirming, value) {
  if (helpOpen) return value === "?" ? "closeHelp" : ""
  if (confirming) {
    if (value.toLowerCase() === "y") return "confirmRestore"
    if (value.toLowerCase() === "n") return "cancelRestore"
    return ""
  }
  if (value === "?") return "showHelp"
  switch (value.toLowerCase()) {
    case "c": return "check"
    case "s": return "snapshot"
    case "r": return "restore"
    case "d": return "delete"
    case "g": return "showSettings"
    default: return ""
  }
}

function escapeAction(helpOpen, confirming) {
  if (helpOpen) return "closeHelp"
  if (confirming) return "cancelRestore"
  return "close"
}

if (typeof module !== "undefined") module.exports = { textAction, escapeAction }
