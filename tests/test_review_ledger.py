"""Offline review-record tests. No live targets or tooling are used."""
import importlib.util
from pathlib import Path
from datetime import datetime, timezone, timedelta
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "review_ledger", Path(__file__).resolve().parents[1] / "agent/scripts/review_ledger.py")
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)


class ReviewLedgerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "records.db"
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.expiry = self.now + timedelta(hours=1)
        self.url = "http://127.0.0.1:8080/demo"
        ledger.init_ledger(self.path, "synthetic", [self.url], self.expiry.isoformat(),
                           "fixture-reviewer", self.now)

    def request(self, url=None, operation="review-http-evidence", now=None):
        return ledger.request_review(self.path, url or self.url, operation, "F-1",
                                     "Review supplied evidence", "No live requests",
                                     "Stop on scope uncertainty", now or self.now)

    def test_pending_approve_and_show(self):
        req = self.request()
        self.assertEqual(req["status"], "pending")
        decision = ledger.decide(self.path, req["request_id"], "approve-review",
                                 "reviewer", "Evidence appears in scope", self.now)
        self.assertIn("No execution permission", decision["notice"])
        result = ledger.show(self.path, self.now)
        self.assertEqual(result["requests"][0]["decision"], "approve-review")
        self.assertEqual(result["urls"], [self.url])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_exact_scope_and_no_wildcards(self):
        for url in ("https://127.0.0.1:8080/demo", "http://127.0.0.1:8080/demo/extra",
                    "http://127.0.0.1:8081/demo", "http://outside.invalid/demo",
                    self.url + "?token=secret", self.url + "#fragment",
                    "http://user@127.0.0.1:8080/demo", self.url + "/../demo",
                    self.url + "/%2e", self.url + "*"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.request(url=url)
        self.assertEqual(ledger.show(self.path, self.now)["requests"], [])

    def test_only_review_operations(self):
        for op in ("shell", "exploit", "scan", "denial-of-service", "delete", "unknown"):
            with self.subTest(op=op), self.assertRaises(ValueError):
                self.request(operation=op)

    def test_expiry_blocks_requests_and_approval(self):
        req = self.request()
        with self.assertRaises(ValueError):
            self.request(now=self.expiry)
        with self.assertRaises(ValueError):
            ledger.decide(self.path, req["request_id"], "approve-review",
                          "reviewer", "late", self.expiry)
        self.assertTrue(ledger.show(self.path, self.expiry)["expired"])

    def test_rejection_cannot_be_overwritten(self):
        req = self.request()
        ledger.decide(self.path, req["request_id"], "reject", "reviewer", "Not enough evidence", self.now)
        with self.assertRaises(ValueError):
            ledger.decide(self.path, req["request_id"], "approve-review", "reviewer",
                          "retry", self.now)
        self.assertEqual(ledger.show(self.path, self.now)["requests"][0]["decision"], "reject")

    def test_no_overwrite_or_public_file(self):
        with self.assertRaises(FileExistsError):
            ledger.init_ledger(self.path, "other", [self.url], self.expiry.isoformat(),
                               "reviewer", self.now)
        self.path.chmod(0o644)
        with self.assertRaises(ValueError):
            ledger.show(self.path, self.now)

    def test_missing_or_invalid_scope(self):
        path = self.path.with_name("missing.db")
        with self.assertRaises(FileNotFoundError):
            ledger.show(path, self.now)
        with self.assertRaises(ValueError):
            ledger.init_ledger(path, "expired", [self.url], self.now.isoformat(),
                               "reviewer", self.now)
        self.assertFalse(path.exists())

    def test_no_unknown_decision(self):
        req = self.request()
        with self.assertRaises(ValueError):
            ledger.decide(self.path, req["request_id"], "execute", "reviewer", "bad", self.now)
        with self.assertRaises(ValueError):
            ledger.decide(self.path, "unknown", "approve-review", "reviewer", "bad", self.now)


if __name__ == "__main__":
    unittest.main()
