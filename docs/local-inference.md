# Local and remote inference profiles

This guide covers model configuration and benign verification only. The checked-in core configuration does not enable any MCP server. Both the core and separate observation profile explicitly select the loopback Ollama provider as the only allowed provider, but leave the model identifier unset until the operator confirms an installed model.

## Create separate runtimes

Use separate, fresh install directories rather than committing machine-specific settings into this public fork:

- Local model profile: an OpenCode core-only runtime on the MacBook, using Ollama at `http://127.0.0.1:11434/v1`.
- Server model profile: a separate core-only runtime on the MacBook that uses a separately configured private inference endpoint.
- Keep customer data, engagement logs, hostnames, tokens, and API keys outside source control. Use the client's credential storage or environment variables, not committed credentials.

Do not automatically fail over to a remote or cloud model. Choose the provider explicitly and verify the destination before sending any non-public data.

## Configure the model

Record the installed OpenCode version. The core uses native V2 `agents`, `permissions`, `providers`, and `policies` fields. The provider policy denies all provider IDs except Ollama; verify the effective policy in the installed client before handling sensitive information.

### Disable Ollama cloud features at the server

Provider restrictions in OpenCode do not by themselves disable Ollama cloud features. On the MacBook, merge the following setting into `~/.ollama/server.json` (keep any other existing settings). If the file does not exist, create it with this JSON:

```json
{
  "disable_ollama_cloud": true
}
```

Restart the running Ollama application/server and confirm the server log reports `Ollama cloud disabled: true`. Ollama also supports the `OLLAMA_NO_CLOUD=1` process environment setting. Do not set it only in OpenCode's environment and assume the already-running Ollama server is affected. See the [Ollama local FAQ](https://docs.ollama.com/faq).

### Select an installed model

Run `ollama list` and identify the exact tag of an installed locally runnable model. OpenCode's model selector uses the `ollama/<exact-tag>` provider-qualified identifier. Use `/models` to select it, or add the verified identifier to the local runtime's `model` setting. The optional `small_model` is also left unspecified until a suitable installed local model is selected. Do not guess model tags or select a cloud-hosted model.

### Future remote inference

The current checked-in default assumes OpenCode runs directly on the MacBook, not inside an all-in-one container. A separate remote deployment can use an explicitly reviewed private Ollama endpoint with the same provider policy. Keep authentication and machine-specific addresses outside source control, restrict network access, and avoid automatic failover. The local baseline checker intentionally rejects non-loopback overrides; it is not a remote deployment checker. A loopback address inside a container refers to that container and is not the MacBook host.

Record the provider identifier, exact model tag, advertised context size, and actual context usage in local notes.

References: [OpenCode configuration](https://opencode.ai/docs/config/), [models](https://opencode.ai/docs/models/), [providers](https://opencode.ai/docs/providers/), [V1 migration](https://opencode.ai/docs/migrate-v1/).

## Offline regression tests

Run `python3 -m unittest discover -s tests -v` from a source checkout. Tests use synthetic files and stub external commands; they do not launch OpenCode, contact a model provider, install tools or execute a real engagement.

## Verification checklist

1. Run the core-only installer into a separate empty directory. Run `python3 scripts/check_opencode_context.py` from the installed runtime.
2. Inspect the effective OpenCode configuration, including inherited global settings. Confirm the evidence-reviewer is the default, no MCP server is enabled, only the three named review skills and two review helpers can request approval, and shell, writes, all other subagents and active tools are hard-denied. See [the human review workflow](human-review-workflow.md).
3. Verify Ollama's cloud-disable setting in the running server log, check that only Ollama is available in OpenCode, and select the intended installed model explicitly. Use only synthetic, non-sensitive text for the first request and confirm the provider destination. The checked-in policy is not a machine-wide network firewall; verify other integrations separately.
4. Measure the initial context reported by the client for the same benign prompt in the old and new configurations, with the same model and no extra integrations. The static instruction-byte count is not a token or total-context measurement.
5. Use a synthetic negative permission check: confirm an active tool or unreviewed skill cannot be launched even when an approval would otherwise exist. Stop if the effective policy permits an unexpected action.
6. Keep active execution off. The human review workflow separates potential findings, proposals, approval records and human-performed validation. Any future automated validation requires a separate, independently reviewed enforced gateway.

A core-only install does not verify that every legacy command, plugin, agent, or tool works without its optional dependencies. The full runtime and client-specific compatibility require separate testing.
