"""Synthetic engagement fixtures and mocked Ollama; no target/tool calls."""
import json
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
from app.services import companion_chat as chat

MODEL = "synthetic-reviewer:latest"


class CompanionChatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "engagements"
        self.web = base / "web-data"
        self.root.mkdir()
        self.engagement = self.root / "engagement-one"
        other = self.root / "engagement-two"
        for directory in (self.engagement, other):
            directory.mkdir()
            (directory / "scope.json").write_text(json.dumps({
                "target": "https://example.invalid/",
                "status": "initialized", "current_phase": "not_started",
                "start_time": directory.name,
            }))
        (self.engagement / "findings.md").write_text("SYNTHETIC EVIDENCE", encoding="utf-8")
        (self.engagement / "log.md").write_text("UNSELECTED LOG", encoding="utf-8")
        (self.engagement / "auth.json").write_text("PRIVATE AUTH FIXTURE", encoding="utf-8")
        (other / "findings.md").write_text("OTHER ENGAGEMENT FIXTURE", encoding="utf-8")
        configuration = replace(settings, data_dir=self.web, projects_dir=base/"projects",
                                cli_engagements_dir=str(self.root), cli_owner_id="1",
                                companion_chat_model=MODEL, companion_chat_local_confirmed=True)
        self.addCleanup(patch.stopall)
        patch.object(db, "settings", configuration).start()
        patch.object(cli_companion, "settings", configuration).start()
        db.init_db()
        self.client = TestClient(app, client=("127.0.0.1", 12345))
        self.addCleanup(self.client.close)
        self.owner = self.login("tester")
        self.other = self.login("other")
        self.url = "/companion/engagements/engagement-one/chat"

    def login(self, name):
        user = {"username": name, "password": "synthetic-password"}
        self.assertEqual(self.client.post("/auth/register", json=user).status_code, 201)
        response = self.client.post("/auth/login", json=user)
        self.assertEqual(response.status_code, 200)
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    def mock_model(self, answer=None):
        def reply(endpoint, payload=None, timeout=20):
            if endpoint == "/api/tags":
                return {"models": [{"name": MODEL, "size": 1000}]}
            if endpoint == "/api/show":
                return {"details": {"family": "synthetic"}}
            if endpoint == "/api/chat":
                return answer or {"message": {"role": "assistant", "content": "Evidence needs human review.", "thinking": "not saved"}}
            raise AssertionError(endpoint)
        return patch.object(chat, "_ollama_json", side_effect=reply)

    def ask(self, documents=None, question="Explain the evidence"):
        return self.client.post(self.url, headers=self.owner, json={
            "question": question, "documents": ["findings.md"] if documents is None else documents,
        })

    def test_authorization_and_loopback(self):
        with self.mock_model() as model:
            self.assertEqual(self.client.get(self.url).status_code, 401)
            self.assertEqual(self.client.get(self.url, headers=self.other).status_code, 403)
            self.assertEqual(self.client.post(self.url, headers=self.other, json={"question":"X"}).status_code, 403)
            self.assertEqual(self.client.put(self.url+"/priorities", headers=self.other, json={"priorities":["X"]}).status_code, 403)
            with TestClient(app, client=("192.0.2.10", 34567)) as remote:
                self.assertEqual(remote.get(self.url, headers=self.owner).status_code, 403)
            model.assert_not_called()

    def test_disabled_and_cloud_aliases(self):
        for tag, confirmed in (("", True), (MODEL, False), ("synthetic:cloud", True), ("synthetic:123b-cloud", True)):
            with patch.object(cli_companion, "settings", replace(cli_companion.settings, companion_chat_model=tag, companion_chat_local_confirmed=confirmed)):
                with self.mock_model() as model:
                    state = self.client.get(self.url, headers=self.owner).json()
                    self.assertFalse(state["enabled"])
                    self.assertEqual(self.ask().status_code, 503)
                    model.assert_not_called()

    def test_text_only_context_and_persistence(self):
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.engagement.iterdir()}
        with self.mock_model() as model:
            response = self.ask()
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["cache-control"], "no-store")
            result = response.json()
            self.assertEqual([m["role"] for m in result["messages"]], ["user", "assistant"])
            self.assertEqual(result["messages"][1]["sources"][0]["name"], "findings.md")
            self.assertEqual([call.args[0] for call in model.call_args_list], ["/api/tags", "/api/show", "/api/chat"])
            payload = model.call_args_list[-1].args[1]
            self.assertEqual(payload["model"], MODEL)
            self.assertFalse(payload["stream"])
            self.assertNotIn("tools", payload)
            serialized = json.dumps(payload)
            self.assertIn("SYNTHETIC EVIDENCE", serialized)
            for forbidden in ("UNSELECTED LOG", "PRIVATE AUTH FIXTURE", "OTHER ENGAGEMENT FIXTURE"):
                self.assertNotIn(forbidden, serialized)
            self.assertNotIn("not saved", json.dumps(result))
        self.assertEqual(self.client.get(self.url, headers=self.owner).json()["messages"], result["messages"])
        other = self.client.get("/companion/engagements/engagement-two/chat", headers=self.owner).json()
        self.assertEqual(other["messages"], [])
        self.assertEqual(before, {p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in self.engagement.iterdir()})
        stored = list((self.web / "companion-chat").glob("*.json"))
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0].stat().st_mode & 0o777, 0o600)

    def test_disallowed_context_and_symlinks(self):
        (self.engagement / "report.md").symlink_to(self.engagement / "auth.json")
        with self.mock_model() as model:
            for docs, expected in ((["auth.json"],400), (["../engagement-two/findings.md"],400),
                                   (["findings.md","findings.md"],400), (["report.md"],404), (["intel.md"],404)):
                self.assertEqual(self.ask(docs).status_code, expected)
            model.assert_not_called()

    def test_bounded_excerpt(self):
        (self.engagement / "findings.md").write_text("x"*(chat.MAX_CONTEXT_BYTES+50))
        with self.mock_model() as mock:
            result = self.ask().json()
            excerpts = json.loads(mock.call_args_list[-1].args[1]["messages"][-1]["content"])["untrusted_document_excerpts"]
            self.assertEqual(len(excerpts[0]["content"]), chat.MAX_CONTEXT_BYTES)
            self.assertTrue(result["messages"][-1]["sources"][0]["truncated"])

    def test_model_list_and_remote_show_fail_closed(self):
        for replies in (
            [{"models": []}],
            [{"models": [{"name": MODEL, "size": 0}]}],
            [{"models": [{"name": MODEL, "size": 1000, "remote_host": "example.invalid"}]}],
            [{"models": [{"name": MODEL, "size": 1000}]}, {"remote_model": "remote"}],
        ):
            with patch.object(chat, "_ollama_json", side_effect=replies) as model:
                self.assertEqual(self.ask().status_code, 503)
                self.assertFalse(any(call.args[0] == "/api/chat" for call in model.call_args_list))
        self.assertEqual(self.client.get(self.url, headers=self.owner).json()["messages"], [])

    def test_tool_call_or_ollama_failure_does_not_persist(self):
        with self.mock_model({"message":{"role":"assistant","content":"", "tool_calls":[{"synthetic":True}]}}):
            self.assertEqual(self.ask().status_code, 503)
        with patch.object(chat,"_ollama_json", side_effect=chat.ChatUnavailable("Unavailable")):
            self.assertEqual(self.ask().status_code, 503)
        self.assertEqual(self.client.get(self.url, headers=self.owner).json()["messages"], [])

    def test_history_recent_turns_and_clear_priorities_preserved(self):
        with self.mock_model() as mock:
            self.assertEqual(self.ask().status_code, 200)
            self.assertEqual(self.ask(question="Summarize the prior answer").status_code, 200)
            payload = mock.call_args_list[-1].args[1]
            self.assertEqual([m["role"] for m in payload["messages"]], ["system", "user", "assistant", "user"])
        with patch.object(chat, "_ollama_json") as model:
            self.assertEqual(self.client.put(self.url+"/priorities", headers=self.owner,
                json={"priorities":["Review evidence quality"]}).status_code, 200)
            reset = self.client.delete(self.url, headers=self.owner).json()
            self.assertEqual(reset["messages"], [])
            self.assertEqual(reset["priorities"], ["Review evidence quality"])
            model.assert_not_called()

    def test_priority_is_explicit_and_separate(self):
        with self.mock_model() as mock:
            self.assertEqual(self.ask(question="Suggest a review priority").status_code, 200)
            state = self.client.get(self.url, headers=self.owner).json()
            self.assertEqual(state["priorities"], [])
            self.assertEqual(self.client.put(self.url+"/priorities", headers=self.owner,
                             json={"priorities":["A"*801]}).status_code, 400)
            self.assertEqual(len(mock.call_args_list), 3)

    def test_chat_storage_cannot_be_inside_cli_tree(self):
        with patch.object(cli_companion, "settings", replace(cli_companion.settings, data_dir=self.root)):
            self.assertEqual(self.client.get(self.url, headers=self.owner).status_code, 503)
            self.assertEqual(self.client.put(self.url+"/priorities", headers=self.owner, json={"priorities":["X"]}).status_code, 503)
        self.assertFalse((self.root / "companion-chat").exists())

    def test_http_transport_fixed_loopback_and_redirect_rejection(self):
        with patch.object(chat.http.client, "HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 302
            with self.assertRaises(chat.ChatUnavailable):
                chat._ollama_json("/api/tags")
            connection.assert_called_once_with("127.0.0.1", 11434, timeout=20)
            connection.return_value.request.assert_called_once()
            connection.return_value.close.assert_called_once()
        with self.assertRaises(chat.ChatUnavailable):
            chat._ollama_json("/arbitrary-url")

    def test_bounded_history(self):
        pair = [{"role": "user", "content": "u"*4000}, {"role": "assistant", "content": "a"*3000}]
        self.assertEqual(chat._history_context(pair), [])
        short = [{"role":"user","content":"question"},{"role":"assistant","content":"answer"}]
        self.assertEqual(chat._history_context(pair+short), short)


if __name__ == "__main__":
    unittest.main()
