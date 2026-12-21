# Local MCP observation profile (OpenCode V2)

A separate, opt-in configuration for reviewing already-captured, synthetic Burp proxy history. It is not loaded by the project's core installation or its autonomous agents. Only the specifically named proxy-history read operation has an interactive approval exception. The profile also has a deny-by-default tool-use policy and an MCP policy limited to the loopback observation server. All other tool actions are denied in this project profile; verify effective permissions, including any inherited settings, in the installed client. An approval does not authorize active HTTP testing or exploit execution. See the [human review workflow](../../docs/human-review-workflow.md).

1. Open a new synthetic project in the PortSwigger MCP Server extension. Confirm the installed extension supports the Streamable HTTP loopback endpoint shown in this profile. If the extension only supports another transport, stop and review compatibility first.
2. Keep the extension's approval prompts enabled and configuration editing off. Do not expose it beyond the MacBook.
3. From the fork checkout, copy only this configuration into a fresh, empty directory outside the checkout and outside your core and engagement workspaces:

```bash
mkdir "$HOME/redteam-mcp-observation" &&
  cp profiles/mcp-observation/opencode.json "$HOME/redteam-mcp-observation/opencode.json" &&
  cd "$HOME/redteam-mcp-observation" &&
  opencode mcp list
```

The profile uses one loopback MCP connection and restricts OpenCode to loopback Ollama, without preselecting a model. Follow the [local inference guide](../../docs/local-inference.md) to disable Ollama cloud features and select an installed local model explicitly before using any application data. Keep the initial connection test synthetic. Inspect effective permissions before any model request: no shell, file editing, subagents, generic execution, active HTTP requests, or other MCP tools should be available. If a tool other than the intended proxy-history read is available, stop and review the configuration. Do not use real customer traffic or credentials while validating.

The endpoint and tool name depend on the installed extension. This configuration is statically checked but has not been runtime-tested on your MacBook. It deliberately does not install or connect the general Kali terminal-command bridge. Do not use it as a replacement for the core configuration or merge the permission exception into the autonomous agent project.

References: [OpenCode MCP](https://opencode.ai/docs/mcp-servers/), [OpenCode permissions](https://opencode.ai/docs/permissions/), [PortSwigger MCP Server extension](https://github.com/PortSwigger/mcp-server).
