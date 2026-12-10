import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("plugin_manager", ROOT / "bin" / "plugin_manager.py")
plugin_manager = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(plugin_manager)


class PluginManagerTests(unittest.TestCase):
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

    def test_explicit_snapshot_restore_returns_the_checkout_to_saved_revision(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            plugins = base / "plugins"
            state = base / "state"
            plugin = plugins / "example.plugin"
            plugin.mkdir(parents=True)
            (plugin / "manifest.json").write_text(
                json.dumps({"id": "example.plugin", "name": "Example", "version": "1.0"}),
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


if __name__ == "__main__":
    unittest.main()
