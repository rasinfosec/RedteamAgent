"""Synthetic-only regression tests: never launch OpenCode, Docker or testing tools."""
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import db
from app.api import cli_companion
from app.config import settings
from app.main import app
from app.services import cli_companion as service


class CompanionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "engagements"
        self.root.mkdir()
        self.web_data = self.base / "web-data"
        self.name = "20261223-lab"
        self.engagement = self.root / self.name
        self.engagement.mkdir()
        self.scope = {
            "target": "https://example.invalid/",
            "status": "initialized",
            "current_phase": "not_started",
            "phases_completed": [],
            "testing_started": False,
            "start_time": "2026-12-23T12:00:00Z",
        }
        self.write_scope()
        (self.engagement / "findings.md").write_text("# Synthetic findings\n", encoding="utf-8")
        (self.engagement / "auth.json").write_text('{"dummy":"secret"}', encoding="utf-8")
        (self.engagement / "intel-secrets.json").write_text("synthetic private data", encoding="utf-8")
        (self.root / ".active").write_text(f"engagements/{self.name}\n", encoding="utf-8")
        test_settings = replace(
            settings, data_dir=self.web_data, projects_dir=self.base / "projects",
            cli_engagements_dir=str(self.root), cli_owner_id="1",
        )
        self.addCleanup(patch.stopall)
        patch.object(db, "settings", test_settings).start()
        patch.object(cli_companion, "settings", test_settings).start()
        db.init_db()
        self.client = TestClient(app, client=("127.0.0.1", 12345))
        self.addCleanup(self.client.close)
        self.owner = self.register("owner")
        self.other = self.register("other")
        self.url = f"/companion/engagements/{self.name}"

    def write_scope(self):
        (self.engagement / "scope.json").write_text(json.dumps(self.scope), encoding="utf-8")

    def register(self, username):
        payload = {"username": username, "password": "synthetic-password"}
        self.assertEqual(self.client.post("/auth/register", json=payload).status_code, 201)
        response = self.client.post("/auth/login", json=payload)
        self.assertEqual(response.status_code, 200)
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    def test_auth_and_owner(self):
        self.assertEqual(self.client.get("/companion/engagements").status_code, 401)
        self.assertEqual(self.client.get("/companion/engagements", headers=self.other).status_code, 403)
        for endpoint in (f"{self.url}/documents/findings.md", f"{self.url}/notes"):
            self.assertEqual(self.client.get(endpoint, headers=self.other).status_code, 403)
        self.assertEqual(self.client.put(f"{self.url}/notes", headers=self.other, json={"content":"X"}).status_code, 403)

    def test_local_only(self):
        with TestClient(app, client=("192.0.2.10", 12345)) as remote:
            self.assertEqual(remote.get("/companion/engagements", headers=self.owner).status_code, 403)

    def test_disabled_or_invalid_root(self):
        for directory, owner in (("", "1"), ("/", "1"), (str(self.root), "")):
            configured = replace(cli_companion.settings, cli_engagements_dir=directory, cli_owner_id=owner)
            with patch.object(cli_companion, "settings", configured):
                self.assertEqual(self.client.get("/companion/engagements", headers=self.owner).status_code, 503)

    def test_initialized_and_live_update(self):
        response = self.client.get("/companion/engagements", headers=self.owner)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        entry = response.json()["engagements"][0]
        self.assertEqual(entry["id"], self.name)
        self.assertTrue(entry["active"])
        self.assertFalse(entry["testing_started"])
        self.assertEqual([d["name"] for d in entry["documents"]], ["findings.md"])
        self.scope.update(current_phase="review", status="in_progress", phases_completed=["setup"], testing_started=True)
        self.write_scope()
        updated = self.client.get("/companion/engagements", headers=self.owner).json()["engagements"][0]
        self.assertEqual(updated["current_phase"], "review")
        self.assertTrue(updated["testing_started"])
        self.assertEqual(updated["phases_completed"], ["setup"])

    def test_read_only_documents_and_notes(self):
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.engagement.iterdir()}
        doc = self.client.get(f"{self.url}/documents/findings.md", headers=self.owner)
        self.assertEqual(doc.status_code, 200)
        self.assertEqual(doc.json()["content"], "# Synthetic findings\n")
        self.assertFalse(doc.json()["truncated"])
        self.assertEqual(self.client.get(f"{self.url}/notes", headers=self.owner).json()["content"], "")
        save = self.client.put(f"{self.url}/notes", headers=self.owner, json={"content":"Review note"})
        self.assertEqual(save.status_code, 200)
        self.assertEqual(self.client.get(f"{self.url}/notes", headers=self.owner).json()["content"], "Review note")
        after = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.engagement.iterdir()}
        self.assertEqual(before, after)
        notes = list((self.web_data / "companion-notes").glob("*.txt"))
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0].stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.client.put(f"{self.url}/notes", headers=self.owner, json={"content":"x"*20001}).status_code, 422)

    def test_private_and_unexpected_files_not_exposed(self):
        for file in ("auth.json", "intel-secrets.json", "scope.json", ".env", "cases.db", "other.txt"):
            self.assertEqual(self.client.get(f"{self.url}/documents/{file}", headers=self.owner).status_code, 404)
        with self.assertRaises(service.CompanionNotFound):
            service.read_document(self.root, "../web-data", "findings.md")

    def test_symlinks_hardlinks_and_nonregular_files(self):
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "scope.json").write_text(json.dumps(self.scope))
        outside_file = outside / "private.md"
        outside_file.write_text("private")
        (self.root / "linked").symlink_to(outside, target_is_directory=True)
        (self.engagement / "report.md").symlink_to(outside_file)
        os.link(outside_file, self.engagement / "intel.md")
        os.mkfifo(self.engagement / "log.md")
        response = self.client.get("/companion/engagements", headers=self.owner).json()
        self.assertEqual([e["id"] for e in response["engagements"]], [self.name])
        self.assertEqual([d["name"] for d in response["engagements"][0]["documents"]], ["findings.md"])
        for file in ("report.md", "intel.md", "log.md"):
            self.assertEqual(self.client.get(f"{self.url}/documents/{file}", headers=self.owner).status_code, 404)
        self.assertEqual(self.client.get("/companion/engagements/linked/documents/findings.md", headers=self.owner).status_code, 404)

    def test_large_document_and_deleted_scope(self):
        (self.engagement / "report.md").write_text("a" * (service.MAX_DOCUMENT_BYTES + 5))
        data = self.client.get(f"{self.url}/documents/report.md", headers=self.owner).json()
        self.assertTrue(data["truncated"])
        self.assertEqual(len(data["content"]), service.MAX_DOCUMENT_BYTES)
        (self.engagement / "scope.json").unlink()
        self.assertEqual(self.client.get(f"{self.url}/documents/report.md", headers=self.owner).status_code, 404)
        self.assertEqual(self.client.get("/companion/engagements", headers=self.owner).json()["engagements"], [])

    def test_notes_cannot_be_stored_in_cli_root(self):
        configured = replace(cli_companion.settings, data_dir=self.root)
        with patch.object(cli_companion, "settings", configured):
            self.assertEqual(self.client.put(f"{self.url}/notes", headers=self.owner, json={"content":"x"}).status_code, 503)
        self.assertFalse((self.root / "companion-notes").exists())

    def test_app_lifespan_with_empty_managed_run_database(self):
        with TestClient(app, client=("127.0.0.1", 12345)) as client:
            self.assertEqual(client.get("/healthz").status_code, 200)
            self.assertEqual(client.get("/companion/engagements", headers=self.owner).status_code, 200)

    def test_existing_web_project_routes_remain_available(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.client.get("/projects", headers=self.owner).status_code, 200)
        paths = set(app.openapi()["paths"])
        self.assertIn("/projects/{project_id}/runs", paths)
        self.assertIn("/projects/{project_id}/runs/{run_id}/status", paths)
        self.assertFalse(any(path.startswith("/companion/") and "execute" in path for path in paths))


if __name__ == "__main__":
    unittest.main()
