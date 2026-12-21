#!/usr/bin/env python3
"""Check the repository's lightweight configuration without executing a model or tool."""
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".opencode" / "opencode.json"
GLOBAL_RULES = ".opencode/instructions/INSTRUCTIONS.md"


def require(condition, message):
    if not condition:
        raise SystemExit(f"FAIL: {message}")


def main():
    try:
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"FAIL: cannot read configuration: {exc}") from exc

    require(config.get("providers") == {
                "ollama": {"settings": {"baseURL": "http://127.0.0.1:11434/v1"}}},
            "the local baseline must configure only the loopback Ollama endpoint")
    require(config.get("policies") == [
                {"action": "provider.use", "resource": "*", "effect": "deny"},
                {"action": "provider.use", "resource": "ollama", "effect": "allow"}],
            "the local baseline must deny all providers except Ollama")
    for field in ("model", "small_model"):
        value = config.get(field)
        require(value is None or (isinstance(value, str) and
                                  value.startswith("ollama/") and len(value) > len("ollama/")),
                f"{field} must be omitted or select an explicit Ollama model")

    require(config.get("instructions") == [GLOBAL_RULES],
            "the explicit instruction list must contain only the reviewed global rules")
    require(config.get("skills", {}).get("paths") == ["skills"],
            "project-relative skill discovery is not configured")
    permission = config.get("permission", {}).get("skill", {})
    require(permission.get("*") == "ask", "skill loading must require approval")
    require(permission.get("using-superpowers") == "deny", "existing deny rule was removed")
    servers = config.get("mcp", {})
    require(isinstance(servers, dict) and
            all(isinstance(server, dict) and server.get("enabled") is False
                for server in servers.values()),
            "the checked-in V1 baseline must not enable an MCP server")
    burp = servers.get("burp", {})
    require(burp.get("type") == "remote", "the dormant Burp descriptor is missing")
    require(isinstance(burp.get("url"), str), "the dormant Burp endpoint must be a string")
    try:
        url = urlsplit(burp.get("url", ""))
        port = url.port
    except (TypeError, ValueError):
        raise SystemExit("FAIL: invalid dormant Burp endpoint")
    require(url.scheme in ("http", "https") and url.hostname in ("127.0.0.1", "::1")
            and port is not None and not url.username and not url.password
            and not url.query and not url.fragment,
            "the dormant Burp descriptor must use an explicit loopback endpoint without credentials")
    require("kali" not in servers, "do not add an unrestricted Kali command bridge to the baseline")
    tools = config.get("tools", {})
    require(isinstance(tools, dict) and
            tools.get("burp_*") is False and tools.get("kali_*") is False,
            "the baseline must retain the Burp and Kali tool-deny entries")

    global_path = ROOT / GLOBAL_RULES
    require(global_path.is_file(), "the global rules file is missing")
    skill_files = sorted((ROOT / "skills").glob("*/SKILL.md"))
    require(bool(skill_files), "the skills directory is missing or empty")
    operator = ROOT / ".opencode/prompts/agents/operator.txt"
    require(operator.is_file(), "the OpenCode operator prompt is missing")
    prompt = operator.read_text(encoding="utf-8")
    require("Skill bodies and the reference index are not global instructions" in prompt,
            "the operator still assumes preloaded skill bodies")

    # Shared prompt sources exist in a checkout, not in the installed OpenCode runtime.
    core_file = ROOT / "operator-core.md"
    if core_file.is_file():
        core = core_file.read_text(encoding="utf-8").strip()
        for relative in (".opencode/prompts/agents/operator.txt", "AGENTS.md", "CLAUDE.md"):
            generated = ROOT / relative
            require(generated.is_file() and core in generated.read_text(encoding="utf-8"),
                    f"shared prompt does not match {relative}")

    print(f"PASS: one explicit global instructions file ({global_path.stat().st_size:,} bytes)")
    print(f"PASS: {len(skill_files)} skill files are not explicitly preloaded")
    print("PASS: baseline MCP servers disabled; Burp loopback descriptor and tool-deny entries verified")
    print("PASS: skill approval and deny rules present")
    print("PASS: loopback Ollama endpoint and Ollama-only provider policy present")
    print("Review the running Ollama server's cloud-disable setting separately.")
    print("Static project configuration only. Check effective client permissions and context"
          " on the installed OpenCode version before use.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
