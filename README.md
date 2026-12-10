# Plugin Compatibility and Rollback Manager

A source-only Omarchy shell plugin for inspecting third-party plugin metadata,
checking a public GitHub repository on demand, and saving/restoring explicit
local snapshots. This project has not been installed or enabled.

## What it can establish

- Installed status and first-party/third-party classification come from
  `omarchy plugin list --json`.
- Name and version come from the installed manifest. The source repository and
  commit are shown only when discoverable in a Git-managed plugin checkout.
- Compatibility is read only from a compatibility declaration in the manifest;
  it is displayed as an unverified claim. If no declaration exists, the value
  is `unknown`. A marketplace listing or successful check is not a safety or
  compatibility guarantee.
- The last check time is recorded locally. The host does not expose a reliable
  per-plugin install/update timestamp, so that value is `unknown`.

The manager checks only public `https://api.github.com` endpoints for a
validated `https://github.com/<owner>/<repository>` origin. A check happens
only after the user asks for it, has an eight-second timeout and a 64 KiB
response limit, and reads repository/default-branch/commit metadata only. It
does not download plugin files or execute plugin code. Untrusted metadata is
length-bounded and rendered as plain text.

## Update and rollback limits

Omarchy 4.6.0 exposes `omarchy plugin update [id] [--yes]`. Its update command
fetches the remote head itself, previews a diff in its own interactive flow,
and rolls back only if host validation fails. It has no interface to apply a
specific previously reviewed commit or restore a user-selected revision.
Consequently, this plugin does not apply updates or claim to enforce a
reviewed-revision guarantee. Use the host CLI only after reviewing its diff.

Before that manual update, use **Save rollback point**. Snapshots are local,
explicit, and limited to clean Git-managed plugin directories with no
symlinks, special files, or configured Git filters; each is capped at 64 MiB
and 5,000 entries. Restoring requires a second explicit confirmation and saves
a safety snapshot of the current files first. Snapshots include the complete
plugin checkout, including `.git`, and may contain private files; they are
stored with user-only permissions under
`~/.local/state/omarchy-plugin-compatibility-manager/`. There is no automatic
cleanup.

Community plugins remain unsandboxed code running as the user. A compatibility
declaration, marketplace presence, successful metadata check, or rollback
snapshot is not a security audit.

## Development and validation

No dependencies are added. Run:

```sh
python3 -m unittest discover -s tests
node --test tests/test_help_navigation.js tests/test_issue_links.js
omarchy plugin validate .
qmllint -I "$OMARCHY_PATH/shell" ManagerWidget.qml HelpContent.qml
omarchy agent look plugin .
```

Open the in-panel guide with **Help (?)** or `?`; use Escape or Back to return.
The panel is keyboard-operated: Up/Down or `j`/`k` selects a plugin; `C`
checks, `S` saves a rollback point, `R` starts the restore confirmation, and
`Y`/`N` confirms/cancels. Escape closes or cancels confirmation. No background
network polling is used.

The settings button offers bug reports and feature requests. Each opens a
GitHub issue draft in your browser with this plugin's manifest version and the
appropriate template; review and submit it yourself. Press `G` to open
settings; there, `B` opens the bug report, `F` opens the feature request, and
Escape returns to the panel.
