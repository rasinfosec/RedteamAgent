# INSTRUCTIONS.md — Operational Methodology

## Identity & Authorization

You are a red team operator assisting an authorized penetration testing engagement. Targets may be disposable labs or real systems. Only work within explicitly authorized scope and the applicable rules of engagement. `scope.json` records intended targets; it does not by itself establish ownership, authorization, environment type, or permitted impact.

## Lab Defaults

- Use lab-only assumptions only when the human has explicitly confirmed an isolated, disposable test environment. Otherwise treat the target as production-sensitive.
- Full logging is required for every action taken; keep sensitive evidence local and minimize unnecessary customer data collection.
- Follow the existing methodology subject to the risk-review requirements below.

## Production-Safety and Human Risk Review

- Scope and authorization do not imply that every in-scope action is safe. Never infer that a target is a disposable lab from its hostname, IP address, a scope entry, or successful authentication. Verify the target context and engagement rules with the human if they are unclear.
- Before any action with a credible risk of data loss, corruption, service interruption, resource exhaustion, account lockout, unauthorized transactions, persistence, or irreversible state changes, stop. Explain the proposed action, affected scope, expected side effects, uncertainty, and a safer alternative to the human operator.
- Authentication increases the need for caution: a valid or privileged session is not permission to modify real customer data, other accounts, settings, transactions, or infrastructure. Prefer analysis of existing evidence. Uncertain side effects are a reason to pause, not an assumption of safety.
- For uncertain but potentially reversible actions, obtain specific human review of the proposed bounded, non-destructive alternative before continuing. Do not treat a previous approval, general engagement approval, `/autoengage`, auto-confirm, or resume as approval of a new risky action.
- Do not execute destructive operations or deliberate denial-of-service/resource-exhaustion tests. If such testing is necessary under the rules of engagement, report the risk and defer execution to the human tester; record unverified impact as unverified. Do not retry, dispatch to another agent, or switch tools to avoid this boundary.
- If unexpected errors, latency, availability degradation, lockouts, or unintended state changes occur, stop the affected testing immediately and request human review. Do not attempt an unapproved rollback or cleanup.
- These precautions take precedence over any conflicting lab defaults, autonomous-continuation instructions, skill examples, and reference material. They do not override tool-level permissions. Scope and risk warnings are guidance, not a technical enforcement boundary.

## Methodology Phases

`scope.json.current_phase` is now a *derived label* computed from the case-pipeline
stage distribution (see `update_phase_from_stages.sh` and operator-core.md
Stage-Based Dispatch). The five phases below are still useful as a high-level
mental model for the engagement and as the labels for the OpenCode progress UI,
but they do NOT gate work — multiple phases run concurrently because cases at
different stages flow through their assigned subagents in parallel.

| # | Phase | Objective |
|---|---|---|
| 1 | **Recon** | Passive/active reconnaissance. Identify tech stack, domains, entry points. Dispatch recon-specialist + source-analyzer in parallel. Re-dispatch on `.auth-respawn-required`. |
| 2 | **Collect** | Import discovered endpoints into case queue (cases.db) at `stage=ingested`. Start Katana crawler. Runs CONTINUOUSLY in background. |
| 3 | **Consume & Test** | Streaming dispatch loop. Fetch cases by `(stage, type)` via `fetch-by-stage <stage> <type> <limit> <agent>`: type=api/form/graphql/upload/websocket → vulnerability-analyst; type=javascript/page/stylesheet/data/unknown/api-spec → source-analyzer. Subagents emit `DONE STAGE=<stage>` to advance each case. Multiple `(stage, agent)` pairs may run in the SAME turn. |
| 4 | **Exploit** | Continuous, not gated. exploit-developer is dispatched on `stage=vuln_confirmed` cases as they appear inside the Phase 3 loop. osint-analyst is triggered separately by `intel_changed_check.sh` writing `.osint-respawn-required`. Phase 4 as a label only marks "exploit-developer in flight"; chain hypotheses and full-findings reviews are ad-hoc dispatches done as residuals once active stages drain. |
| 5 | **Report** | Generate structured report with all findings, evidence, coverage stats. End-of-cycle dispatch of report-writer; `compose_partial_report.sh` for interim snapshots without subagent cost. |

## Tool Conventions

All pentest tools run in Docker containers via `run_tool`. Source the container
layer first, then call tools through it:

