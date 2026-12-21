# Local and remote inference profiles

This guide covers model configuration and benign verification only. The checked-in project configuration does not enable any MCP server or select a provider.

## Create separate runtimes

Use separate, fresh install directories rather than committing machine-specific settings into this public fork:

- Local model profile: an OpenCode core-only runtime on the MacBook, using an installed local inference provider.
- Server model profile: a separate core-only runtime on the MacBook that uses a separately configured private inference endpoint.
- Keep customer data, engagement logs, hostnames, tokens, and API keys outside source control. Use the client's credential storage or environment variables, not committed credentials.

Do not automatically fail over to a remote or cloud model. Choose the provider explicitly and verify the destination before sending any non-public data.

## Configure the model

Record the installed OpenCode version and follow its configuration documentation. The project configuration retains the V1 format. V2 provider configuration differs; do not mix provider fields from different schemas.

- Local: select a model served by the local runtime at its loopback endpoint. Verify the model is actually installed and confirm the provider and context limit.
- Remote: use an explicitly selected model from an approved private endpoint. Restrict network access, use an authenticated and encrypted transport when appropriate, and verify that credentials are stored privately.
- Record the provider identifier, model identifier, advertised context size, and actual context usage in your local notes.

References: [OpenCode configuration](https://opencode.ai/docs/config/), [models](https://opencode.ai/docs/models/), [providers](https://opencode.ai/docs/providers/), [V1 migration](https://opencode.ai/docs/migrate-v1/).

## Offline regression tests

Run `python3 -m unittest discover -s tests -v` from a source checkout. Tests use synthetic files and stub external commands; they do not launch OpenCode, contact a model provider, install tools or execute a real engagement.

## Verification checklist

1. Run the core-only installer into a separate empty directory. Run `python3 scripts/check_opencode_context.py` from the installed runtime.
2. Inspect the effective OpenCode configuration, including inherited global settings. Confirm there is no enabled MCP server and that skill loading requires approval.
3. Select the intended model explicitly. Use only synthetic, non-sensitive text for the first request and review the provider destination.
4. Measure the initial context reported by the client for the same benign prompt in the old and new configurations, with the same model and no extra integrations. The static instruction-byte count is not a token or total-context measurement.
5. Confirm that the client requests approval before loading a skill. If it does not, stop and review compatibility and permission configuration.
6. Keep integrations off while validating model selection, permission behavior, and resource usage. Any subsequent live tool validation requires a separately authorized isolated lab and reviewed permissions.

A core-only install does not verify that every legacy command, plugin, agent, or tool works without its optional dependencies. The full runtime and client-specific compatibility require separate testing.
