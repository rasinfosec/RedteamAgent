"""Native initializer tests using synthetic URLs and temporary runtime files."""

import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "agent"
COPIED = [
    ".opencode/opencode.json",
    "scripts/init_engagement.sh",
    "scripts/schema.sql",
    "scripts/templates/intel.md",
    "scripts/templates/rtcurl.sh",
    "scripts/lib/engagement.sh",
]


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "Requires POSIX and Bash")
class NativeInitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.runtime = self.base / "runtime"
        self.runtime.mkdir(mode=0o700)
        for relative in COPIED:
            destination = self.runtime / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE / relative, destination)
        self.root = self.runtime / "engagements"
        self.previous = self.root / "previous"
        self.previous.mkdir(parents=True, mode=0o700)
        (self.previous / "log.md").write_text("existing synthetic note", encoding="utf-8")
        self.active = self.root / ".active"
        self.active.write_text("engagements/previous\n", encoding="utf-8")
        seed = self.runtime / ".redteam-seed"
        seed.mkdir()
        (seed / "auth.json").write_text('{"synthetic_secret":"never-copy"}', encoding="utf-8")
        guard = self.base / "guard"
        guard.mkdir()
        # Fail a test before any attempt to contact a network or spawn a tool.
        # The bundled initializer process itself is the only subprocess
        # allowed; its Python interpreter installs the synthetic audit guard.
        (guard / "sitecustomize.py").write_text(
            "import sys\n"
            "def audit(event, args):\n"
            "    if event.startswith('socket.') or event in "
            "('subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn'):\n"
            "        raise AssertionError('Initializer attempted external activity')\n"
            "sys.addaudithook(audit)\n",
            encoding="utf-8",
        )
        self.env = {
            **os.environ, "PYTHONPATH": str(guard), "PYTHONDONTWRITEBYTECODE": "1",
            "ORCHESTRATOR_URL": "https://example.test",
        }
        self.env.pop("ENGAGEMENT_DIR", None)

    def run_init(self, *args, env=None):
        return subprocess.run(
            ["bash", str(self.runtime / "scripts/init_engagement.sh"), *args],
            cwd=self.runtime, env=self.env if env is None else env,
            capture_output=True, text=True, timeout=10,
        )

    def selected(self):
        return self.runtime / self.active.read_text().strip()

    def create(self, url="https://example.test/"):
        result = self.run_init(url)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Testing has not started", result.stdout)
        return self.selected()

    def verify_previous(self):
        self.assertEqual((self.previous / "log.md").read_text(), "existing synthetic note")

    def test_new_native_engagement_is_selected(self):
        directory = self.create()
        self.assertEqual(directory.parent, self.root)
        self.assertNotEqual(directory, self.previous)
        resolved = subprocess.run(
            ["bash", "-c", 'source "$1"; resolve_engagement_dir "$2"',
             "_", str(self.runtime / "scripts/lib/engagement.sh"), str(self.runtime)],
            env=self.env, capture_output=True, text=True, check=True,
        ).stdout.strip()
        self.assertEqual(Path(resolved), directory)
        self.verify_previous()

    def test_target_metadata_and_empty_scope_state(self):
        directory = self.create("https://EXAMPLE.test:8443/review")
        metadata = json.loads((directory / "scope.json").read_text())
        self.assertEqual(metadata["target"], "https://example.test:8443/review")
        self.assertEqual(metadata["hostname"], "example.test")
        self.assertEqual(metadata["port"], 8443)
        self.assertEqual(metadata["scope"], ["example.test"])
        self.assertEqual(metadata["status"], "initialized")
        self.assertEqual(metadata["current_phase"], "not_started")
        self.assertEqual(metadata["confirm_mode"], "manual")
        self.assertFalse(metadata["testing_started"])
        self.assertEqual(metadata["phases_completed"], [])

    def test_standard_artifacts_private_and_empty(self):
        directory = self.create()
        expected = {
            "scope.json", "log.md", "findings.md", "intel.md", "auth.json", "cases.db",
            "user-agent.txt", "tools", "downloads", "scans", "pids",
        }
        self.assertEqual({p.name for p in directory.iterdir()}, expected)
        for path in (directory, *directory.iterdir()):
            mode = 0o700 if path.is_dir() else 0o600
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode, path)
            self.assertEqual(path.stat().st_uid, os.geteuid())
        for subdirectory in ("downloads", "scans", "pids"):
            self.assertEqual(list((directory / subdirectory).iterdir()), [])
        helper = directory / "tools" / "rtcurl"
        self.assertEqual(helper.read_bytes(), (SOURCE / "scripts/templates/rtcurl.sh").read_bytes())
        self.assertEqual(stat.S_IMODE(helper.stat().st_mode), 0o700)
        with sqlite3.connect(directory / "cases.db") as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM cases").fetchone()[0], 0)
        self.assertIn("Finding Count**: 0", (directory / "findings.md").read_text())
        self.assertIn("testing not started", (directory / "log.md").read_text())
        self.assertEqual((directory / "intel.md").read_bytes(),
                         (SOURCE / "scripts/templates/intel.md").read_bytes())
        self.assertEqual((directory / "user-agent.txt").read_text(), "RedteamAgent/manual-init\n")

    def test_auth_seed_never_imported(self):
        directory = self.create()
        auth = json.loads((directory / "auth.json").read_text())
        self.assertEqual(auth, {
            "cookies": {}, "headers": {}, "tokens": {},
            "discovered_credentials": [], "validated_credentials": [], "credentials": [],
        })
        self.assertNotIn("never-copy", (directory / "auth.json").read_text())

    def test_ipv6_and_http_port_metadata(self):
        directory = self.create("http://[2001:db8::1]/")
        scope = json.loads((directory / "scope.json").read_text())
        self.assertEqual(scope["hostname"], "2001:db8::1")
        self.assertEqual(scope["port"], 80)
        self.assertEqual(scope["scope"], ["2001:db8::1"])

    def test_invalid_urls_do_not_change_active_or_create_work(self):
        original = self.active.read_bytes()
        invalid = (
            "", "example.test", "ftp://example.test", "https://*.example.test",
            "https://test:fake@example.test/", "https://example.test/?secret=synthetic",
            "https://example.test/#fragment", "https://example.test:0/",
            "https://example.test:99999/", "https://example.test/with space",
            "https://[2001:db8::1]other/", "https://example.test/;echo-no",
            "https://example.test/\nother", "https://example.test:/",
        )
        for value in invalid:
            with self.subTest(value=value):
                code = self.run_init(value).returncode
                self.assertNotEqual(code, 0)
        self.assertEqual(self.active.read_bytes(), original)
        self.assertEqual({p.name for p in self.root.iterdir()}, {".active", "previous"})
        self.verify_previous()

    def test_missing_or_extra_argument(self):
        self.assertNotEqual(self.run_init().returncode, 0)
        self.assertNotEqual(self.run_init("https://example.test/", "extra").returncode, 0)
        self.assertEqual(self.selected(), self.previous)

    def test_engagement_override_refused(self):
        env = {**self.env, "ENGAGEMENT_DIR": str(self.previous)}
        self.assertNotEqual(self.run_init("https://example.test/", env=env).returncode, 0)
        self.assertEqual(self.selected(), self.previous)
        self.verify_previous()

    def test_symlink_marker_refused_without_writing_destination(self):
        other = self.base / "marker"
        other.write_text("untouched", encoding="utf-8")
        self.active.unlink()
        self.active.symlink_to(other)
        self.assertNotEqual(self.run_init("https://example.test/").returncode, 0)
        self.assertEqual(other.read_text(), "untouched")
        self.assertTrue(self.active.is_symlink())
        self.verify_previous()

    def test_symlink_engagement_root_refused(self):
        elsewhere = self.runtime / "other"
        self.root.rename(elsewhere)
        self.root.symlink_to(elsewhere, target_is_directory=True)
        self.assertNotEqual(self.run_init("https://example.test/").returncode, 0)
        self.assertEqual({p.name for p in elsewhere.iterdir()}, {".active", "previous"})

    def test_writable_engagement_root_refused(self):
        self.root.chmod(0o777)
        self.assertNotEqual(self.run_init("https://example.test/").returncode, 0)
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o777)
        self.assertEqual(self.selected(), self.previous)

    def test_new_engagement_when_no_previous_marker(self):
        self.active.unlink()
        folder = self.create()
        self.assertTrue(folder.is_dir())
        self.assertEqual(self.active.stat().st_uid, os.geteuid())
        self.verify_previous()

    def test_second_creation_does_not_overwrite_first(self):
        folder = self.create()
        log = folder / "log.md"
        log.write_text("first synthetic note", encoding="utf-8")
        # Same timestamp may be refused; a later timestamp can create another.
        result = self.run_init("https://example.test/")
        self.assertEqual(log.read_text(), "first synthetic note")
        if result.returncode == 0:
            self.assertNotEqual(self.selected(), folder)
        else:
            self.assertEqual(self.selected(), folder)
        self.verify_previous()

    def test_no_stage_directory_left_after_success(self):
        self.create()
        self.assertFalse(any(p.name.startswith(".init-stage-") for p in self.runtime.iterdir()))

    def test_command_registration(self):
        config = json.loads((SOURCE / ".opencode/opencode.json").read_text())
        definition = config["command"]["init"]
        self.assertEqual(definition["agent"], "operator")
        self.assertIs(definition["subtask"], False)
        self.assertEqual(definition["template"], "{file:commands/init.md}\n\n$ARGUMENTS")
        self.assertTrue((SOURCE / ".opencode/commands/init.md").is_file())


if __name__ == "__main__":
    unittest.main()
