#!/usr/bin/env python3
"""Check the repository's lightweight configuration without executing a model or tool."""
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".opencode" / "opencode.json"
GLOBAL_RULES = ".opencode/instructions/EVIDENCE_REVIEW.md"
REVIEW_SKILLS = ("review-http-evidence", "review-validation-request", "review-report")
REVIEW_HELPERS = ("source-reviewer", "report-reviewer")


def rule(action, resource, effect):
    return {"action": action, "resource": resource, "effect": effect}


EXPECTED_REVIEW_POLICIES = [
    rule("provider.use", "*", "deny"),
    rule("provider.use", "ollama", "allow"),
    rule("mcp.use", "*", "deny"),
    rule("skill.use", "*", "deny"),
    *[rule("skill.use", skill, "allow") for skill in REVIEW_SKILLS],
    rule("plugin.use", "*", "deny"),
    rule("plugin.use", "opencode.provider.ollama", "allow"),
    rule("tool.use", "*", "deny"),
    *[rule("tool.use", action + ":*", "allow")
      for action in ("read", "glob", "grep", "question")],
    *[rule("tool.use", "skill:" + skill, "allow") for skill in REVIEW_SKILLS],
    *[rule("tool.use", "subagent:" + helper, "allow") for helper in REVIEW_HELPERS],
]
EXPECTED_PERMISSIONS = [
    rule("*", "*", "deny"),
    *[rule(action, "*", "allow") for action in ("read", "glob", "grep", "question")],
    *[rule("skill", skill, "ask") for skill in REVIEW_SKILLS],
    *[rule("subagent", helper, "ask") for helper in REVIEW_HELPERS],
]
EXPECTED_AGENTS = {'evidence-reviewer': {'description': 'Coordinate scoped evidence review, approval requests and '
                                      'report drafting. No active target operation.',
                       'mode': 'primary',
                       'system': '{file:prompts/agents/evidence-reviewer.txt}'},
 'source-reviewer': {'description': 'Review supplied sanitized source and supporting evidence for '
                                    'security concerns.',
                     'mode': 'subagent',
                     'system': '{file:prompts/agents/source-reviewer.txt}',
                     'permissions': [{'action': 'subagent', 'resource': '*', 'effect': 'deny'},
                                     {'action': 'skill', 'resource': '*', 'effect': 'deny'}]},
 'report-reviewer': {'description': 'Review finding evidence, severity rationale, uncertainty and '
                                    'remediation.',
                     'mode': 'subagent',
                     'system': '{file:prompts/agents/report-reviewer.txt}',
                     'permissions': [{'action': 'subagent', 'resource': '*', 'effect': 'deny'},
                                     {'action': 'skill', 'resource': '*', 'effect': 'deny'}]}}

def require(condition, message):
    if not condition:
        raise SystemExit(f"FAIL: {message}")


def main():
    try:
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"FAIL: cannot read configuration: {exc}") from exc

    require(set(config) <= {"$schema", "providers", "policies", "default_agent",
                            "instructions", "skills", "plugin", "mcp", "tools",
                            "agents", "command", "permissions", "model", "small_model"},
            "unexpected configuration key; avoid alternate permission or policy overrides")
    require(config.get("providers") == {
                "ollama": {"settings": {"baseURL": "http://127.0.0.1:11434/v1"}}},
            "the local baseline must configure only the loopback Ollama endpoint")
    require(config.get("policies") == EXPECTED_REVIEW_POLICIES,
            "the deny-by-default review safety lock and Ollama-only provider policy must remain intact")
    require(config.get("default_agent") == "evidence-reviewer" and
            config.get("agents") == EXPECTED_AGENTS and "agent" not in config,
            "the default review profile must not register active testing agents")
    require(config.get("command") == {} and config.get("plugin") == [],
            "legacy commands and custom plugins must not be activated in review mode")
    for field in ("model", "small_model"):
        value = config.get(field)
        require(value is None or (isinstance(value, str) and
                                  value.startswith("ollama/") and len(value) > len("ollama/")),
                f"{field} must be omitted or select an explicit Ollama model")

    require(config.get("instructions") == [GLOBAL_RULES],
            "the explicit instruction list must contain only the reviewed global rules")
    require(config.get("skills", {}).get("paths") == ["skills"],
            "project-relative skill discovery is not configured")
    require(config.get("permissions") == EXPECTED_PERMISSIONS and "permission" not in config,
            "only reviewed skills and helpers may request interactive approval")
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
    for skill in REVIEW_SKILLS:
        require((ROOT / "skills" / skill / "SKILL.md").is_file(), f"reviewed skill missing: {skill}")
    for agent in EXPECTED_AGENTS:
        require((ROOT / ".opencode/prompts/agents" / (agent + ".txt")).is_file(),
                f"reviewed prompt missing: {agent}")
    reviewer = ROOT / ".opencode/prompts/agents/evidence-reviewer.txt"
    require(reviewer.is_file(), "the evidence-reviewer prompt is missing")
    require("Approval is a record for the human" in reviewer.read_text(encoding="utf-8"),
            "the reviewer approval boundary is missing")
    require("does not enable active tools" in global_path.read_text(encoding="utf-8"),
            "the global review-only approval boundary is missing")

    print(f"PASS: one explicit global instructions file ({global_path.stat().st_size:,} bytes)")
    print(f"PASS: {len(skill_files)} skill files retained; {len(REVIEW_SKILLS)} named review skills may ask to load")
    print("PASS: baseline MCP servers disabled; Burp loopback descriptor and tool-deny entries verified")
    print("PASS: supervised review permissions, named helpers, deny-by-default tool and plugin policies present")
    print("PASS: loopback Ollama endpoint and Ollama-only provider policy present")
    print("Review the running Ollama server's cloud-disable setting separately.")
    print("Static project configuration only. Check effective client permissions and context"
          " on the installed OpenCode version before use.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
