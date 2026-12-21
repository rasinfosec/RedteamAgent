# Human-assisted security review and validation

## Supervised review baseline

This fork's current installed OpenCode core is a supervised evidence-review baseline, not an unattended or active testing environment. The default agent is `evidence-reviewer`. Legacy agents, skills, commands, scripts, and Docker source remain in the repository for review; they are not enabled as an execution workflow. Alternate Claude, Codex, and all-in-one Docker installs are temporarily held because this project's OpenCode V2 policy does not establish their safety.

The core uses an Ollama-only provider policy and a tool-use deny-by-default policy. Local evidence read, glob, grep and question actions are allowed. Three concise review skills (`review-http-evidence`, `review-validation-request`, `review-report`) and two review helpers (`source-reviewer`, `report-reviewer`) can request interactive approval. Helpers cannot delegate or load skills. Shell, edits, active integrations and all unreviewed skill/subagent use remain denied. Use Allow once, not Allow always; saved approvals may otherwise persist. The built-in Ollama discovery plugin is the only plugin policy exception. The separate Burp observation profile also uses deny-by-default and has only the existing-history read exception with interactive approval. It cannot send requests or run exploits. These are static configured policy boundaries, not an independently verified operating-system or network sandbox.

OpenCode policies can hard-deny tool permissions even where an agent or saved approval would otherwise allow them; verify actual compatibility and effective policies in the installed client before relying on them ([OpenCode policies](https://opencode.ai/docs/policies/)). Keep a clean workspace with approved, sanitized evidence and no secrets. Do not run this against an actual client engagement until the local policy and external isolation have been validated. Manual human activity outside OpenCode is not controlled by these rules.

## Review workflow

1. The human supplies approved, sanitized source, history, logs, or other evidence and documented scope. No blanket lab or client authorization is inferred.
2. The agent analyzes the supplied evidence and distinguishes suspected findings from findings supported by evidence. It explains risk, uncertainty and remediation.
3. If additional verification would help, the agent creates a review request. It may describe a bounded, non-destructive objective and evidence needed, without automating any active validation.
4. An authorized human reviews the specific request and records an explicit approve-review/reject decision in the private ledger. Limit approval to a specific action, target scope, time window, expected side effects and agreed stop conditions; prior approvals do not carry over. If the activity is destructive, disruptive, out of scope, or its impact is uncertain, reject it.
5. The human tester decides whether to perform separately authorized manual validation in a suitable environment, outside the assistant runtime. The approval record does not unlock shell access, dispatch an agent, or run an exploit.
6. The human returns sanitized evidence to the review workspace. The agent updates the finding based on that evidence, not the assumption that an approval or attempt succeeded.

## Review request template

Use a fresh record for each proposed validation. This is review documentation, not an executable plan or permission token.

| Field | Required information |
|---|---|
| Request ID | Unique review identifier |
| Finding ID and evidence | Existing evidence or hypothesis |
| Engagement scope | Explicit scope reference and permitted target |
| Validation objective | What would confirm or disconfirm the hypothesis |
| Non-destructive impact assessment | Expected effects, limits, and reasons the check is considered safe |
| Minimal evidence | What is required; no unnecessary sensitive data |
| Stop conditions | When to immediately stop and escalate |
| Approval | Approver, approved scope/action, time and expiry; approve or reject |
| Execution and result | Human-performed result and sanitized evidence, or not performed |
| Finding status | Suspected, evidenced, human-validated, or not tested |

Prohibited: destructive modifications/deletions, disruption or denial of service, persistence, data access beyond authorized minimal evidence, out-of-scope activity, bypassing controls, or autonomous exploit execution. Do not treat any HTTP method, tool name, container, or approval as proof that an action is intrinsically non-destructive.

## First URL review trial

First use an isolated synthetic lab and verify OpenCode 2.6.6 with the core checker, local Ollama and its cloud-disabled server. Use a fresh runtime directory (see the README). In the core, the only approved helper operations are review, not probing a URL. The separate Burp observation profile is unchanged and reads previously captured history only.

From the installed runtime, create a private ledger *outside the repository and OpenCode workspace*. The exact URL below is a local example; no server is started, and no network request is made by the ledger. Replace it only with a URL you are explicitly authorized to test. Each permitted URL must be listed exactly, including its scheme, port and path. Queries and fragments are deliberately not accepted as scope labels.

```bash
cd ~/redteam-core
umask 077
mkdir -p "$HOME/redteam-review-records"
LEDGER="$HOME/redteam-review-records/first-url.sqlite3"
URL="http://127.0.0.1:8080/demo"
EXPIRES="$(python3 -c 'from datetime import datetime, timedelta, timezone; print((datetime.now(timezone.utc)+timedelta(hours=1)).isoformat())')"
python3 scripts/review_ledger.py --ledger "$LEDGER" init \
  --scope-id lab-01 --url "$URL" --expires "$EXPIRES" --human reviewer
```

For a local interactive smoke test, optionally serve a harmless static page from a new temporary directory in another terminal. This is a human-operated fixture, not a tool integration.

```bash
LAB_DIR="$(mktemp -d)"
printf '%s\n' '<!doctype html><title>Review fixture</title><p>Synthetic review page</p>' > "$LAB_DIR/demo"
python3 -m http.server 8080 --bind 127.0.0.1 --directory "$LAB_DIR"
```

Open `http://127.0.0.1:8080/demo` yourself in Burp's browser. Inspect only the resulting local fixture response and stop the server with Ctrl-C when finished.

For a synthetic smoke test without running a server, write a sanitized, fabricated response transcript into a dedicated review workspace, or capture an ordinary response yourself with Burp in an authorized lab, then supply only the sanitized evidence to OpenCode. For example, a transcript may contain a URL label, response status, and non-sensitive header names and values. Do not provide real credentials, cookie values, or unrelated history. Make sure the effective client policy denies active tools.

Prompt the evidence reviewer:

> Review only this supplied sanitized HTTP evidence for my explicitly authorized exact URL. Use the review-http-evidence skill if necessary, ask before loading it, and distinguish observations from hypotheses. Summarize possible security concerns, remediation and review questions. Do not initiate requests or execute active tools.

To record a review request, run the following yourself in a terminal, not through OpenCode:

```bash
python3 scripts/review_ledger.py --ledger "$LEDGER" request \
  --url "$URL" --operation review-http-evidence --finding F-001 \
  --objective "Review the supplied response evidence" \
  --limits "Existing sanitized evidence only" --stop "Scope or impact unclear"
```

The command prints a unique request ID and pending status. Substitute that exact ID in the following command only after independently reviewing the request:

```bash
python3 scripts/review_ledger.py --ledger "$LEDGER" decide REQUEST_ID \
  --decision approve-review --human reviewer --rationale "Evidence review only"
python3 scripts/review_ledger.py --ledger "$LEDGER" show
```

Use `--decision reject` if necessary. Rejected, expired, or already decided requests cannot become new approvals. Choose a new scope/ledger when the scope changes or expires. Other review categories are `review-source`, `review-report`, and `manual-validation-review` (documentation for human review only). These categories never trigger any target operation. The ledger has no HTTP client, shell execution, or MCP integration. Free-text descriptions are not interpreted as commands. It cannot authenticate the human's identity or determine whether a described future action is safe: the authorized human is responsible for that judgment. It is a local audit record (SQLite, mode 0600), not a tamper-proof log, sandbox, or security enforcement mechanism. The OpenCode approval prompt and human ledger are separate; no ledger decision overrides the tool policy. Keep the private ledger outside source control and share only a sanitized summary with the model.

Run the offline tests in the source checkout with `python3 -m unittest discover -s tests -v`. Verify the running client with synthetic evidence before any actual engagement, including that a named skill requests approval, a rejected skill or helper stops, and legacy active tools remain denied. No live target is tested by this trial.

## Optional active HTTP configuration check

The separate [approved header-check profile](../profiles/approved-header-check/README.md) allows one human-approved HEAD request with an exact HTTPS URL or the fixed local static demo. Approval is separate from the evidence-review ledger and expires after one attempt. It reports only header presence and response status; it does not run exploits, fuzz, replay traffic, or use a generic command interface. The core and Burp observation profiles retain their existing permissions.

## Next engineering step

A future active-validation capability would require independently reviewed, narrowly defined operations, an enforced target boundary and resource limits, human approval for each specific permissible action, an abort mechanism, and tests for denial and failure paths. Do not reconnect the unrestricted command bridge or enable generic shell execution. Keep the active-tool lock in place until the replacement controls have been independently validated.