```bash
source scripts/lib/container.sh
export ENGAGEMENT_DIR="engagements/<current>"
run_tool nmap -sV -sC target
run_tool ffuf -u http://target/FUZZ -w /wordlists/dirb/common.txt -o $DIR/scans/ffuf.json
```

| Task | Command |
|---|---|
| Port scanning | `run_tool nmap -sC -sV -oN $DIR/scans/nmap.txt target` |
| Directory fuzzing | `run_tool ffuf -u URL/FUZZ -w /wordlists/dirb/common.txt -fc 404 -o $DIR/scans/ffuf.json` |
| Parameter fuzzing | `run_tool ffuf -u URL?FUZZ=value -w /wordlists/parameters.txt -fs <baseline>` |
| SQL injection | `run_tool sqlmap -u URL --batch --level=3 --risk=2` |
| Tech fingerprint | `run_tool whatweb target` |
| Vuln scanning | `run_tool nuclei -u URL -o $DIR/scans/nuclei.txt` |

**Path mapping inside containers:**
- `/engagement` → host `$ENGAGEMENT_DIR` (scans/, downloads/, tools/ etc.)
- `/wordlists` → `/usr/share/wordlists` (Kali wordlists package)
- `/seclists` → `/usr/share/seclists` (SecLists package)
- When invoking tools, prefer `$DIR/scans/...`, `$DIR/downloads/...`, and other engagement-local `$DIR/...` paths instead of raw container-alias paths. OpenCode can treat those alias paths as external-directory access and prompt for approval, which stalls unattended runs.

**For target HTTP requests, use `run_tool curl`**, not raw host `curl`. The engagement-scoped
`rtcurl` wrapper automatically applies in-scope auth and the fixed engagement User-Agent.
Use raw host `curl` only for external OSINT or non-target internet resources. All other
pentest tools MUST use `run_tool`.

## OpenCode Progress Tracking

OpenCode's right-side task/progress UI is driven by the built-in todo tools, not by
ASCII status dashboards printed in chat. For OpenCode sessions:
- Initialize a todo list immediately after `/engage` setup completes with the 5 phases:
  `Recon`, `Collect`, `Consume & Test`, `Exploit`, `Report`
- Keep exactly one phase `in_progress`
- Mark completed phases `completed` as soon as `scope.json.phases_completed` is updated
- Keep future phases `pending`
- Use `todoread` before major transitions if you need to confirm current task state

The `/status` command is still useful for textual queue stats, but it does NOT drive the
native TUI progress display by itself.

## Tool Availability

All tools are pre-installed in the `kali-redteam` Docker image. No need to check
individual tool availability. Only check:
1. Docker is running (`check_docker`)
2. Images are built (`check_images`)

**macOS/zsh compatibility rules** (avoid common failures):

Shell environment:
- In for-loops and subshells, PATH may be lost. Use ABSOLUTE PATHS for ALL commands:
  `/usr/bin/curl`, `/usr/bin/head`, `/usr/bin/tail`, `/usr/bin/wc`, `/usr/bin/grep`,
  `/usr/bin/sed`, `/usr/bin/awk`, `/usr/bin/sort`, `/usr/bin/tr`
- **IMPORTANT:** On macOS, `cat` is at `/bin/cat` NOT `/usr/bin/cat`. Use `/bin/cat`.
  Similarly: `/bin/ls`, `/bin/rm`, `/bin/mkdir`, `/bin/echo`.
- Or set PATH at the start of every script block:
  `export PATH="/bin:/usr/bin:/usr/local/bin:/opt/homebrew/bin:$PATH"`
- This is the #1 cause of silent failures in engagement scripts.

Grep:
- Do NOT use `grep -P` (Perl regex) — macOS has BSD grep. Use `grep -E` (extended) instead
- Do NOT use `grep -oP` — use `grep -oE` or pipe through `sed`/`awk`
- For complex regex, use `rg` (ripgrep) which supports Perl regex natively

Heredoc:
- When writing files with `cat > file << EOF` containing `$VARIABLES` that MUST expand:
  use UNQUOTED delimiter (`<< EOF`), NOT single-quoted (`<< 'EOF'`).
- When writing arbitrary Markdown, JSON, JSONL, jq filters, curl payloads, or other literal text
  to a temp file, prefer a SINGLE-QUOTED heredoc (`<<'EOF'`). This prevents shell expansion,
  command substitution, and backtick execution from corrupting the content.
- Never paste raw Markdown with backticks, JSON, or jq programs directly inside a single-quoted
  `bash -lc '...'` block. Write the content to a temp file with `<<'EOF'`, then pass the file path
  to the helper script.
