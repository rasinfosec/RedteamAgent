"""Synthetic, offline tests for the optional client evidence preflight."""

import contextlib
from datetime import datetime, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "profiles" / "client-evidence" / "check_engagement.py"
)
SPEC = importlib.util.spec_from_file_location("check_engagement", SCRIPT)
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)
NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)


class EngagementPreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "client-root"
        self.root.mkdir()
        self.directory = self.root / "review"
        self.directory.mkdir()
        self.authorization = {
            "client_id": "client",
            "engagement_id": "review",
            "expires_at": "2099-01-01T00:00:00Z",
            "approved_hosts": ["example.test"],
        }
        self.scope = {
            "target": "https://example.test/",
            "hostname": "example.test",
            "scope": ["example.test"],
        }
        self.write_files()

    def write_files(self):
        (self.directory / "client-authorization.json").write_text(
            json.dumps(self.authorization), encoding="utf-8"
        )
        (self.directory / "scope.json").write_text(
            json.dumps(self.scope), encoding="utf-8"
        )

    def validate(self, root=None, client="client", engagement="review"):
        return CHECK.validate_engagement(
            root if root is not None else self.root, client, engagement, now=NOW
        )

    def reject(self, message=None, **kwargs):
        with self.assertRaises(CHECK.PreflightError) as exc:
            self.validate(**kwargs)
        if message:
            self.assertIn(message, str(exc.exception))

    def test_valid_and_read_only(self):
        before = {p.name: p.read_bytes() for p in self.directory.iterdir()}
        with patch("socket.socket", side_effect=AssertionError("Network forbidden")), patch(
            "subprocess.Popen", side_effect=AssertionError("Process launch forbidden")
        ):
            self.validate()
        after = {p.name: p.read_bytes() for p in self.directory.iterdir()}
        self.assertEqual(before, after)

    def test_missing_scope(self):
        (self.directory / "scope.json").unlink()
        self.reject("scope.json")

    def test_missing_authorization(self):
        (self.directory / "client-authorization.json").unlink()
        self.reject("client-authorization.json")

    def test_malformed_json(self):
        (self.directory / "scope.json").write_text("{bad", encoding="utf-8")
        self.reject("invalid JSON")

    def test_duplicate_json_key(self):
        (self.directory / "scope.json").write_text('{"scope":[],"scope":[]}', encoding="utf-8")
        self.reject("Duplicate JSON key")

    def test_non_object_json(self):
        (self.directory / "scope.json").write_text("[]", encoding="utf-8")
        self.reject("JSON object")

    def test_expired_authorization_including_boundary(self):
        for timestamp in ("2029-12-31T23:59:59Z", "2030-01-01T00:00:00Z"):
            with self.subTest(timestamp=timestamp):
                self.authorization["expires_at"] = timestamp
                self.write_files()
                self.reject("expired")

    def test_invalid_authorization_timestamp(self):
        for timestamp in ("2099-01-01", "2099-02-31T00:00:00Z"):
            with self.subTest(timestamp=timestamp):
                self.authorization["expires_at"] = timestamp
                self.write_files()
                self.reject("expires_at")

    def test_no_active_or_most_recent_fallback(self):
        (self.root / ".active").write_text("review", encoding="utf-8")
        with patch.dict(os.environ, {"ENGAGEMENT_DIR": str(self.directory)}):
            self.reject("explicit engagement", engagement="missing")
        self.reject("explicit", engagement="")

    def test_cross_client_identity(self):
        self.reject("Client identity", client="different-client")

    def test_cross_engagement_identity(self):
        self.authorization["engagement_id"] = "different-review"
        self.write_files()
        self.reject("Engagement identity")

    def test_path_traversal(self):
        for path in ("../review", "review/other", str(self.directory), "..", "."):
            with self.subTest(path=path):
                self.reject("explicit", engagement=path)

    def test_symlink_engagement_directory(self):
        (self.root / "alias").symlink_to(self.directory, target_is_directory=True)
        self.reject("not a symlink", engagement="alias")

    def test_symlink_root(self):
        alias = Path(self.temp.name) / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.reject("not a symlink", root=alias)

    def test_symlink_scope(self):
        external = Path(self.temp.name) / "scope.json"
        (self.directory / "scope.json").rename(external)
        (self.directory / "scope.json").symlink_to(external)
        self.reject("non-symlink")

    def test_empty_scope(self):
        self.scope["scope"] = []
        self.write_files()
        self.reject("nonempty")

    def test_wildcard_scope(self):
        self.scope["scope"].append("*.example.test")
        self.write_files()
        self.reject("wildcards")

    def test_outside_recorded_approval(self):
        self.scope["scope"].append("other.test")
        self.write_files()
        self.reject("exceeds")

    def test_target_not_in_scope(self):
        self.scope["scope"] = ["other.test"]
        self.authorization["approved_hosts"].append("other.test")
        self.write_files()
        self.reject("absent")

    def test_target_hostname_mismatch(self):
        self.scope["hostname"] = "other.test"
        self.write_files()
        self.reject("do not agree")

    def test_duplicate_host(self):
        self.scope["scope"].append("EXAMPLE.TEST")
        self.write_files()
        self.reject("Duplicate scope host")

    def test_exact_ip_literal(self):
        self.scope.update(target="https://[2001:db8::1]/", hostname="2001:db8::1", scope=["2001:db8::1"])
        self.authorization["approved_hosts"] = ["2001:0db8::1"]
        self.write_files()
        self.validate()

    def test_invalid_target_without_sensitive_output(self):
        self.scope["target"] = "https://test-user:synthetic-secret@example.test/"
        self.write_files()
        with self.assertRaises(CHECK.PreflightError) as exc:
            self.validate()
        self.assertNotIn("synthetic-secret", str(exc.exception))

    def test_metadata_size_limit(self):
        (self.directory / "scope.json").write_bytes(b" " * (CHECK.MAX_JSON_BYTES + 1))
        self.reject("size limit")

    def test_cli_status_and_redacted_output(self):
        args = [
            "--engagement-root", str(self.root),
            "--client-id", "client", "--engagement-id", "review",
        ]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(CHECK.main(args), 0)
        self.assertIn("no execution authorization granted", out.getvalue())
        self.assertNotIn("example.test", out.getvalue())
        self.scope["scope"] = []
        self.write_files()
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(CHECK.main(args), 1)
        self.assertIn("FAIL:", err.getvalue())
        self.assertNotIn(str(self.root), err.getvalue())

    def test_cli_requires_explicit_selection(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            CHECK.main([])
        self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
