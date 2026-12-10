# Plugin Compatibility and Rollback Manager

Inspect third-party Omarchy plugins, check supported public GitHub repositories
on demand, and save and restore local rollback points.

![Manager panel with example plugin data](preview.png)

The preview uses fictional plugin data.

Community plugins run as unsandboxed code. A listing, compatibility claim,
successful check, or rollback point is **not** a security audit or guarantee.

## Requirements and installation

Tested with Omarchy 4.6.0; other versions have not been verified. Requires
Omarchy's shell and plugin CLI, Python 3 and Git. Copying diagnostics also
requires `wl-copy`; feedback drafts require a configured browser.

Review the repository before installing. To install and enable:

```sh
omarchy plugin add https://github.com/kelmankenberg/Plugin-Compatibility-and-Rollback-Manager.git --enable
```

If needed, place the widget with:

```sh
omarchy bar put kel.plugin-compatibility --section right
```

Click the puzzle icon to open the panel. Its **Help** button or `?` explains
the controls. `G` opens settings and feedback; the browser opens a draft for
review and the user submits it. No report is sent automatically.

## What it can establish

- Installed status comes from `omarchy plugin list --json`; built-in plugins
  are excluded. Name and version come from the installed manifest.
- Repository and Git HEAD are displayed only when discoverable. Checkout
  status identifies tracked or untracked changes, not ignored files; HEAD
  does not necessarily describe the installed files.
- Compatibility comes from a manifest declaration and is an unverified claim,
  not a compatibility test. Missing information is `unknown`.
- The host does not expose a reliable per-plugin update timestamp. Commit
  dates are not installation dates.

Checks contact public GitHub API endpoints only when requested. They compare
the installed Git HEAD to the repository's default branch, with a timeout and
response limit. They do not download plugin files or execute plugin code.
Only public `https://github.com/<owner>/<repository>` origins are supported;
SSH, private repositories, other hosts and URLs containing credentials are
not supported. A saved check can become stale; check again before acting.

## Updates and rollback

This manager does **not** apply updates. In Omarchy 4.6, the host update
command fetches the remote head itself, so it may differ from the revision
you checked. Save a rollback point first, then review the host's interactive
diff:

```sh
omarchy plugin update PLUGIN_ID
```

Updating this manager uses `omarchy plugin update kel.plugin-compatibility`.
Preserve any local changes before updating; a dirty checkout can prevent the
host update. Do not discard changes without reviewing them.

Select a plugin and press `S` to save a point. Select a saved point and press
`R`, then explicitly confirm with `Y` to restore. The manager validates the
point and saves a safety snapshot before atomically exchanging directories.
Atomic exchange must be supported by the filesystem. Restoring plugin files
does not restore data stored elsewhere; a shell reload or restart may be
needed for QML changes to take effect.

Snapshots require a clean, standard Git checkout. Symlinks, special files,
Git filters, more than 5,000 entries or more than 64 MiB prevent snapshots.
Ignored files are included even though Git does not report them as changes:
restoring replaces them with their saved versions. The safety snapshot
preserves the current checkout, subject to the same restrictions. Avoid
changing plugin files while a snapshot or restore is running; other programs
do not participate in this manager's per-plugin lock.

Snapshots include `.git` and potentially private or ignored files. They are
stored in `${XDG_STATE_HOME:-~/.local/state}/omarchy-plugin-compatibility-manager/`
with user-only directory permissions. There is no automatic deletion. Each
plugin has 20 normal slots plus one reserved safety slot; when all 21 are
occupied, select an unneeded point, press `D` and confirm deletion before
restoring again. The displayed payload size is approximate.

After an interrupted restore or a cleanup warning, an old or staged directory
named `.restore-PLUGIN_ID-PID` may remain under `~/.config/omarchy/plugins/`.
The installed directory is not replaced with a partially cleaned directory.
Review the retained files and safety snapshots before manually removing any
such directory. Do not assume the temporary directory is complete.
An interrupted or incomplete snapshot deletion can also leave a `.delete-`
directory in that plugin's snapshot storage. Review its contents before
removing them.

## Removal

```sh
omarchy plugin remove kel.plugin-compatibility
```

Removing the plugin does not remove its separately stored snapshots. Review
and remove the manager's state directory manually if those backups are no
longer needed.

## Development

```sh
python3 -m unittest discover -s tests
node --test tests/test_help_navigation.js tests/test_issue_links.js
omarchy plugin validate .
qmllint -I "$OMARCHY_PATH/shell" ManagerWidget.qml HelpContent.qml
omarchy agent look plugin .
```

The preview tool renders the bar widget, not the opened panel. Test panel
interaction separately on a running Omarchy desktop.

## License

[MIT](LICENSE).
