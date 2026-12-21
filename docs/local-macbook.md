# MacBook local integration preparation

The intended development layout for this baseline is OpenCode on macOS, Burp Suite Professional with the existing PortSwigger MCP Server extension on the same Mac, and the existing Kali Docker image on the same Mac. The default model provider is the MacBook's loopback Ollama server; a separately reviewed private inference host is a future option. Follow the [local inference guide](local-inference.md) to disable Ollama cloud features and confirm the exact locally installed model. No new MCP integration is active in the checked-in core configuration.

## OpenCode

The baseline retains V1 agent and permission fields alongside native V2 provider and policy fields. Before further migration or introducing a separately reviewed integration profile, verify the installed client version and effective permissions. See [OpenCode migration](https://opencode.ai/docs/migrate-v1/) and [MCP configuration](https://opencode.ai/docs/mcp-servers/).

From a core-only runtime, verify the baseline:

```bash
opencode --version
python3 scripts/check_opencode_context.py
opencode mcp list
```

The static checker covers the project file, not global configuration, effective client permissions, the status of a real MCP connection, or actual model context. Do not replace or overwrite a working machine-specific model configuration without a backup.

### V2 engagement audit plugin

OpenCode 2 uses a different server-plugin API from OpenCode 1. The checked-in V2 plugin is one automatically discovered file, `.opencode/plugins/engagement-hooks.ts`, with a default definition and registered V2 hooks. The legacy directory entry in `opencode.json`, re-export entrypoint, and V1 SDK manifests/lockfile are removed. No agent prompts, skill files, model settings, or MCP permissions are changed by this migration.

From an existing runtime, back up the machine-specific configuration and replace only the old plugin files with the new layout; do not leave the obsolete `index.ts` or a second copy under the discovered plugins directory. Remove the old `"plugin": ["./plugins"]` entry from the runtime config, preserving all other settings. No Docker rebuild is required for this change. Restart the client and inspect its plugin status. A single engagement audit plugin should load; verify it in a disposable local project with synthetic scope and log files.

The plugin observes shell events for heuristic scope warnings and local audit logging. It does not execute commands, alter permission rules, or enforce scope as a security boundary. The session banner reads local scope, finding and log files; it no longer launches the dispatcher to obtain queue statistics. Direct log-edit warnings cover OpenCode edit/write/patch calls that identify a file path. The local audit log may contain confidential command output; keep it within the authorized environment.

The V2 hook regression tests use mocked server events and temporary files, not a real target:

```bash
node --experimental-strip-types --test tests/test_engagement_plugin.mjs
```

The test requires a Node.js release supporting TypeScript stripping (22.18 or newer recommended). Confirm the actual plugin lifecycle with your installed OpenCode version; the mocked test is not a live V2 integration test.

Other V1 server configuration fields generally remain compatible. Converting the agents, commands, skills, MCP descriptors, and permissions to native V2 syntax is a separate task. Review effective permissions carefully: V2 changes the default external-directory handling, and individual agent entries should not mix V1 and V2 formats.

## Burp

The checked-in V1 `mcp.burp` descriptor uses the PortSwigger extension's documented default Streamable HTTP address on loopback. It is disabled and `burp_*` is denied. This is a dormant configuration placeholder, not a working or validated connection.

The extension version may offer a different URL or legacy transport. Confirm its installed version and connection address in Burp's MCP tab before any integration-profile change. Keep Burp bound to loopback, preserve its approval prompts, and keep configuration-mutating tools off. Use a separate synthetic lab project while checking permissions. Do not allow real customer traffic, credentials, or engagement records to leave the approved environment.

A separate [V2 MCP observation profile](../profiles/mcp-observation/README.md) is available for synthetic, already-captured Burp proxy history with interactive approval. Copy it into a clean directory outside the project; it is not part of the core or autonomous agent runtime. Keep all other tools denied and review effective permissions in the installed client before use.

Reference: [PortSwigger MCP Server extension](https://github.com/PortSwigger/mcp-server).

## Apple Silicon and Intel Docker architecture

The standard installer queries the Docker daemon's Linux architecture (ARM64 or AMD64), selects that native platform for its own build and pull commands, and verifies the cached and final image architecture. It does not force all images to AMD64 or change Docker Desktop's settings. If a pre-existing `DOCKER_DEFAULT_PLATFORM` conflicts with the daemon architecture, installation stops before replacing runtime files.

On Apple Silicon, the Kali, proxy and Katana images are intended to be native ARM64. The current optional Metasploit base image is AMD64-only, so the installer skips its image build and optional MCP setup on ARM64 rather than running it under emulation or failing the core installation. On AMD64 the previous installer behavior is preserved. The original Metasploit source files remain in the repository; no MCP permission or agent configuration is changed by this architecture update.

Check the Docker daemon and local image architecture without starting any testing service:

```bash
docker info --format '{{.OSType}}/{{.Architecture}}'
docker image inspect kali-redteam:latest --format '{{.Os}}/{{.Architecture}}'
```

On Apple Silicon, expect `linux/arm64` (the daemon may report `linux/aarch64`). A cached non-native tag is not reused as a valid native image; it is rebuilt or pulled according to the existing installer flow. Registry tags and package availability can change, and a full ARM64 image build must still be verified on a real MacBook.

## Kali Docker

The existing `agent/docker/kali-redteam/Dockerfile` is the source for the Kali image. It does not contain an MCP server; the existing Docker Compose definition builds the image without publishing a Kali MCP port.

Docker Desktop or another compatible local Docker engine is needed for the legacy container tooling. For a separate core-only runtime, the checked-in Docker files can be inspected and the existing image can be built explicitly (this does not start a testing service):

```bash
cd ~/redteam-core
docker info
docker compose -f docker/docker-compose.yml build kali-redteam
```

Use the correct path to your actual installed runtime. Core-only installation itself does not require or start Docker.

Kali Linux packages `mcp-kali-server`, a general terminal command bridge. It is intentionally not installed or connected to this autonomous framework. The baseline denies the named `kali_*` namespace and does not expose a new network service. Use the existing container separately for reviewed, authorized manual work. A future integration requires an independently reviewed limited interface, isolation, and an explicit authorization and permission model; do not expose an unrestricted terminal bridge.

Reference: [Kali Linux package information](https://www.kali.org/tools/mcp-kali-server/).

## Next validation

- Confirm the core configuration opens in the intended OpenCode version with no active MCP connections.
- Confirm Docker builds the existing image successfully on the MacBook architecture.
- Confirm the Burp extension's version and transport, then review the effective tool permissions in an isolated synthetic lab before adding any approved connection.
- Keep integration credentials and machine-specific values outside the public repository.
