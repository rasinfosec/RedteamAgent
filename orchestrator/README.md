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

## Engagement assistant (optional local chat)

Open **CLI Engagements**, select an engagement, and use its **Engagement
assistant** panel to ask questions about recorded findings, evidence, report
drafts, and review priorities. The assistant has no tools and never starts
testing or directs the CLI. Priorities can be added or removed explicitly
by the tester from the same panel, even when chat is disabled.

The chat model is configured independently from OpenCode. The web server
uses the native Ollama API on `127.0.0.1:11434` only. First ensure that your
running Ollama server has cloud features disabled (see the
[Ollama FAQ](https://docs.ollama.com/faq)) and verify the exact **already
installed local** model tag using `ollama list`. Use a full tag, not an
OpenCode provider/model identifier. The companion never pulls a model or
uses a remote API, and it rejects cloud-tagged or identifiable remote
models. Local-only server operation is an administrator prerequisite,
not something the web application can independently guarantee.

In the same environment as the existing CLI companion settings, set:

```bash
export REDTEAM_COMPANION_CHAT_MODEL='<your-installed-local-model:tag>'
export REDTEAM_COMPANION_CHAT_LOCAL_CONFIRMED=1
```

Restart the web service when safe to do so. Leave these variables unset to
keep inference disabled. Review priorities remain usable independently.
The confirmation variable records that you have disabled cloud features
on the running Ollama server; setting it does not change Ollama itself.
Use a small local model if you want to reduce contention with the main CLI
model. Both may still compete for unified memory on an Apple Silicon Mac.
No model is automatically unloaded or installed.

- Select document checkboxes for each question. Findings are selected
  initially when present; other supported documents require explicit
  selection. Authentication and secret files, arbitrary paths, raw
  downloads, and internal case databases are not available to chat.
- A maximum of 12 KiB of document prefix excerpts is shared across selected
  documents; recent complete conversation turns have a separate 6 KiB
  budget. The request uses an 8,192-token context and 1,024-token generation
  limit. Large documents may omit relevant evidence, and prior responses
  can include text derived from previously selected documents. For a
  later section, quote the relevant passage in your question.
- Chat replies are plain text. Document context is untrusted, may be
  incomplete, and is not automatically redacted. The model is instructed
  to distinguish evidence from assumptions; independently validate its
  conclusions. Model responses cannot invoke shell, MCP, network tools,
  or modify engagement records.
- Up to 12 recent question/answer pairs and 25 explicitly saved human
  review priorities are kept per engagement in the web data directory
  (`companion-chat/`, private files). The conversation and priorities can
  contain confidential information. They are not automatically deleted
  when CLI artifacts are removed. Manage retention of web data according
  to the engagement requirements. **Clear chat** clears the conversation,
  not the review priorities or existing CLI data.
- One inference or chat-state write is allowed at a time in the existing
  single-process server. Replies appear when complete, not as a token
  stream. A local model timeout or error leaves the conversation unchanged.

All previous web-managed routes remain unchanged. The engagement assistant
belongs only to the CLI companion view.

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
