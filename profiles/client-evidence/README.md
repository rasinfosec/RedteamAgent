# Client evidence preflight (optional)

This standalone Python 3 utility checks the consistency of operator-selected
engagement metadata before reviewing client evidence. It uses only the standard
library, reads two JSON files, makes no network requests, and never launches a
tool or modifies engagement data. It does not change the existing OpenCode
configuration, lab workflow, agents, skills, scripts, or other profiles.

## Inputs

Select a separate, operator-controlled engagement root for each client and an
explicit direct child engagement directory. The utility deliberately does not
use the current directory, the active engagement marker, environment variable
fallbacks, or the most recent engagement.

The selected directory must contain both of the following:

- `client-authorization.json`: operator-maintained metadata recording the
  expected client ID, engagement ID, expiration (UTC), and explicitly approved
  hosts. This is a local record, not proof of contractual authorization.
- `scope.json`: the existing scope object with `target`, `hostname`, and
  `scope` fields. The target hostname must agree with `hostname` and be in
  `scope`; every configured scope host must be in the recorded approved list.

Example synthetic metadata (not a real client):

```json
{
  "client_id": "example-client",
  "engagement_id": "example-review",
  "expires_at": "2099-01-01T00:00:00Z",
  "approved_hosts": ["example.test"]
}
```

```json
{
  "target": "https://example.test/",
  "hostname": "example.test",
  "scope": ["example.test"]
}
```

Use exact ASCII DNS names or IP literals, without wildcard entries, URLs in
host lists, duplicate hosts, or credentials in the target URL. Existing lab
scope files containing wildcard entries will fail this optional check by
design; the original workflow is unchanged. The checker does not rewrite
those files. Keep metadata and all client evidence outside the repository in
an appropriately protected location.

## Run the offline check

From the repository root:

```sh
python3 profiles/client-evidence/check_engagement.py \
  --engagement-root /path/to/client-specific-evidence \
  --client-id example-client \
  --engagement-id example-review
```

Exit status 0 means the metadata checks passed; 1 means validation failed;
2 indicates invalid command-line arguments. Output intentionally avoids echoing
metadata values, URLs, or credentials.

## Limitations

A successful check does **not** grant permission to send traffic or establish
production readiness. The utility is not invoked by OpenCode and is not an
execution control. It does not verify contractual approval, metadata integrity,
DNS, redirects, path or port restrictions, the identity of a remote service,
or the safety of requests. It does not enforce scope through a firewall or
proxy, terminate running operations, or protect against concurrent malicious
changes to local files. Use independently enforced restrictions, approved
rules of engagement, protected per-client workspaces and human direction;
never rely on this result to authorize automated active testing.

## Run the synthetic tests

```sh
python3 -m unittest discover -s tests -p test_client_engagement_preflight.py -v
```

## Optional private workspace initialization

The separate initializer creates an empty engagement directory beneath a
client-specific directory, using POSIX permissions of `0700`. Select an
existing, private workspace root **outside the repository**, owned by your user
and with mode `0700`. The initializer refuses a non-private root rather than
changing its permissions. For example, create a new dedicated directory on a
local filesystem (do not use this command to change an existing directory):

```sh
mkdir -m 700 "$HOME/client-evidence"
```

Then initialize a workspace with explicit identifiers:

```sh
python3 profiles/client-evidence/init_workspace.py \
  --workspace-root "$HOME/client-evidence" \
  --client-id example-client \
  --engagement-id example-review
```

The resulting layout is:

```text
client-evidence/
  example-client/
    example-review/
```

An existing client directory may be reused only if owned by the current user
with mode `0700` and not a symlink. An existing engagement directory or other
entry with that name is rejected, even if empty. No existing file or directory
permissions are modified. The initializer does not write credentials, scope,
authorization records or evidence. Add only independently authorized metadata
and use the first phase's offline checker with the client directory as
`--engagement-root` (for this example, `$HOME/client-evidence/example-client`).

Exit status 0 means the empty workspace was created and verified; 1 means
creation or validation failed; 2 means invalid CLI arguments. A failed
creation may leave a newly created, empty directory; review it manually.
Nothing is automatically deleted or repaired.

### Workspace limitations

This is optional local storage setup, not an OpenCode integration, runtime
sandbox, or verification of client authorization. It checks owner and POSIX
mode at creation using directory descriptors and no-follow opens for the
selected root and child entries. Use an operator-controlled root whose parent
path is trusted; the initializer does not audit ancestor directories,
filesystem ACLs, mount properties, encryption, backup/sync policies, future
permissions, or whether the chosen root is inside a repository. It does not
isolate applications running under the same user, privileged users, or
concurrent hostile processes under that identity. On filesystems with inherited
ACLs or unusual permission semantics, verify access independently. The
documented workspace layout is for evidence review, not automatic active
testing. Existing engagement selection and lab workflows are unchanged.

Run the workspace and preflight tests together:

```sh
python3 -m unittest discover -s tests -p 'test_client_*.py' -v
```
