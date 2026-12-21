# Initialize an engagement without starting testing

The optional `/init` command creates and selects a native engagement. It is
distinct from `/engage` and `/autoengage`, which proceed into testing workflows.
The initializer itself does not contact the target, start a container or
background producer, send an HTTP request, queue a test, import credentials
or launch a subagent. Existing agents, skills and command definitions retain
their original behavior.

## Initialize only

Start in a fresh, idle OpenCode session, with no running engagement work and
no `ENGAGEMENT_DIR` override. An illustrative synthetic URL:

```text
/init https://example.test/
```

The command passes the URL to a deterministic local initializer and asks the
operator to report the result and stop. The slash-command wrapper remains
model-driven, however; it is not an independently enforced execution
boundary. If deterministic initialization is required, run the local script
directly from the installed runtime or the checkout's `agent/` directory:

```bash
bash scripts/init_engagement.sh https://example.test/
```

Use an explicit HTTP(S) URL with an exact hostname or IP literal and an
optional port/path. Wildcards, credentials, query strings, fragments,
whitespace and shell metacharacters are rejected. Do not include client
secrets in URL paths. URL parsing is local; a result is not proof of client
authorization, network scope enforcement or permission to send traffic.

## Records and selection

The initializer creates the standard engagement directory beneath the
runtime's `engagements/` directory:

```text
engagements/
  .active
  YYYY-MM-DD-HHMMSS-example-test/
    scope.json
    log.md
    findings.md
    intel.md
    auth.json
    cases.db
    user-agent.txt
    tools/
      rtcurl
    downloads/
    scans/
    pids/
```

The metadata uses the native target, hostname, port and scope fields with an
exact single host, no automatic wildcard, an initialized status, manual
confirmation mode and no completed phases. The case schema is the existing
bundled schema, with zero records. Authentication containers are empty; no
previous credentials or seed files are read. The existing helper is copied
byte-for-byte but not executed, and the user-agent metadata is a fixed,
transparent manual-init identifier rather than a randomized value. The
initializer changes no tool permissions.

The complete new workspace is prepared outside the core engagement directory,
then placed in a previously unused directory, with mode 0700 and private
initial files. Only after preparation does the initializer replace the active
marker with the native relative engagement path. A pre-existing engagement
is preserved. An existing non-regular or unowned marker, unsafe directory or
engagement override causes the initializer to refuse operation rather than
overwrite data. Timestamp collisions are rejected.

This is native engagement **selection**, not an execution authorization
boundary. The core resolver checks `ENGAGEMENT_DIR`, then the active marker,
then the newest engagement directory. Do not call the initializer while
another engagement is running or concurrently modify engagement files. It
does not terminate prior operations, audit ACLs, sandbox same-user processes,
or guarantee that local data will remain private in backups. If an error
occurs during final publication, a complete newly created engagement may
remain; inspect status and the active marker rather than automatically retry.
No client data should be committed to this public repository.

## Human-led work

Review the independently approved scope, testing window, data-handling
requirements and stopping conditions. A selected engagement can be inspected
using existing administrative commands and documented using existing evidence
and reporting functions; the human tester remains in direct control of
active testing with authorized tools. This guide does not prescribe an
automated sequence of active vulnerability testing or exploitation commands.

The existing phase commands are model-driven and do not have uniform,
independently enforced approval or phase tracking. Some can launch further
actions, background collection or subagents. Manual confirmation is not a
guarantee that a command is a single bounded action or that a client's
availability is protected.

## Existing command reference

| Command | Main prerequisite | Behavior / side effects |
| --- | --- | --- |
| `/auth` | Native engagement | Displays or changes authentication; may expose secret values or restart previous collection. |
| `/autoengage` | Authorized isolated lab and runtime | Autonomous workflow; may launch network activity and background work. |
| `/config` | Native engagement | Inspect runtime settings or write configuration changes. |
| `/confirm` | Native engagement | Inspect or change model-guided confirmation mode. |
| `/engage` | Authorized isolated lab and runtime | Initialize and proceed into testing and background activity. |
| `/enumerate` | Native engagement and relevant evidence | May perform active testing and write evidence. |
| `/exploit` | Native engagement and suspected finding | Active validation may change remote state; directly human-managed only on client systems. |
| `/init` | Idle runtime, explicit URL, no engagement override | Prepare local records and select engagement; no testing started by the initializer. |
| `/osint` | Native engagement | May initiate intelligence collection or dispatch additional agents. |
| `/pivot` | Native engagement and prior evidence | May continue testing rather than only propose a strategy. |
| `/proxy` | Native engagement and Docker | Controls internal mitmproxy, not Burp MCP. |
| `/queue` | Native engagement and case database | Inspects queue statistics; shared dispatcher may perform schema maintenance. |
| `/recon` | Native engagement | May send network requests. |
| `/report` | Native engagement or explicitly selected native evidence | Reads evidence, checks integrity and writes a report; does not itself finalize testing. |
| `/resume` | Interrupted engagement | May resume processing and background activity. |
| `/scan` | Native engagement | May send active scan traffic. |
| `/status` | Native engagement | Reads engagement and case state and inspects containers. |
| `/stop` | Native engagement | Stops managed containers; not a verified independent emergency network stop. |
| `/subdomain` | Domain argument and runtime | May make network requests and add queue records. |
| `/vuln-analyze` | Native engagement and endpoint evidence | May perform active tests; not evidence-only review. |

The new command does not ensure that every existing configuration or testing
command is safe or that all existing phases update the engagement state
consistently. Existing automatic workflows remain unchanged and have not
been validated for production client systems.

## Offline regression tests

```bash
python3 -m unittest discover -s tests -p 'test_engagement_init.py' -v
```

These use temporary native-runtime fixtures, synthetic example URLs and
guards against network and external tool activity. No real target is tested.
