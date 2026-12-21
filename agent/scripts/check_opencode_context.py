#!/usr/bin/env python3
"""Check the repository's lightweight configuration without executing a model or tool."""
import json
from pathlib import Path
import sys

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

    require(config.get("instructions") == [GLOBAL_RULES],
            "the explicit instruction list must contain only the reviewed global rules")
    require(config.get("skills", {}).get("paths") == ["skills"],
            "project-relative skill discovery is not configured")
    permission = config.get("permission", {}).get("skill", {})
    require(permission.get("*") == "ask", "skill loading must require approval")
    require(permission.get("using-superpowers") == "deny", "existing deny rule was removed")
    require(all(server.get("enabled") is False for server in config.get("mcp", {}).values()),
            "the checked-in baseline must not enable an MCP server")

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
    print("PASS: baseline MCP servers disabled; skill approval and deny rules present")
    print("Static project configuration only. Check effective client permissions and context"
          " on the installed OpenCode version before use.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
