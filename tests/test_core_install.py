"""Offline installer regression tests using a synthetic runtime.
Run with python3 -m unittest discover -s tests -v from the repository root.
No real model, Docker image, MCP server, or engagement is used.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("jq") and shutil.which("bash"), "requires bash and jq")
class CoreInstallerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="core-installer-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "checkout"
        self.agent = self.source / "agent"
        self.target = self.root / "runtime"
        self.blocked = self.root / "external-call"
        self.bin = self.root / "bin"
        self.bin.mkdir()

        def write(path, contents):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents, encoding="utf-8")

        # Any unexpected network/tool invocation fails and leaves a marker.
        forbidden = '#!/bin/sh\n: > "$BLOCKED_MARKER"\nexit 99\n'
        for name, content in {
            "docker": forbidden, "git": forbidden, "curl": forbidden,
            "opencode": "#!/bin/sh\necho 2.6.6\n",
            "sqlite3": "#!/bin/sh\nexit 0\n",
        }.items():
            write(self.bin / name, content)
            (self.bin / name).chmod(0o755)

        self.source.mkdir()
        shutil.copy2(REPO / "install.sh", self.source / "install.sh")
        checker = self.agent / "scripts/check_opencode_context.py"
        checker.parent.mkdir(parents=True)
        shutil.copy2(REPO / "agent/scripts/check_opencode_context.py", checker)
        write(self.agent / "scripts/install_metasploit_mcp.sh", forbidden)
        write(self.agent / ".opencode/instructions/EVIDENCE_REVIEW.md",
              "An approved request does not enable active tools.\n")
        write(self.agent / ".opencode/prompts/agents/evidence-reviewer.txt",
              "Approval is a record for the human.\n")
        write(self.agent / ".opencode/prompts/agents/operator.txt", "Historical fixture.\n")
        write(self.agent / ".opencode/commands/legacy.md", "Historical fixture.\n")
        write(self.agent / ".opencode/plugins/index.ts", "// Historical fixture.\n")
        write(self.agent / "skills/example/SKILL.md", "---\nname: example\ndescription: Fixture.\n---\n")
        write(self.agent / ".env.example", "EXAMPLE=fixture\n")
        self.config = self.agent / ".opencode/opencode.json"
        self.settings = {
            "providers": {"ollama": {"settings": {"baseURL": "http://127.0.0.1:11434/v1"}}},
            "policies": [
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
                    "resource": "read:*",
                    "effect": "allow"
                },
                {
                    "action": "tool.use",
                    "resource": "glob:*",
                    "effect": "allow"
                },
                {
                    "action": "tool.use",
                    "resource": "grep:*",
                    "effect": "allow"
                },
                {
                    "action": "tool.use",
                    "resource": "question:*",
                    "effect": "allow"
                }
            ],
            "default_agent": "evidence-reviewer",
            "instructions": [".opencode/instructions/EVIDENCE_REVIEW.md"],
            "skills": {"paths": ["skills"]},
            "permission": {"skill": {"*": "deny", "using-superpowers": "deny"}},
            "plugin": [],
            "command": {},
            "mcp": {"fixture": {"enabled": False}, "burp": {
                "type": "remote", "url": "http://127.0.0.1:9876/mcp",
                "enabled": False, "oauth": False}},
            "tools": {"burp_*": False, "kali_*": False},
            "agent": {"evidence-reviewer": {
                "description": "Evidence reviewer: analyze approved local evidence, explain findings and prepare human review requests without active testing.",
                "mode": "primary", "prompt": "{file:prompts/agents/evidence-reviewer.txt}",
                "read": True, "write": False, "edit": False, "bash": False,
                "glob": True, "grep": True,
            }},
        }
        self.save_config()
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
                        BLOCKED_MARKER=str(self.blocked), REDTEAM_SKIP_PREREQ_CHECKS="0",
                        REDTEAM_SKIP_DOCKER_IMAGE_CHECKS="0")
        self.env.pop("REDTEAM_REF", None)

    def save_config(self):
        self.config.write_text(json.dumps(self.settings), encoding="utf-8")

    def run_installer(self, *args, cwd=None):
        result = subprocess.run(
            ["bash", str(self.source / "install.sh"), *map(str, args)],
            cwd=cwd or self.source, env=self.env,
            text=True, capture_output=True, timeout=30,
        )
        self.assertFalse(self.blocked.exists(), "unexpected Docker, network or tool invocation")
        return result

    def require_success(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_dry_run_does_not_write(self):
        result = self.run_installer("--dry-run", "--core-only", "opencode", self.target)
        self.require_success(result)
        self.assertFalse(self.target.exists())
        self.assertIn("Dry run complete", result.stdout)

    def test_dry_run_outside_checkout_does_not_clone(self):
        result = self.run_installer("--dry-run", "--core-only", "opencode",
                                    self.target, cwd=self.root)
        self.require_success(result)
        self.assertIn("https://github.com/rasinfosec/RedteamAgent.git", result.stdout)
        self.assertFalse(self.target.exists())

    def test_core_install_and_upgrade_preserve_local_data(self):
        self.require_success(self.run_installer("--core-only", "opencode", self.target))
        self.assertTrue((self.target / ".opencode/opencode.json").is_file())
        self.assertTrue((self.target / "scripts/check_opencode_context.py").is_file())
        self.assertFalse((self.target / "AGENTS.md").exists())
        self.assertFalse((self.target / ".opencode/plugins").exists())
        self.assertFalse((self.target / ".opencode/commands").exists())
        self.assertFalse((self.target / ".opencode/prompts/agents/operator.txt").exists())
        self.assertTrue((self.target / ".opencode/prompts/agents/evidence-reviewer.txt").exists())
        retained = [".env", "auth.json", "engagements/fixture.txt", "opencode-state/fixture.txt"]
        for item in retained:
            path = self.target / item
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("preserved synthetic data", encoding="utf-8")
        self.require_success(self.run_installer("--core-only", "opencode", self.target))
        for item in retained:
            self.assertEqual((self.target / item).read_text(), "preserved synthetic data")

    def test_invalid_permission_or_enabled_integration_rejected_before_install(self):
        self.settings["permission"]["skill"]["*"] = "allow"
        self.save_config()
        self.assertNotEqual(self.run_installer("--core-only", "opencode", self.target).returncode, 0)
        self.assertFalse(self.target.exists())
        self.settings["permission"]["skill"]["*"] = "deny"
        self.settings["mcp"]["fixture"]["enabled"] = True
        self.save_config()
        self.assertNotEqual(self.run_installer("--core-only", "opencode", self.target).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_remote_model_endpoint_rejected_in_local_baseline(self):
        self.settings["providers"]["ollama"]["settings"]["baseURL"] = "https://example.invalid/v1"
        self.save_config()
        self.assertNotEqual(self.run_installer("--core-only", "opencode", self.target).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_other_provider_policy_rejected_in_local_baseline(self):
        self.settings["policies"].append(
            {"action": "provider.use", "resource": "cloud-fixture", "effect": "allow"})
        self.save_config()
        self.assertNotEqual(self.run_installer("--core-only", "opencode", self.target).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_explicit_ollama_model_accepted_in_local_baseline(self):
        self.settings["model"] = "ollama/fixture-local"
        self.settings["small_model"] = "ollama/fixture-small"
        self.save_config()
        self.require_success(self.run_installer("--dry-run", "--core-only", "opencode", self.target))
        self.assertFalse(self.target.exists())

    def test_non_ollama_model_rejected_in_local_baseline(self):
        self.settings["model"] = "cloud-fixture/example"
        self.save_config()
        self.assertNotEqual(self.run_installer("--core-only", "opencode", self.target).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_burp_descriptor_rejects_non_loopback_endpoint(self):
        self.settings["mcp"]["burp"]["url"] = "http://192.0.2.1:9876/mcp"
        self.save_config()
        self.assertNotEqual(self.run_installer("--core-only", "opencode", self.target).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_burp_or_kali_tool_allow_rejected_before_install(self):
        for key in ("burp_*", "kali_*"):
            with self.subTest(key=key):
                self.settings["tools"][key] = True
                self.save_config()
                self.assertNotEqual(self.run_installer("--core-only", "opencode", self.target).returncode, 0)
                self.assertFalse(self.target.exists())
                self.settings["tools"][key] = False

    def test_kali_command_bridge_not_in_baseline(self):
        self.settings["mcp"]["kali"] = {"enabled": False}
        self.save_config()
        self.assertNotEqual(self.run_installer("--core-only", "opencode", self.target).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_missing_prompt_fails_dry_run(self):
        (self.agent / ".opencode/prompts/agents/evidence-reviewer.txt").unlink()
        self.assertNotEqual(self.run_installer("--dry-run", "--core-only", "opencode",
                                              self.target).returncode, 0)

    def test_reject_install_into_checkout(self):
        result = self.run_installer("--core-only", "opencode", self.source)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.config.exists())

    def test_older_client_rejected_before_install(self):
        (self.bin / "opencode").write_text("#!/bin/sh\necho 2.2.2\n", encoding="utf-8")
        self.assertNotEqual(self.run_installer("opencode", self.target).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_default_install_stays_review_only(self):
        self.require_success(self.run_installer("opencode", self.target))
        self.assertFalse((self.target / ".opencode/plugins").exists())
        self.assertFalse((self.target / ".opencode/commands").exists())

    def test_active_tool_policy_override_rejected(self):
        self.settings["policies"].append(
            {"action": "tool.use", "resource": "shell:*", "effect": "allow"})
        self.save_config()
        self.assertNotEqual(self.run_installer("opencode", self.target).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_legacy_agent_or_command_rejected(self):
        self.settings["agent"]["legacy"] = {"mode": "subagent"}
        self.save_config()
        self.assertNotEqual(self.run_installer("opencode", self.target).returncode, 0)
        self.assertFalse(self.target.exists())
        self.settings["agent"].pop("legacy")
        self.settings["command"]["legacy"] = {"template": "fixture"}
        self.save_config()
        self.assertNotEqual(self.run_installer("opencode", self.target).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_invalid_option_combinations(self):
        for args in (("--core-only", "docker"), ("--core-only", "--force", "opencode"),
                     ("claude",), ("codex",), ("docker",), ("--force", "opencode"),
                     ("--unsupported", "opencode")):
            self.assertEqual(self.run_installer(*args).returncode, 2)
        self.require_success(self.run_installer("--help"))


if __name__ == "__main__":
    unittest.main()
