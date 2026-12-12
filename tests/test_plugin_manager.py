import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("plugin_manager", ROOT / "bin" / "plugin_manager.py")
plugin_manager = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(plugin_manager)


class PluginManagerTests(unittest.TestCase):
    def test_translation_catalogs_have_matching_keys_and_placeholders(self):
        english = json.loads((ROOT / "i18n" / "en.json").read_text(encoding="utf-8"))
        for language in ("de", "es"):
            translated = json.loads((ROOT / "i18n" / f"{language}.json").read_text(encoding="utf-8"))
            self.assertEqual(set(translated), set(english))
            for key, text in english.items():
                with self.subTest(language=language, key=key):
                    self.assertEqual(set(re.findall(r"%\d+", text)),
                                     set(re.findall(r"%\d+", translated[key])))

    def test_revision_requires_a_full_hex_object_id(self):
        revision = "A" * 40
        self.assertEqual(plugin_manager.parse_revision(revision), "a" * 40)
        self.assertIsNone(plugin_manager.parse_revision("a" * 39))
        self.assertIsNone(plugin_manager.parse_revision("g" * 40))
        self.assertIsNone(plugin_manager.parse_revision("../" + "a" * 37))

    def test_compatibility_is_unknown_when_manifest_does_not_declare_it(self):
        self.assertEqual(
            plugin_manager.compatibility_declaration({"id": "sample.plugin", "version": "1.0.0"}),
            "unknown",
        )

    def test_compatibility_declaration_is_reported_as_unverified_text(self):
        value = plugin_manager.compatibility_declaration(
            {"compatibility": {"omarchy": ">=4.5, tested on 4.6"}}
        )
        self.assertEqual(value, "omarchy: >=4.5, tested on 4.6")

    def test_untrusted_markup_is_preserved_as_plain_text_and_bounded(self):
        text = '<img src="https://example.invalid/pixel">'
        self.assertEqual(plugin_manager.display_text(text), text)
        self.assertEqual(plugin_manager.display_text("x" * 400, 40), "x" * 40)
        qml = (ROOT / "ManagerWidget.qml").read_text(encoding="utf-8")
        self.assertIn("textFormat: Text.PlainText", qml)

    def test_upstream_requires_public_https_github_without_credentials(self):
        self.assertEqual(
            plugin_manager.github_repository("https://github.com/acme/widget.git"),
            ("acme", "widget"),
        )
        self.assertIsNone(plugin_manager.github_repository("http://github.com/acme/widget"))
        self.assertIsNone(plugin_manager.github_repository("https://user:token@github.com/acme/widget"))
        self.assertIsNone(plugin_manager.github_repository("https://example.com/acme/widget"))

    def test_source_display_redacts_credentials_and_keeps_other_https_origins(self):
        self.assertEqual(
            plugin_manager.display_repository("https://example.com/team/widget.git"),
            "https://example.com/team/widget",
        )
        self.assertEqual(
            plugin_manager.display_repository("https://user:token@example.com/team/widget"),
            "unknown",
        )
        self.assertEqual(
            plugin_manager.display_repository("git@github.com:team/widget.git"),
            "git@github.com:team/widget",
        )

    def test_checkout_status_detects_tracked_and_untracked_changes_without_a_remote(self):
        with tempfile.TemporaryDirectory() as temporary:
            _, _, plugin = self.make_checkout(Path(temporary))
            metadata = plugin_manager.git_metadata(plugin)
            self.assertEqual(metadata["checkout_status"], "clean")
            self.assertNotEqual(metadata["commit"], "unknown")
            self.assertEqual(metadata["repository"], "unknown")
            (plugin / "untracked").write_text("new")
            self.assertEqual(plugin_manager.git_metadata(plugin)["checkout_status"], "modified")
            (plugin / "untracked").unlink()
            (plugin / "source.txt").write_text("changed")
            self.assertEqual(plugin_manager.git_metadata(plugin)["checkout_status"], "modified")
            with mock.patch.object(plugin_manager, "git_output",
                                   side_effect=plugin_manager.ManagerError("command_failed")):
                self.assertEqual(plugin_manager.git_metadata(plugin)["checkout_status"], "unknown")

    def test_explicit_snapshot_restore_returns_the_checkout_to_saved_revision(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            plugins = base / "plugins"
            state = base / "state"
            plugin = plugins / "example.plugin"
            plugin.mkdir(parents=True)
            (plugin / "manifest.json").write_text(
                json.dumps({"schemaVersion": 1, "id": "example.plugin", "name": "Example",
                            "version": "1.0", "kinds": ["bar-widget"],
                            "entryPoints": {"barWidget": "source.txt"}}),
                encoding="utf-8",
            )
            (plugin / "source.txt").write_text("revision one", encoding="utf-8")
            subprocess.run(["git", "-C", str(plugin), "init", "-q"], check=True)
            subprocess.run(
                ["git", "-C", str(plugin), "config", "user.name", "Test"],
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(plugin), "config", "user.email", "test@example.invalid"],
                check=True,
            )
            subprocess.run(["git", "-C", str(plugin), "add", "."], check=True)
            subprocess.run(["git", "-C", str(plugin), "commit", "-qm", "revision one"], check=True)
            saved_revision = subprocess.check_output(
                ["git", "-C", str(plugin), "rev-parse", "HEAD"], text=True
            ).strip()

            snapshot = plugin_manager.save_snapshot("example.plugin", plugins, state)
            (plugin / "source.txt").write_text("revision two", encoding="utf-8")
            subprocess.run(["git", "-C", str(plugin), "add", "."], check=True)
            subprocess.run(["git", "-C", str(plugin), "commit", "-qm", "revision two"], check=True)

            restored = plugin_manager.restore_snapshot(
                "example.plugin", snapshot["id"], plugins, state
            )
            current_revision = subprocess.check_output(
                ["git", "-C", str(plugin), "rev-parse", "HEAD"], text=True
            ).strip()
            self.assertEqual(restored["commit"], saved_revision)
            self.assertEqual(current_revision, saved_revision)
            self.assertEqual((plugin / "source.txt").read_text(encoding="utf-8"), "revision one")

    def test_child_output_limit_is_enforced_while_reading(self):
        script = "import sys; sys.stdout.buffer.write(b'x' * 1024 * 1024); sys.stdout.buffer.flush()"
        with mock.patch.object(plugin_manager, "MAX_STATE_BYTES", 64):
            with self.assertRaisesRegex(plugin_manager.ManagerError, "command_output_too_large"):
                plugin_manager.run_command([sys.executable, "-c", script], timeout=5.0)

    def test_restore_staging_directory_is_private_before_copying_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            plugins, state, plugin = self.make_checkout(Path(temporary))
            snapshot = plugin_manager.save_snapshot("example.plugin", plugins, state)
            self.commit_file(plugin, "new")
            plugins.chmod(0o777)
            real_copy_directory = plugin_manager.copy_directory
            restore_stage_modes = []

            def checking_copy_directory(source, destination):
                if Path(destination).name.startswith(".restore-"):
                    restore_stage_modes.append(os.stat(destination).st_mode & 0o777)
                return real_copy_directory(source, destination)

            with mock.patch.object(plugin_manager, "copy_directory", side_effect=checking_copy_directory):
                plugin_manager.restore_snapshot("example.plugin", snapshot["id"], plugins, state)
            self.assertEqual(restore_stage_modes, [0o700])

    def test_restore_keeps_replacement_if_old_tree_cleanup_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            plugins, state, plugin = self.make_checkout(Path(temporary))
            snapshot = plugin_manager.save_snapshot("example.plugin", plugins, state)
            self.commit_file(plugin, "new")
            real_rmtree = plugin_manager.shutil.rmtree

            def failing_cleanup(path, *args, **kwargs):
                if Path(path).name.startswith(".restore-"):
                    (Path(path) / "source.txt").unlink()
                    raise OSError("simulated partial cleanup")
                return real_rmtree(path, *args, **kwargs)

            with mock.patch.object(plugin_manager.shutil, "rmtree", side_effect=failing_cleanup):
                result = plugin_manager.restore_snapshot("example.plugin", snapshot["id"], plugins, state)
            self.assertTrue(result["cleanup_pending"])
            self.assertEqual((plugin / "source.txt").read_text(), "old")
            self.assertEqual(len(plugin_manager.list_snapshots(state, "example.plugin")), 2)

    def test_failed_exchange_keeps_original_and_safety_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            plugins, state, plugin = self.make_checkout(Path(temporary))
            snapshot = plugin_manager.save_snapshot("example.plugin", plugins, state)
            self.commit_file(plugin, "new")
            with mock.patch.object(plugin_manager, "exchange_directories",
                                   side_effect=plugin_manager.ManagerError("atomic_restore_unsupported")):
                with self.assertRaisesRegex(plugin_manager.ManagerError, "atomic_restore_unsupported"):
                    plugin_manager.restore_snapshot("example.plugin", snapshot["id"], plugins, state)
            self.assertEqual((plugin / "source.txt").read_text(), "new")
            self.assertEqual(len(plugin_manager.list_snapshots(state, "example.plugin")), 2)

    def test_interruption_after_exchange_retains_original_and_safety_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            plugins, state, plugin = self.make_checkout(Path(temporary))
            snapshot = plugin_manager.save_snapshot("example.plugin", plugins, state)
            self.commit_file(plugin, "new")
            exchange = plugin_manager.exchange_directories

            def interrupted(first, second):
                exchange(first, second)
                raise SystemExit("simulated interruption")

            with mock.patch.object(plugin_manager, "exchange_directories", side_effect=interrupted):
                with self.assertRaises(SystemExit):
                    plugin_manager.restore_snapshot("example.plugin", snapshot["id"], plugins, state)
            self.assertEqual((plugin / "source.txt").read_text(), "old")
            retained = list(plugins.glob(".restore-example.plugin-*"))
            self.assertEqual(len(retained), 1)
            self.assertEqual((retained[0] / "source.txt").read_text(), "new")
            self.assertEqual(len(plugin_manager.list_snapshots(state, "example.plugin")), 2)

    def test_restore_reserves_a_safety_slot_and_rejects_invalid_manifest(self):
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(plugin_manager, "MAX_SNAPSHOTS", 1):
            plugins, state, plugin = self.make_checkout(Path(temporary))
            snapshot = plugin_manager.save_snapshot("example.plugin", plugins, state)
            self.commit_file(plugin, "new")
            result = plugin_manager.restore_snapshot("example.plugin", snapshot["id"], plugins, state)
            self.assertFalse(result["cleanup_pending"])
            self.assertEqual(len(plugin_manager.list_snapshots(state, "example.plugin")), 2)
            with self.assertRaisesRegex(plugin_manager.ManagerError, "snapshot_limit_reached"):
                plugin_manager.restore_snapshot("example.plugin", snapshot["id"], plugins, state)
            self.assertEqual((plugin / "source.txt").read_text(), "old")

    def test_restore_rejects_invalid_snapshot_before_replacing_plugin(self):
        with tempfile.TemporaryDirectory() as temporary:
            plugins, state, plugin = self.make_checkout(Path(temporary))
            snapshot = plugin_manager.save_snapshot("example.plugin", plugins, state)
            self.commit_file(plugin, "new")
            payload = state / "snapshots" / "example.plugin" / snapshot["id"] / "payload"
            (payload / "source.txt").unlink()
            with self.assertRaisesRegex(plugin_manager.ManagerError, "snapshot_manifest_invalid"):
                plugin_manager.restore_snapshot("example.plugin", snapshot["id"], plugins, state)
            self.assertEqual((plugin / "source.txt").read_text(), "new")
            self.assertEqual(len(plugin_manager.list_snapshots(state, "example.plugin")), 1)

    def test_restore_rejects_modified_snapshot_checkout(self):
        with tempfile.TemporaryDirectory() as temporary:
            plugins, state, plugin = self.make_checkout(Path(temporary))
            snapshot = plugin_manager.save_snapshot("example.plugin", plugins, state)
            self.commit_file(plugin, "new")
            payload = state / "snapshots" / "example.plugin" / snapshot["id"] / "payload"
            (payload / "source.txt").write_text("corrupted")
            with self.assertRaisesRegex(plugin_manager.ManagerError, "snapshot_invalid_git"):
                plugin_manager.restore_snapshot("example.plugin", snapshot["id"], plugins, state)
            self.assertEqual((plugin / "source.txt").read_text(), "new")
            self.assertEqual(len(plugin_manager.list_snapshots(state, "example.plugin")), 1)

    def test_safety_snapshot_preserves_current_ignored_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            plugins, state, plugin = self.make_checkout(Path(temporary))
            (plugin / ".git" / "info" / "exclude").write_text("private.txt\n")
            (plugin / "private.txt").write_text("before")
            snapshot = plugin_manager.save_snapshot("example.plugin", plugins, state)
            (plugin / "private.txt").write_text("current")
            plugin_manager.restore_snapshot("example.plugin", snapshot["id"], plugins, state)
            self.assertEqual((plugin / "private.txt").read_text(), "before")
            safety = next(item for item in plugin_manager.list_snapshots(state, "example.plugin")
                          if item["id"] != snapshot["id"])
            self.assertEqual((state / "snapshots" / "example.plugin" / safety["id"] /
                              "payload" / "private.txt").read_text(), "current")

    def test_operations_for_same_plugin_are_exclusive(self):
        with tempfile.TemporaryDirectory() as temporary:
            plugins, state, _ = self.make_checkout(Path(temporary))
            with plugin_manager.plugin_lock(state, "example.plugin"):
                with self.assertRaisesRegex(plugin_manager.ManagerError, "operation_in_progress"):
                    plugin_manager.save_snapshot("example.plugin", plugins, state)

    def test_delete_is_scoped_to_the_selected_snapshot_and_frees_capacity(self):
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(plugin_manager, "MAX_SNAPSHOTS", 1):
            plugins, state, plugin = self.make_checkout(Path(temporary))
            first = plugin_manager.save_snapshot("example.plugin", plugins, state)
            self.commit_file(plugin, "new")
            plugin_manager.restore_snapshot("example.plugin", first["id"], plugins, state)
            snapshots = plugin_manager.list_snapshots(state, "example.plugin")
            self.assertEqual(len(snapshots), 2)
            self.assertTrue(all(isinstance(item["size_bytes"], int) for item in snapshots))
            self.assertEqual(sum(item["kind"] == "safety" for item in snapshots), 1)
            with self.assertRaisesRegex(plugin_manager.ManagerError, "invalid_snapshot_id"):
                plugin_manager.delete_snapshot("example.plugin", "../other", state)
            plugin_manager.delete_snapshot("example.plugin", first["id"], state)
            remaining = plugin_manager.list_snapshots(state, "example.plugin")
            self.assertEqual(len(remaining), 1)
            self.assertEqual((plugin / "source.txt").read_text(), "old")
            plugin_manager.restore_snapshot("example.plugin", remaining[0]["id"], plugins, state)

    def test_failed_delete_leaves_explicitly_named_remnants(self):
        with tempfile.TemporaryDirectory() as temporary:
            plugins, state, _ = self.make_checkout(Path(temporary))
            snapshot = plugin_manager.save_snapshot("example.plugin", plugins, state)
            with mock.patch.object(plugin_manager.shutil, "rmtree", side_effect=OSError("denied")):
                with self.assertRaisesRegex(plugin_manager.ManagerError, "snapshot_delete_incomplete"):
                    plugin_manager.delete_snapshot("example.plugin", snapshot["id"], state)
            pending = state / "snapshots" / "example.plugin" / (".delete-" + snapshot["id"])
            self.assertTrue(pending.is_dir())

    def test_upstream_comparison_and_failure_are_reported(self):
        with tempfile.TemporaryDirectory() as temporary:
            plugins, state, plugin = self.make_checkout(Path(temporary))
            subprocess.run(["git", "-C", str(plugin), "remote", "add", "origin",
                            "https://github.com/acme/widget.git"], check=True)
            upstream = "a" * 40
            responses = [
                {"default_branch": "main"},
                {"sha": upstream, "commit": {"message": "Latest"}},
                {"status": "ahead", "total_commits": 1,
                 "commits": [{"commit": {"message": "Update\nDetails"}}]},
            ]
            with mock.patch.object(plugin_manager, "user_paths", return_value=(plugins, state)):
                with mock.patch.object(plugin_manager, "github_json", side_effect=responses):
                    result = plugin_manager.check_upstream("example.plugin")
                self.assertEqual(result["status"], "newer_upstream")
                self.assertIn("Update", result["summary"])
                self.assertEqual(plugin_manager.read_state(state)["last_checks"]["example.plugin"], result)
                with mock.patch.object(plugin_manager, "github_json",
                                       side_effect=plugin_manager.ManagerError("github_http_403")):
                    with self.assertRaisesRegex(plugin_manager.ManagerError, "github_http_403"):
                        plugin_manager.check_upstream("example.plugin")
                self.assertEqual(plugin_manager.read_state(state)["last_checks"]["example.plugin"], result)

    def make_checkout(self, base):
        plugins, state = base / "plugins", base / "state"
        plugin = plugins / "example.plugin"
        plugin.mkdir(parents=True)
        (plugin / "manifest.json").write_text(json.dumps({
            "schemaVersion": 1, "id": "example.plugin", "name": "Example", "version": "1.0",
            "kinds": ["bar-widget"], "entryPoints": {"barWidget": "source.txt"},
        }))
        (plugin / "source.txt").write_text("old")
        for args in (["init", "-q"], ["config", "user.name", "Test"],
                     ["config", "user.email", "test@example.invalid"], ["add", "."],
                     ["commit", "-qm", "initial"]):
            subprocess.run(["git", "-C", str(plugin), *args], check=True)
        return plugins, state, plugin

    def commit_file(self, plugin, contents):
        (plugin / "source.txt").write_text(contents)
        subprocess.run(["git", "-C", str(plugin), "add", "source.txt"], check=True)
        subprocess.run(["git", "-C", str(plugin), "commit", "-qm", "change"], check=True)


if __name__ == "__main__":
    unittest.main()
