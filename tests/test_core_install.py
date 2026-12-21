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
        self.env.pop("DOCKER_DEFAULT_PLATFORM", None)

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

    def configure_fake_docker(self, architecture, images=None):
        # Simulate only build metadata and installer bookkeeping; never run Docker.
        self.calls = self.root / "docker-calls.jsonl"
        self.images = self.root / "images.json"
        self.optional_setup = self.root / "optional-setup"
        self.images.write_text(json.dumps(images or {}))
        docker = self.bin / "docker"
        docker.write_text(r"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
calls = Path(os.environ["FAKE_DOCKER_CALLS"])
images = Path(os.environ["FAKE_DOCKER_IMAGES"])
with calls.open("a") as fp:
    fp.write(json.dumps(args) + "\n")
arch = os.environ["FAKE_DOCKER_ARCH"]
state = json.loads(images.read_text())
if args == ["--version"]:
    print("Docker fixture")
elif args == ["info"]:
    print("Docker daemon fixture")
elif args == ["info", "--format", "{{.OSType}}/{{.Architecture}}"]:
    print("linux/" + arch)
elif args[:2] == ["image", "inspect"]:
    if args[-1] not in state:
        sys.exit(1)
    if "--format" in args:
        print(state[args[-1]])
elif args[0] == "pull":
    state[args[-1]] = os.environ.get("FAKE_BUILD_PLATFORM", os.environ["DOCKER_DEFAULT_PLATFORM"])
    images.write_text(json.dumps(state))
elif args[:2] == ["compose", "build"]:
    tags = {"kali-redteam": "kali-redteam:latest", "mitmproxy": "redteam-proxy:latest",
            "metasploit": "redteam-metasploit:latest"}
    state[tags[args[-1]]] = os.environ.get("FAKE_BUILD_PLATFORM", os.environ["DOCKER_DEFAULT_PLATFORM"])
    images.write_text(json.dumps(state))
else:
    Path(os.environ["BLOCKED_MARKER"]).touch()
    sys.exit(99)
""", encoding="utf-8")
        docker.chmod(0o755)
        (self.agent / "docker").mkdir()
        (self.agent / "scripts/lib").mkdir()
        (self.agent / "scripts/lib/container.sh").write_text(
            'check_images() { return 0; }\nrun_tool() { [ "$*" = "echo ok" ]; }\n')
        (self.agent / "scripts/install_metasploit_mcp.sh").write_text(
            '#!/bin/sh\n: > "$FAKE_OPTIONAL_SETUP"\n')
        self.env.update(FAKE_DOCKER_CALLS=str(self.calls), FAKE_DOCKER_IMAGES=str(self.images),
                        FAKE_DOCKER_ARCH=architecture, FAKE_OPTIONAL_SETUP=str(self.optional_setup))

    def docker_calls(self):
        return [json.loads(line) for line in self.calls.read_text().splitlines()]

    def test_arm64_builds_native_core_and_skips_optional_amd64_setup(self):
        self.configure_fake_docker("aarch64")
        result = self.run_installer("opencode", self.target)
        self.require_success(result)
        images = json.loads(self.images.read_text())
        self.assertEqual(images, {"projectdiscovery/katana:latest": "linux/arm64",
                                  "kali-redteam:latest": "linux/arm64",
                                  "redteam-proxy:latest": "linux/arm64"})
        self.assertFalse(self.optional_setup.exists())
        self.assertFalse(any("metasploit" in args for args in self.docker_calls()))
        self.assertIn("All 3 core images verified (linux/arm64)", result.stdout)

    def test_arm64_rebuilds_cached_non_native_image(self):
        self.configure_fake_docker("arm64", {
            "projectdiscovery/katana:latest": "linux/arm64",
            "kali-redteam:latest": "linux/amd64",
            "redteam-proxy:latest": "linux/arm64",
            "redteam-metasploit:latest": "linux/amd64"})
        self.require_success(self.run_installer("opencode", self.target))
        self.assertIn(["compose", "build", "kali-redteam"], self.docker_calls())
        self.assertFalse(any("metasploit" in args for args in self.docker_calls()))
        self.assertEqual(json.loads(self.images.read_text())["kali-redteam:latest"], "linux/arm64")
        self.assertFalse(self.optional_setup.exists())

    def test_force_rebuild_arm64_still_skips_optional_msf(self):
        self.configure_fake_docker("aarch64")
        self.require_success(self.run_installer("--force", "opencode", self.target))
        self.assertIn(["compose", "build", "--no-cache", "kali-redteam"], self.docker_calls())
        self.assertFalse(any("metasploit" in args for args in self.docker_calls()))
        self.assertFalse(self.optional_setup.exists())

    def test_amd64_keeps_existing_native_optional_behavior(self):
        self.configure_fake_docker("x86_64", {
            "projectdiscovery/katana:latest": "linux/amd64",
            "kali-redteam:latest": "linux/amd64",
            "redteam-proxy:latest": "linux/amd64",
            "redteam-metasploit:latest": "linux/amd64"})
        result = self.run_installer("opencode", self.target)
        self.require_success(result)
        self.assertTrue(self.optional_setup.exists())
        self.assertFalse(any(args[:2] == ["compose", "build"] for args in self.docker_calls()))
        self.assertIn("All 4 images verified (linux/amd64)", result.stdout)

    def test_conflicting_default_platform_rejected_before_install(self):
        self.configure_fake_docker("aarch64")
        self.env["DOCKER_DEFAULT_PLATFORM"] = "linux/amd64"
        result = self.run_installer("opencode", self.target)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DOCKER_DEFAULT_PLATFORM conflicts", result.stdout + result.stderr)
        self.assertFalse(self.target.exists())
        self.assertFalse(self.optional_setup.exists())
        self.assertFalse(any(args[:2] == ["compose", "build"] for args in self.docker_calls()))

    def test_verification_rejects_wrong_architecture_even_after_successful_build(self):
        self.configure_fake_docker("arm64")
        self.env["FAKE_BUILD_PLATFORM"] = "linux/amd64"
        result = self.run_installer("opencode", self.target)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing or is not linux/arm64", result.stdout + result.stderr)
        self.assertFalse(self.optional_setup.exists())

    def test_unsupported_docker_architecture_rejected(self):
        self.configure_fake_docker("riscv64")
        result = self.run_installer("opencode", self.target)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.target.exists())

    def test_invalid_option_combinations(self):
        for args in (("--core-only", "docker"), ("--core-only", "--force", "opencode"),
                     ("--unsupported", "opencode")):
            self.assertEqual(self.run_installer(*args).returncode, 2)
        self.require_success(self.run_installer("--help"))


if __name__ == "__main__":
    unittest.main()
