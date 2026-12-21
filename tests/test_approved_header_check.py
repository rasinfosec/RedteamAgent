"""Verify fixed lab operation and approval enforcement using local synthetic data."""
from datetime import timedelta
import importlib.util
import json
from pathlib import Path
import socketserver
import socket
import tempfile
import subprocess
import sys
import threading
import unittest
from unittest import mock
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "lab_check", ROOT / "profiles/approved-header-check/header_check.py")
lab = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lab)


class FixtureHandler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(2)
        data = b""
        while b"\r\n\r\n" not in data and len(data) < 8192:
            chunk = self.request.recv(1024)
            if not chunk:
                break
            data += chunk
        self.server.received.append(data)
        self.request.sendall(self.server.reply)


class LabApprovalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "lab.sqlite3"
        self.url = "http://127.0.0.1:8080/demo"

    def prepare(self, url=None):
        return lab.prepare(self.path, url or self.url)["request_id"]

    def test_only_exact_https_or_demo_url_labels(self):
        for url in ("http://localhost:8080/demo", "http://127.0.0.2:8080/demo",
                    "https://127.0.0.1:8080/demo", "http://192.0.2.1:8080/demo",
                    "http://127.0.0.1:80/demo", "http://127.0.0.1:65536/demo",
                    "http://127.0.0.1:08080/demo", self.url + "?x=1",
                    self.url + "#fragment", self.url + "/extra",
                    self.url.replace("/demo", "/admin"), self.url.replace("/demo", "/%64emo")):
            with self.subTest(url=url), self.assertRaises(ValueError):
                lab.prepare(self.path, url)
        for url in ("https://example.invalid/admin?query=x", "https://example.invalid:444/",
                    "https://example.invalid/#fragment", "https://127.0.0.1/",
                    "https://[::1]/", "https://user@example.invalid/", "https://example.invalid/%2e",
                    "https://example.invalid/a/../b", "https://host.local/", "https://localhost/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                lab.prepare(self.path, url)
        self.assertEqual(lab.validate_url("https://example.invalid/path"),
                         ("https", "example.invalid", 443, "/path"))
        self.assertFalse(self.path.exists())

    def test_dns_answers_fail_closed(self):
        def answer(ip):
            return (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443))
        for ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "192.0.2.1", "224.0.0.1"):
            with self.subTest(ip=ip), mock.patch.object(lab.socket, "getaddrinfo",
                                                       return_value=[answer(ip)]):
                with self.assertRaises(ValueError):
                    lab.public_endpoint("example.invalid", 443)
        with mock.patch.object(lab.socket, "getaddrinfo",
                               return_value=[answer("1.1.1.1"), answer("127.0.0.1")]):
            with self.assertRaises(ValueError):
                lab.public_endpoint("example.invalid", 443)
        with mock.patch.object(lab.socket, "getaddrinfo",
                               return_value=[answer("1.1.1.1")]) as resolver:
            self.assertEqual(lab.public_endpoint("example.invalid", 443),
                             (socket.AF_INET, ("1.1.1.1", 443)))
            resolver.assert_called_once()
    
    def test_https_uses_pinned_socket_and_verified_tls_mock(self):
        response = b"HTTP/1.1 200 OK\r\nStrict-Transport-Security: value\r\n\r\n"
        with mock.patch.object(lab, "public_endpoint",
                               return_value=(socket.AF_INET, ("1.1.1.1", 443))), \
             mock.patch.object(lab.socket, "socket") as factory, \
             mock.patch.object(lab.ssl, "create_default_context") as tls:
            raw = factory.return_value.__enter__.return_value
            conn = tls.return_value.wrap_socket.return_value.__enter__.return_value
            conn.recv.return_value = response
            result = lab.inspect_headers("https://example.invalid/path")
            raw.connect.assert_called_once_with(("1.1.1.1", 443))
            tls.return_value.wrap_socket.assert_called_once_with(
                raw, server_hostname="example.invalid", do_handshake_on_connect=False)
            conn.do_handshake.assert_called_once()
            self.assertTrue(conn.sendall.call_args.args[0].startswith(b"HEAD /path HTTP/1.1\r\n"))
            conn.sendall.assert_called_once()
            self.assertTrue(result["headers_present"]["strict-transport-security"])

    def test_no_network_for_pending_rejected_expired_unknown_or_replayed(self):
        rid = self.prepare()
        with mock.patch.object(lab, "inspect_headers") as inspect:
            with self.assertRaises(ValueError):
                lab.execute_approved(self.path, rid)
            with self.assertRaises(ValueError):
                lab.execute_approved(self.path, "0" * 32)
            lab.decide(self.path, rid, False)
            with self.assertRaises(ValueError):
                lab.execute_approved(self.path, rid)
            with self.assertRaises(ValueError):
                lab.decide(self.path, rid, True)
            inspect.assert_not_called()

    def test_approval_expires(self):
        rid = self.prepare()
        current = lab.now_utc()
        lab.decide(self.path, rid, True, current)
        with mock.patch.object(lab, "now_utc", return_value=current + timedelta(seconds=121)):
            with mock.patch.object(lab, "inspect_headers") as inspect:
                with self.assertRaises(ValueError):
                    lab.execute_approved(self.path, rid)
                inspect.assert_not_called()

    def test_approval_consumed_even_on_failed_connection(self):
        rid = self.prepare()
        lab.decide(self.path, rid, True)
        with mock.patch.object(lab, "inspect_headers", side_effect=TimeoutError) as inspect:
            result = lab.execute_approved(self.path, rid)
            self.assertEqual(result["state"], "failed")
            with self.assertRaises(ValueError):
                lab.execute_approved(self.path, rid)
            inspect.assert_called_once()
        self.assertEqual(lab.status(self.path)["state"], "failed")

    def test_parallel_claims_are_single_use(self):
        rid = self.prepare()
        lab.decide(self.path, rid, True)
        def attempt(_):
            try:
                return lab.execute_approved(self.path, rid)["state"]
            except ValueError:
                return "denied"
        with mock.patch.object(lab, "inspect_headers", return_value={"status": 200}) as inspect:
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(attempt, range(8)))
            self.assertEqual(results.count("completed"), 1)
            self.assertEqual(results.count("denied"), 7)
            inspect.assert_called_once()

    def test_mcp_catalog_and_rejected_overrides(self):
        rid = self.prepare()
        lab.decide(self.path, rid, True)
        def rpc(method, params=None):
            return lab.dispatch(self.path, {"jsonrpc": "2.0", "id": 1,
                "method": method, "params": params or {}})
        self.assertEqual(rpc("initialize", {"protocolVersion": "2025-06-18"})["result"]
                         ["protocolVersion"], "2025-06-18")
        self.assertEqual(rpc("tools/list")["result"]["tools"], [lab.TOOL_SCHEMA])
        with mock.patch.object(lab, "inspect_headers") as inspect:
            for extra in ({"url": self.url}, {"method": "POST"}, {"payload": "x"},
                          {"headers": {}}, {"command": "x"}):
                message = rpc("tools/call", {"name": lab.TOOL,
                    "arguments": {"request_id": rid, **extra}})
                self.assertIn("error", message)
            self.assertIn("error", rpc("tools/call", {"name": "approve",
                           "arguments": {"request_id": rid}}))
            inspect.assert_not_called()
        self.assertEqual(lab.status(self.path)["state"], "approved")

    def test_real_stdio_mcp_and_noninteractive_approval(self):
        rid = self.prepare()
        command = [sys.executable, "-I", str(ROOT / "profiles/approved-header-check/header_check.py"),
                   "--ledger", str(self.path)]
        denied = subprocess.run([*command, "approve", rid],
                                input=f"APPROVE {rid}\n", capture_output=True, text=True, timeout=5)
        self.assertNotEqual(denied.returncode, 0)
        self.assertEqual(lab.status(self.path)["state"], "pending")
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": lab.TOOL, "arguments": {"request_id": rid}}}]
        result = subprocess.run([*command, "serve"],
            input="".join(json.dumps(m) + "\n" for m in messages),
            capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3])
        self.assertEqual(replies[1]["result"]["tools"], [lab.TOOL_SCHEMA])
        self.assertTrue(replies[2]["result"]["isError"])
        self.assertEqual(lab.status(self.path)["state"], "pending")

    def test_pending_expiry_and_private_ledger(self):
        rid = self.prepare()
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            self.prepare()
        with self.assertRaises(ValueError):
            lab.decide(self.path, rid, True, lab.now_utc() + timedelta(minutes=11))
        self.path.chmod(0o644)
        with self.assertRaises(ValueError):
            lab.status(self.path)

    def fixture(self, response):
        # Loopback-only ephemeral fixture; no external network targets.
        server = socketserver.TCPServer(("127.0.0.1", 0), FixtureHandler)
        server.received = []
        server.reply = response
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)
        return server, f"http://127.0.0.1:{server.server_address[1]}/demo"

    def test_live_local_synthetic_request_and_header_redaction(self):
        server, url = self.fixture(b"HTTP/1.1 200 OK\r\nContent-Security-Policy: secret-value\r\n"
                                   b"Set-Cookie: SESSION=synthetic-secret\r\n\r\n")
        rid = self.prepare(url)
        lab.decide(self.path, rid, True)
        result = lab.execute_approved(self.path, rid)
        self.assertEqual(result["state"], "completed")
        self.assertTrue(result["headers_present"]["content-security-policy"])
        self.assertFalse(result["headers_present"]["referrer-policy"])
        self.assertNotIn("secret", json.dumps(result))
        self.assertEqual(len(server.received), 1)
        self.assertTrue(server.received[0].startswith(b"HEAD /demo HTTP/1.1\r\n"))
        self.assertNotIn(b"Cookie:", server.received[0])
        with self.assertRaises(ValueError):
            lab.execute_approved(self.path, rid)
        self.assertEqual(len(server.received), 1)

    def test_redirect_never_followed(self):
        server, url = self.fixture(b"HTTP/1.1 302 Found\r\nLocation: http://example.invalid/\r\n\r\n")
        result = lab.inspect_headers(url)
        self.assertEqual(result["status"], 302)
        self.assertFalse(result["redirect_followed"])
        self.assertNotIn("example.invalid", json.dumps(result))
        self.assertEqual(len(server.received), 1)

    def test_oversized_header_stops_without_returning_content(self):
        server, url = self.fixture(b"HTTP/1.1 200 OK\r\nX-Extra: " + b"x" * 20000 + b"\r\n\r\n")
        rid = self.prepare(url)
        lab.decide(self.path, rid, True)
        result = lab.execute_approved(self.path, rid)
        self.assertEqual(result["state"], "failed")
        self.assertNotIn("xxxxx", json.dumps(result))
        self.assertEqual(len(server.received), 1)

    def test_profile_is_single_approved_tool_only(self):
        profile = json.loads((ROOT / "profiles/approved-header-check/opencode.json").read_text())
        action = "headercheck_inspect_approved_headers"
        self.assertEqual(profile["permissions"], [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": action, "resource": "*", "effect": "ask"}])
        self.assertEqual([r for r in profile["policies"] if r["action"] == "tool.use"], [
            {"action": "tool.use", "resource": "*", "effect": "deny"},
            {"action": "tool.use", "resource": action + ":*", "effect": "allow"}])
        self.assertEqual(set(profile["mcp"]["servers"]), {"headercheck"})
        self.assertEqual(profile["providers"], {
            "ollama": {"settings": {"baseURL": "http://127.0.0.1:11434/v1"}}})


if __name__ == "__main__":
    unittest.main()
