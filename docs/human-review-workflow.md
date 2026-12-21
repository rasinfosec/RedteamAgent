# Human-assisted security review and validation

## Safety hold

This fork's current installed OpenCode core is an evidence-review baseline, not an unattended or active testing environment. The default agent is `evidence-reviewer`. Legacy agents, skills, commands, scripts, and Docker source remain in the repository for review; they are not enabled as an execution workflow. Alternate Claude, Codex, and all-in-one Docker installs are temporarily held because this project's OpenCode V2 policy does not establish their safety.

The core uses an Ollama-only provider policy and a tool-use deny-by-default policy. The only tool-use exceptions are local evidence read, glob, grep, and question actions. Shell, subagent dispatch, edits, active integrations, skill execution and other tool actions are denied. The built-in Ollama discovery plugin is the only plugin policy exception. The separate Burp observation profile also uses deny-by-default and has only the existing-history read exception with interactive approval. It cannot send requests or run exploits. These are static configured policy boundaries, not an independently verified operating-system or network sandbox.

OpenCode policies can hard-deny tool permissions even where an agent or saved approval would otherwise allow them; verify actual compatibility and effective policies in the installed client before relying on them ([OpenCode policies](https://opencode.ai/docs/policies/)). Keep a clean workspace with approved, sanitized evidence and no secrets. Do not run this against an actual client engagement until the local policy and external isolation have been validated. Manual human activity outside OpenCode is not controlled by these rules.

## Review workflow

1. The human supplies approved, sanitized source, history, logs, or other evidence and documented scope. No blanket lab or client authorization is inferred.
2. The agent analyzes the supplied evidence and distinguishes suspected findings from findings supported by evidence. It explains risk, uncertainty and remediation.
3. If additional verification would help, the agent creates a review request. It may describe a bounded, non-destructive objective and evidence needed, without automating any active validation.
4. An authorized human reviews the specific request and makes an explicit approve/reject decision. Limit approval to a specific action, target scope, time window, expected side effects and agreed stop conditions; prior approvals do not carry over. If the activity is destructive, disruptive, out of scope, or its impact is uncertain, reject it.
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

## Next engineering step

A future active-validation capability would require independently reviewed, narrowly defined operations, an enforced target boundary and resource limits, human approval for each specific permissible action, an abort mechanism, and tests for denial and failure paths. Do not reconnect the unrestricted command bridge or enable generic shell execution. Keep the review-only lock in place until the replacement controls have been independently validated.
