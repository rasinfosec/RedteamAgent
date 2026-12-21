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
            "opencode": "#!/bin/sh\necho fixture-version\n",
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
        write(self.agent / ".opencode/instructions/INSTRUCTIONS.md", "Synthetic global rules.\n")
        write(self.agent / ".opencode/prompts/agents/operator.txt",
              "Skill bodies and the reference index are not global instructions.\n")
        write(self.agent / ".opencode/prompts/agents/helper.txt", "Synthetic helper.\n")
        write(self.agent / "skills/example/SKILL.md", "---\nname: example\ndescription: Fixture.\n---\n")
        write(self.agent / ".env.example", "EXAMPLE=fixture\n")
        self.config = self.agent / ".opencode/opencode.json"
        self.settings = {
            "providers": {"ollama": {"settings": {"baseURL": "http://127.0.0.1:11434/v1"}}},
            "policies": [{"action": "provider.use", "resource": "*", "effect": "deny"},
                         {"action": "provider.use", "resource": "ollama", "effect": "allow"}],
            "instructions": [".opencode/instructions/INSTRUCTIONS.md"],
            "skills": {"paths": ["skills"]},
            "permission": {"skill": {"*": "ask", "using-superpowers": "deny"}},
            "mcp": {"fixture": {"enabled": False}, "burp": {
                "type": "remote", "url": "http://127.0.0.1:9876/mcp",
                "enabled": False, "oauth": False}},
            "tools": {"burp_*": False, "kali_*": False},
            "agent": {"helper": {"mode": "subagent"}},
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
        self.settings["permission"]["skill"]["*"] = "ask"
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
        (self.agent / ".opencode/prompts/agents/helper.txt").unlink()
        self.assertNotEqual(self.run_installer("--dry-run", "--core-only", "opencode",
                                              self.target).returncode, 0)

    def test_reject_install_into_checkout(self):
        result = self.run_installer("--core-only", "opencode", self.source)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.config.exists())

    def test_invalid_option_combinations(self):
        for args in (("--core-only", "docker"), ("--core-only", "--force", "opencode"),
                     ("--unsupported", "opencode")):
            self.assertEqual(self.run_installer(*args).returncode, 2)
        self.require_success(self.run_installer("--help"))


if __name__ == "__main__":
    unittest.main()
