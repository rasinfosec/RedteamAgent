# Command: Initialize and Select an Engagement

Initialize a new native engagement for an operator who wants to prepare
records without starting the testing workflow.

- Require precisely one explicit HTTP(S) URL. Treat it as target metadata
  only, not evidence of client authorization. Require an exact hostname or
  IP literal, optionally a port and path. Reject credentials, whitespace,
  wildcards, queries, fragments, shell metacharacters and extra arguments.
- Use the bundled `scripts/init_engagement.sh` script from the project root.
  Pass the validated URL as one safely quoted argument to Bash. Do not
  interpolate it into generated shell source. The script prepares standard
  local records, an empty case database and the selected engagement marker.
- Report success or failure, then stop. On failure, do not retry by widening
  scope, modifying existing files, selecting another engagement or invoking
  the existing full initialization command.

Run only in a fresh, idle session. Do not perform network requests, configure
or import authentication, dispatch cases, run the proxy, launch a container,
start a producer, invoke a specialist or continue any testing workflow.
The presence of a selected engagement is not permission to send traffic.
No other command or tool permission is changed.

For deterministic initialization independent of the model-driven command,
a human may run the bundled script directly from the terminal.
