# Redteam Orchestrator

The existing web-managed projects and runs remain available from **New Run**.
The **CLI Engagements** sidebar entry is a separate companion view for
engagements that already exist in your OpenCode installation. It does not
launch a run, invoke the CLI, change authorization, select an active target,
or write to the CLI workspace.

## CLI companion setup

The companion is disabled unless the server administrator configures both an
absolute engagement directory and the ID of an existing web account. It is
available only to that authenticated account over loopback. For a local
companion-only deployment, bind the web server to loopback as well.

1. Use your existing web account; the **CLI Engagements** unavailable screen
   displays your account ID. For a new local installation, register your
   account before granting it access. Do not configure an account ID before
   verifying it belongs to you.
2. Stop the web service when it is safe to do so, then configure the
   directory and account before starting it again. For example, from the
   repository root on your Mac (replace the directory and ID with your own):

   ```bash
   export REDTEAM_CLI_ENGAGEMENTS_DIR="$HOME/redteam-core/engagements"
   export REDTEAM_CLI_OWNER_ID=1
   HOST=127.0.0.1 ./orchestrator/run.sh
   ```

   The server's existing startup recovery behavior is unchanged. On a
   database with existing managed runs, do not assume starting or stopping
   the web service is equivalent to controlling those runs. Loopback-only
   hosting may also affect connectivity for older web-managed Docker runs;
   the existing deployment settings and execution path have not been changed
   or revalidated.
3. Open the local web interface, sign in, and select **CLI Engagements**.
   The list refreshes every five seconds. No Docker or model connection is
   needed specifically for this view; it reads existing engagement files.

The folder must be the actual `engagements/` directory, not the entire CLI
installation, and must be readable by the account running the server. A
different web account cannot access it. Do not publish the companion behind
a remote proxy or enable it on a shared host with untrusted users.

## What the companion displays

- Engagement target, recorded status, current phase, completed phases, and
  last update time, from `scope.json` and supported file metadata.
- The CLI-selected marker, when it unambiguously identifies a child of the
  configured directory.
- Plain-text previews and complete-document downloads of `findings.md`,
  `report.md`, `log.md` and `intel.md`, when present. Findings and reports
  can contain supporting evidence. Arbitrary raw artifacts, downloaded
  executables, databases, authentication JSON, and secret stores are not
  browsed. Previews larger than 512 KiB are truncated and cannot be
  downloaded as though they were complete. Content may still contain
  confidential data; these previews are **not** automatically redacted.
- Editable tester notes, saved separately under the orchestrator's data
  directory (`companion-notes/`). Notes are not written back into the CLI,
  automatically merged with reports, or carried to a different engagement.
  Use the explicit Save button before switching views.
- Download of saved notes.

The CLI remains authoritative. The dashboard does not infer a testing
state when the scope record lacks it, and does not recover CLI sessions,
execute commands, or modify engagement state. An engagement whose scope
file is missing, malformed or being rewritten may temporarily disappear
until the next refresh. The list is intentionally bounded for exceptionally
large directories. Symlinks and non-regular documents are not read.

## Regression tests

Use synthetic files and a temporary web data directory. No test invokes
OpenCode or Docker or makes a request to an engagement target.

From the repository root, with the backend dependencies installed:

```bash
cd orchestrator/backend
python -m unittest discover -s companion_tests -v
```

The backend tests require the existing development dependency `httpx`.
For the frontend, from the repository root with the frontend dependencies
installed:

```bash
cd orchestrator/frontend
npm test
npm run build
```

These tests supplement the existing repository test conventions; they are
contained in the orchestration directory to keep the CLI tree unchanged.
