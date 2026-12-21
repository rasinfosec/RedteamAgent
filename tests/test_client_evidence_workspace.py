"""Synthetic workspace checks; no real client directories or network access."""

import contextlib
from datetime import datetime, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch


PROFILE = Path(__file__).resolve().parents[1] / "profiles" / "client-evidence"


def load_module(name):
    spec = importlib.util.spec_from_file_location(name, PROFILE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


WORKSPACE = load_module("init_workspace")
PREFLIGHT = load_module("check_engagement")


@unittest.skipUnless(os.name == "posix", "Requires POSIX permissions")
class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "workspace"
        self.root.mkdir(mode=0o700)
        self.client = self.root / "client"
        self.engagement = self.client / "review"

    def initialize(self, root=None, client="client", engagement="review"):
        WORKSPACE.initialize_workspace(
            self.root if root is None else root, client, engagement
        )

    def reject(self, **kwargs):
        with self.assertRaises(WORKSPACE.WorkspaceError):
            self.initialize(**kwargs)

    def assert_private(self, path):
        info = path.stat()
        self.assertTrue(stat.S_ISDIR(info.st_mode))
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o700)
        self.assertEqual(info.st_uid, os.geteuid())

    def test_creates_private_empty_workspace_without_network_or_processes(self):
        with patch("socket.socket", side_effect=AssertionError("Network forbidden")), patch(
            "subprocess.Popen", side_effect=AssertionError("Process launch forbidden")
        ):
            self.initialize()
        self.assert_private(self.client)
        self.assert_private(self.engagement)
        self.assertEqual(list(self.engagement.iterdir()), [])

    def test_root_must_exist(self):
        self.reject(root=self.base / "missing")
        self.assertFalse((self.base / "missing").exists())

    def test_reject_relative_root(self):
        self.reject(root=Path("workspace"))
        self.assertFalse(self.client.exists())

    def test_reject_root_symlink(self):
        alias = self.base / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.reject(root=alias)
        self.assertFalse(self.client.exists())

    def test_reject_non_directory_root(self):
        file = self.base / "file"
        file.write_text("synthetic")
        self.reject(root=file)
        self.assertEqual(file.read_text(), "synthetic")

    def test_reject_nonprivate_root_without_changing_permissions(self):
        self.root.chmod(0o755)
        self.reject()
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o755)
        self.assertFalse(self.client.exists())

    def test_reject_root_owned_by_different_user(self):
        with patch.object(WORKSPACE.os, "geteuid", return_value=os.geteuid() + 1):
            self.reject()
        self.assertFalse(self.client.exists())

    def test_path_traversal_and_ambiguous_ids(self):
        for invalid in ("", ".", "..", "../other", "a/b", "a\\b", "/absolute", "a b"):
            with self.subTest(identifier=invalid):
                self.reject(client=invalid)
                self.reject(engagement=invalid)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_reuse_private_client_for_distinct_engagements(self):
        self.initialize()
        evidence = self.engagement / "example.txt"
        evidence.write_text("synthetic evidence")
        self.initialize(engagement="review-two")
        self.assert_private(self.client / "review-two")
        self.assertEqual(evidence.read_text(), "synthetic evidence")

    def test_different_clients_get_separate_directories(self):
        self.initialize()
        self.initialize(client="other-client")
        other = self.root / "other-client" / "review"
        self.assert_private(other)
        self.assertNotEqual(self.engagement, other)

    def test_reject_existing_engagement_even_if_empty(self):
        self.initialize()
        self.reject()
        self.assertEqual(list(self.engagement.iterdir()), [])
        self.assert_private(self.engagement)

    def test_preserve_existing_engagement_content_and_permissions(self):
        self.initialize()
        evidence = self.engagement / "example.txt"
        evidence.write_text("synthetic evidence")
        evidence.chmod(0o600)
        self.reject()
        self.assertEqual(evidence.read_text(), "synthetic evidence")
        self.assertEqual(stat.S_IMODE(evidence.stat().st_mode), 0o600)
        self.assert_private(self.engagement)

    def test_reject_nonprivate_client_directory_without_chmod(self):
        self.client.mkdir(mode=0o755)
        self.reject()
        self.assertEqual(stat.S_IMODE(self.client.stat().st_mode), 0o755)
        self.assertFalse(self.engagement.exists())

    def test_reject_client_symlink(self):
        external = self.base / "external"
        external.mkdir(mode=0o700)
        self.client.symlink_to(external, target_is_directory=True)
        self.reject()
        self.assertEqual(list(external.iterdir()), [])

    def test_reject_client_file(self):
        self.client.write_text("synthetic")
        self.reject()
        self.assertEqual(self.client.read_text(), "synthetic")

    def test_reject_engagement_symlink(self):
        external = self.base / "external"
        external.mkdir(mode=0o700)
        self.client.mkdir(mode=0o700)
        self.engagement.symlink_to(external, target_is_directory=True)
        self.reject()
        self.assertTrue(self.engagement.is_symlink())
        self.assertEqual(list(external.iterdir()), [])

    def test_reject_engagement_file(self):
        self.client.mkdir(mode=0o700)
        self.engagement.write_text("synthetic")
        self.reject()
        self.assertEqual(self.engagement.read_text(), "synthetic")

    def test_compatible_with_phase_one_preflight(self):
        self.initialize()
        authorization = {
            "client_id": "client",
            "engagement_id": "review",
            "expires_at": "2099-01-01T00:00:00Z",
            "approved_hosts": ["example.test"],
        }
        scope = {
            "target": "https://example.test/",
            "hostname": "example.test",
            "scope": ["example.test"],
        }
        # Simulate separately supplied operator metadata.
        for filename, document in (
            ("client-authorization.json", authorization), ("scope.json", scope)
        ):
            (self.engagement / filename).write_text(json.dumps(document), encoding="utf-8")
        PREFLIGHT.validate_engagement(
            self.client, "client", "review", now=datetime(2030, 1, 1, tzinfo=timezone.utc)
        )

    def test_cli_status_and_no_path_disclosure(self):
        args = [
            "--workspace-root", str(self.root),
            "--client-id", "client", "--engagement-id", "review",
        ]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(WORKSPACE.main(args), 0)
        self.assertIn("no testing authorization granted", out.getvalue())
        self.assertNotIn(str(self.root), out.getvalue())
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(WORKSPACE.main(args), 1)
        self.assertNotIn(str(self.root), err.getvalue())

    def test_cli_requires_explicit_selection(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            WORKSPACE.main([])
        self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
