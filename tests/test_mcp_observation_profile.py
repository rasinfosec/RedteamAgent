"""Static regression checks; no MCP server, model, or testing tool is launched."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ObservationProfileTest(unittest.TestCase):
    def test_only_loopback_burp_descriptor_is_enabled(self):
        profile = json.loads((ROOT / "profiles/mcp-observation/opencode.json").read_text())
        self.assertEqual(set(profile), {"$schema", "providers", "policies", "mcp", "permissions"})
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

    def test_both_profiles_restrict_models_to_loopback_ollama(self):
        for path in ("agent/.opencode/opencode.json", "profiles/mcp-observation/opencode.json"):
            with self.subTest(path=path):
                config = json.loads((ROOT / path).read_text())
                self.assertEqual(config["providers"], {
                    "ollama": {"settings": {"baseURL": "http://127.0.0.1:11434/v1"}}})
                self.assertEqual(config["policies"][:2], [
                    {"action": "provider.use", "resource": "*", "effect": "deny"},
                    {"action": "provider.use", "resource": "ollama", "effect": "allow"},
                ])
                self.assertNotIn("model", config)
                self.assertNotIn("small_model", config)

    def test_observation_hard_policy_only_allows_history_read(self):
        profile = json.loads((ROOT / "profiles/mcp-observation/opencode.json").read_text())
        self.assertEqual(profile["policies"], [
            {
                "action": "provider.use",
                "resource": "*",
                "effect": "deny"
            },
            {
                "action": "provider.use",
                "resource": "ollama",
                "effect": "allow"
            },
            {
                "action": "mcp.use",
                "resource": "*",
                "effect": "deny"
            },
            {
                "action": "mcp.use",
                "resource": "burp_observe",
                "effect": "allow"
            },
            {
                "action": "skill.use",
                "resource": "*",
                "effect": "deny"
            },
            {
                "action": "plugin.use",
                "resource": "*",
                "effect": "deny"
            },
            {
                "action": "plugin.use",
                "resource": "opencode.provider.ollama",
                "effect": "allow"
            },
            {
                "action": "tool.use",
                "resource": "*",
                "effect": "deny"
            },
            {
                "action": "tool.use",
                "resource": "burp_observe_get_proxy_http_history:*",
                "effect": "allow"
            }
        ])

    def test_core_hard_policy_locks_active_execution(self):
        config = json.loads((ROOT / "agent/.opencode/opencode.json").read_text())
        def r(action, resource, effect):
            return {"action": action, "resource": resource, "effect": effect}
        skills = ("review-http-evidence", "review-validation-request", "review-report")
        helpers = ("source-reviewer", "report-reviewer")
        self.assertEqual(config["policies"], [
            r("provider.use", "*", "deny"), r("provider.use", "ollama", "allow"),
            r("mcp.use", "*", "deny"), r("skill.use", "*", "deny"),
            *[r("skill.use", name, "allow") for name in skills],
            r("plugin.use", "*", "deny"), r("plugin.use", "opencode.provider.ollama", "allow"),
            r("tool.use", "*", "deny"),
            *[r("tool.use", name + ":*", "allow")
              for name in ("read", "glob", "grep", "question")],
            *[r("tool.use", "skill:" + name, "allow") for name in skills],
            *[r("tool.use", "subagent:" + name, "allow") for name in helpers],
        ])
        self.assertEqual(config["permissions"], [
            r("*", "*", "deny"),
            *[r(name, "*", "allow") for name in ("read", "glob", "grep", "question")],
            *[r("skill", name, "ask") for name in skills],
            *[r("subagent", name, "ask") for name in helpers],
        ])
        self.assertEqual(config["default_agent"], "evidence-reviewer")
        self.assertEqual(set(config["agents"]), {"evidence-reviewer", *helpers})
        for name in helpers:
            self.assertEqual(config["agents"][name]["permissions"],
                             [r("subagent", "*", "deny"), r("skill", "*", "deny")])
        self.assertNotIn("agent", config)
        self.assertNotIn("permission", config)
        self.assertEqual(config["command"], {})
        self.assertEqual(config["plugin"], [])

    def test_core_profile_unchanged_and_disconnected(self):
        config = json.loads((ROOT / "agent/.opencode/opencode.json").read_text())
        self.assertTrue(all(v.get("enabled") is False for v in config["mcp"].values()))
        self.assertFalse(config["tools"]["burp_*"])
        self.assertFalse(config["tools"]["kali_*"])
        self.assertNotIn("kali", config["mcp"])


if __name__ == "__main__":
    unittest.main()
