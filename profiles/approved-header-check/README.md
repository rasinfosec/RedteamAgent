# Approved HTTP security-header check (opt-in)

This is a narrow active operation for the human-supervised fork. It is separate from the ordinary review and existing Burp observation profiles. It performs one ordinary HTTP HEAD request to an exact human-approved HTTPS URL (or the loopback static fixture), and returns the response status and presence/absence of selected security headers. Header presence or absence alone does not establish a vulnerability, security effectiveness, or exploitability.

## Permissions and limits

- The agent receives exactly one MCP tool, `headercheck_inspect_approved_headers`, requiring an OpenCode approval prompt. The tool accepts only a preapproved request ID, not a URL, method, request body, headers, commands or script.
- Your separate terminal prepares and explicitly approves an exact URL and fixed operation. The pending request expires in ten minutes and approval expires in at most two minutes. The SQLite record is claimed atomically **before** any network operation and cannot be reused even after failure. A crash can leave a consumed record marked running; never reset it.
- Ordinary HTTPS uses a literal ASCII DNS hostname, default port 443, and a simple path (no queries, credentials, escaping, fragments, wildcard or alternate port). DNS is resolved once; non-public answers are rejected and the selected numeric address is pinned for the connection. TLS certificate and hostname verification are enabled. For an isolated demo only, HTTP is allowed on numeric 127.0.0.1, an unprivileged port and exactly /demo.
- No redirect, retry, payload or authenticated request. Socket I/O uses a three-second deadline and at most 16 KiB of header bytes. DNS resolution uses the operating system resolver and can take longer; after resolving, the deadline and expiry are rechecked before connection. No raw headers, response values, cookies, location or body are returned or recorded. The tool has no general network request, exploit or shell interface.
- Do not use the checker on a sensitive or state-changing endpoint. A HEAD request is conventionally safe, not an absolute guarantee of no target effects. You are responsible for confirming authorization and expected impact. The ledger is a local record owned by your OS user, not a signed identity system, tamper-proof audit log or independent OS sandbox.
- The core and Burp observation profile are unchanged. Other active workflows remain held. Do not combine profiles or trust inherited global configuration without reviewing effective policies first.

## First trial on macOS

From the existing checkout on your fork's feature branch, run the separate profile in a fresh directory outside the repository. No additional Python packages are required.

In a separate terminal, optionally start a synthetic static fixture:

```bash
LAB_DIR="$(mktemp -d)"
printf '%s\n' '<!doctype html><title>Header review demo</title><p>Fixture</p>' > "$LAB_DIR/demo"
python3 -m http.server 8080 --bind 127.0.0.1 --directory "$LAB_DIR"
```

In your main terminal, from the **source checkout**:

```bash
umask 077
SOURCE="$(pwd -P)"
export REDTEAM_HEADER_CHECK_SCRIPT="$SOURCE/profiles/approved-header-check/header_check.py"
STATE_DIR="$(mktemp -d "$HOME/redteam-header-record.XXXXXX")"
export REDTEAM_HEADER_CHECK_LEDGER="$STATE_DIR/request.sqlite3"
PROFILE_DIR="$(mktemp -d "$HOME/redteam-header-profile.XXXXXX")"
cp "$SOURCE/profiles/approved-header-check/opencode.json" "$PROFILE_DIR/opencode.json"

python3 "$REDTEAM_HEADER_CHECK_SCRIPT" --ledger "$REDTEAM_HEADER_CHECK_LEDGER" \
  prepare --url http://127.0.0.1:8080/demo
printf 'SCRIPT=%s\nLEDGER=%s\n' "$REDTEAM_HEADER_CHECK_SCRIPT" "$REDTEAM_HEADER_CHECK_LEDGER"
cd "$PROFILE_DIR"
opencode
```

For an authorized HTTPS URL instead, replace the prepare URL with its exact HTTPS hostname and path, if appropriate for a one-request header inspection. Do not use anyone else's site without permission. Internal or private network hosts other than the specific loopback fixture are not supported.

Select your installed local Ollama model; confirm the server's cloud features are disabled and no other provider or tool is exposed. Check that `headercheck` is connected via `/mcps`. The profile uses OpenCode V2 MCP settings with legacy stdio protocol. The actual OpenCode 2.6.6 client still requires live verification.

In a **separate human terminal**, use the exact printed SCRIPT and LEDGER paths and request ID. Run (substitute the real paths and ID):

```bash
python3 "/absolute/path/to/header_check.py" --ledger "/absolute/path/to/request.sqlite3" approve REQUEST_ID
```

Inspect the displayed target and type the exact approval phrase at the interactive prompt. Do not approve through the agent. In OpenCode, promptly ask:

> Use the approved header check exactly once for request ID REQUEST_ID. Report the observed header presence, uncertainty, and hardening suggestions.

Select **Allow once** at the OpenCode tool approval dialog. The separate ledger approval is mandatory even if a permission was saved previously. Review status with:

```bash
python3 "/absolute/path/to/header_check.py" --ledger "/absolute/path/to/request.sqlite3" show
```

For another run, stop the session, create a fresh ledger (and restart the profile with its new ledger path), then approve a new request. To stop the fixture, press Ctrl-C in its terminal. No target requests occur during MCP connection or tool discovery.

## Verification

From the source checkout, run `python3 -m unittest discover -s tests -v`. New tests use a synthetic numeric-loopback server, mocked HTTPS/DNS, and a local MCP stdio subprocess. They do not contact any external test targets. Verify the live MacBook client prompts before making an approved operation; stop if unexpected tools or providers appear.

Reference: [OpenCode MCP configuration](https://opencode.ai/docs/mcp-servers/) and [permissions](https://opencode.ai/docs/permissions/).