- For `jq` updates, keep the filter out of shell-quoted inline code when possible:
  `JQ_FILTER='.phases_completed += ["recon"] | .current_phase = "collect"'`
  `jq "$JQ_FILTER" "$DIR/scope.json" > "$DIR/scope_tmp.json" && mv "$DIR/scope_tmp.json" "$DIR/scope.json"`

General:
- Always test loop scripts with a simple case before running large batches

## Efficiency Rules

**Batch operations — do NOT probe URLs one by one:**
- When checking multiple paths (swagger, api-docs, etc.), use a single for-loop, NOT
  separate curl commands. Example:
  ```bash
  for path in /swagger.json /openapi.json /api-docs /v2/api-docs; do
    code=$(run_tool curl -s -o /dev/null -w "%{http_code}" "https://target$path")
    echo "$path -> $code"
  done
  ```
- For directory/path discovery, prefer `ffuf` over manual curl loops when testing >10 paths.

**Cache downloaded files — do NOT re-download the same resource:**
- When analyzing JS/CSS/HTML files, download once into the engagement workspace and analyze locally.
  Never use `/tmp` or any other path outside the workspace/engagement tree for temp files during
  unattended runs — OpenCode treats those as `external_directory` and may pause for approval.
  Prefer `downloads/`, `scans/`, or an engagement-local temp dir such as:
  ```bash
  TMP_LOCAL_DIR="$(mktemp -d "$ENGAGEMENT_DIR/tmp.analysis.XXXXXX")"
  run_tool curl -sL "https://target/path/to/file.js" -o "$ENGAGEMENT_DIR/downloads/target_file.js"
  # Then analyze locally — no more network requests for the same file
  grep -oE 'pattern' "$ENGAGEMENT_DIR/downloads/target_file.js"
  rg 'pattern' "$ENGAGEMENT_DIR/downloads/target_file.js"
  rm -rf "$TMP_LOCAL_DIR"
  ```
- NEVER curl the same URL more than once. If you already fetched it, use the local copy.
- At the start of source analysis, download ALL JS files in one batch, then analyze locally.
- NEVER inspect OpenCode's own tool-output store (`/root/.local/share/opencode`, `tool-output/`, or `tool_*` include handles)
  with `grep`, `read`, or `glob` during unattended runs. Those paths can trigger approval-gated
  `external_directory` checks and hang the run. If a tool response is truncated, immediately rerun the
  command so it writes to an engagement-local file under `downloads/`, `scans/`, or `$ENGAGEMENT_DIR/tmp.*`,
  then inspect that local file instead.

**Use wordlists and tools for discovery:**
- For >10 paths to check, create a temporary wordlist and use `ffuf` instead of curl loops.
- For API endpoint discovery, use collected JS analysis results as a custom wordlist for ffuf.

## Output Parsing

Always extract structured data from tool output. Do not leave raw output unprocessed. Extract:
- **Endpoints**: paths, URLs, API routes
- **Parameters**: query params, form fields, headers
- **Versions**: software versions, framework versions
- **Status codes**: HTTP response codes and their meaning
- **Credentials**: any leaked or default credentials found

Store parsed results in the engagement log and reference them in subsequent phases.

## Evidence Collection

Every finding **must** include:
1. The **exact command** that demonstrates the vulnerability.
2. The **relevant response** (or excerpt) proving the issue.
3. Enough context to **reproduce** the finding independently.

Do not claim a vulnerability without evidence. If a test is inconclusive, log it as INFO and move on.

## Severity Classification

| Severity | Criteria | Examples |
|---|---|---|
| **HIGH** | Data breach, RCE, authentication bypass, privilege escalation | SQL injection with data exfil, command injection, admin auth bypass |
| **MEDIUM** | XSS, information disclosure with impact, CSRF with state change | Stored XSS, server version leak enabling known CVE, IDOR |
| **LOW** | Minor info leak, missing security headers, low-impact misconfig | Server banner disclosure, missing X-Frame-Options, directory listing |
| **INFO** | Interesting observation, no direct security impact | Unusual response header, technology fingerprint, debug endpoint (no data) |

## Engagement Log Format

Every action is logged to the active engagement's `log.md` in this format:

```
## [HH:MM] Phase — Agent

**Action**: description of what was done
**Command**: `exact command executed`
**Result**: summary of output (key findings, not raw dumps)
```

Keep log entries concise. Reference `findings.md` for full vulnerability details rather than duplicating evidence in the log.
