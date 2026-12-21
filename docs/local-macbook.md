# MacBook local integration preparation

The intended development layout for this baseline is OpenCode on macOS, Burp Suite Professional with the existing PortSwigger MCP Server extension on the same Mac, and the existing Kali Docker image on the same Mac. The default model provider is the MacBook's loopback Ollama server; a separately reviewed private inference host is a future option. Follow the [local inference guide](local-inference.md) to disable Ollama cloud features and confirm the exact locally installed model. No new MCP integration is active in the checked-in core configuration.

## OpenCode

The baseline uses native V2 agents and permissions alongside native V2 provider and policy fields; the dormant legacy MCP descriptor remains for reference. Before further migration or introducing a separately reviewed integration profile, verify the installed client version and effective permissions. See [OpenCode migration](https://opencode.ai/docs/migrate-v1/) and [MCP configuration](https://opencode.ai/docs/mcp-servers/).

The default installer deploys supervised evidence review, with named review helpers and on-demand review skills. Legacy active agents and commands are not deployed. Follow the [human review and approval workflow](human-review-workflow.md). From a new supervised review runtime, verify the baseline:

```bash
opencode --version
python3 scripts/check_opencode_context.py
opencode mcp list
```

The static checker covers the project file, not global configuration, effective client permissions, the status of a real MCP connection, or actual model context. Do not replace or overwrite a working machine-specific model configuration without a backup.

## Burp

The checked-in V1 `mcp.burp` descriptor uses the PortSwigger extension's documented default Streamable HTTP address on loopback. It is disabled and `burp_*` is denied. This is a dormant configuration placeholder, not a working or validated connection.

The extension version may offer a different URL or legacy transport. Confirm its installed version and connection address in Burp's MCP tab before any integration-profile change. Keep Burp bound to loopback, preserve its approval prompts, and keep configuration-mutating tools off. Use a separate synthetic lab project while checking permissions. Do not allow real customer traffic, credentials, or engagement records to leave the approved environment.

A separate [V2 MCP observation profile](../profiles/mcp-observation/README.md) is available for synthetic, already-captured Burp proxy history with interactive approval. Copy it into a clean directory outside the project; it is not part of the core or autonomous agent runtime. Keep all other tools denied and review effective permissions in the installed client before use.

Reference: [PortSwigger MCP Server extension](https://github.com/PortSwigger/mcp-server).

## Kali Docker

The existing `agent/docker/kali-redteam/Dockerfile` is the source for the Kali image. It does not contain an MCP server; the existing Docker Compose definition builds the image without publishing a Kali MCP port.

Docker Desktop or another compatible local Docker engine is needed for the legacy container tooling. For a separate core-only runtime, the checked-in Docker files can be inspected and the existing image can be built explicitly (this does not start a testing service):

```bash
cd ~/redteam-core
docker info
docker compose -f docker/docker-compose.yml build kali-redteam
```

Use the correct path to your actual installed runtime. Review-only installation itself does not require or start Docker. The assistant's execution lock applies regardless of whether the image is built; human manual lab activity is separate.

Kali Linux packages `mcp-kali-server`, a general terminal command bridge. It is intentionally not installed or connected to this autonomous framework. The baseline denies the named `kali_*` namespace and does not expose a new network service. Use the existing container separately for reviewed, authorized manual work. A future integration requires an independently reviewed limited interface, isolation, and an explicit authorization and permission model; do not expose an unrestricted terminal bridge.

Reference: [Kali Linux package information](https://www.kali.org/tools/mcp-kali-server/).

## Next validation

- Confirm the core configuration opens in the intended OpenCode version with no active MCP connections.
- Confirm Docker builds the existing image successfully on the MacBook architecture.
- Confirm the Burp extension's version and transport, then review the effective tool permissions in an isolated synthetic lab before adding any approved connection.
- Keep integration credentials and machine-specific values outside the public repository.
