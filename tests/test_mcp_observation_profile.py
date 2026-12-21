"""Static regression checks; no MCP server, model, or testing tool is launched."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ObservationProfileTest(unittest.TestCase):
    def test_only_loopback_burp_descriptor_is_enabled(self):
        profile = json.loads((ROOT / "profiles/mcp-observation/opencode.json").read_text())
        self.assertEqual(set(profile), {"$schema", "mcp", "permissions"})
        self.assertEqual(profile["mcp"], {"servers": {"burp_observe": {
            "type": "remote", "url": "http://127.0.0.1:9876/mcp",
            "oauth": False, "disabled": False, "codemode": False,
            "protocol": "legacy", "pool": False,
        }}})

    def test_only_history_read_has_an_approval_exception(self):
        profile = json.loads((ROOT / "profiles/mcp-observation/opencode.json").read_text())
        self.assertEqual(profile["permissions"], [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "burp_observe_get_proxy_http_history",
             "resource": "*", "effect": "ask"},
        ])

    def test_core_profile_unchanged_and_disconnected(self):
        config = json.loads((ROOT / "agent/.opencode/opencode.json").read_text())
        self.assertTrue(all(v.get("enabled") is False for v in config["mcp"].values()))
        self.assertFalse(config["tools"]["burp_*"])
        self.assertFalse(config["tools"]["kali_*"])
        self.assertNotIn("kali", config["mcp"])


if __name__ == "__main__":
    unittest.main()
