#!/usr/bin/env bash
# Initialize and select one native engagement without starting any testing.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 - "$SCRIPT_DIR" "$@" <<'PY'
import argparse
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import tempfile
from urllib.parse import urlsplit, urlunsplit


class InitError(ValueError):
    pass


LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def parse_target(value):
    """Parse a URL as local metadata only; never resolve or contact it."""
    if (
        not value or not value.isascii()
        or any(ord(ch) <= 32 or ord(ch) == 127 for ch in value)
        or any(ch in value for ch in "\\`$'\"<>;|&")
    ):
        raise InitError("Provide one explicit HTTP(S) URL without whitespace or shell metacharacters.")
    try:
        parsed = urlsplit(value)
        raw = parsed.hostname
        port = parsed.port
        if (
            parsed.scheme not in ("http", "https") or not raw
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or "?" in value or "#" in value
            or "%" in raw or port == 0
        ):
            raise ValueError
        authority = f"[{raw}]" if ":" in raw else raw
        if port is not None:
            authority += f":{port}"
        if parsed.netloc.lower() != authority.lower():
            raise ValueError
        try:
            host = str(ipaddress.ip_address(raw))
        except ValueError:
            host = raw.lower()
            if (
                len(host) > 253
                or not all(LABEL.fullmatch(part) for part in host.split("."))
                or all(part.isdigit() for part in host.split("."))
            ):
                raise ValueError
        authority = f"[{host}]" if ":" in host else host
        if port is not None:
            authority += f":{port}"
        return (
            urlunsplit((parsed.scheme, authority, parsed.path or "/", "", "")),
            host,
            port if port is not None else (443 if parsed.scheme == "https" else 80),
        )
    except ValueError:
        raise InitError("Invalid URL: use HTTP(S), an exact host, optional port/path, and no credentials, query, fragment or wildcard.") from None


def verify_directory(path):
    info = path.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) & 0o022
    ):
        raise InitError("Runtime and engagement directories must be owned by the current user and not symlinks or group/world writable.")


def verify_marker(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
        raise InitError("Existing active marker is not a regular file owned by the current user.")


def new_file(path, content, *, executable=False):
    mode = 0o700 if executable else 0o600
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "wb") as stream:
        stream.write(content.encode("utf-8") if isinstance(content, str) else content)


def initialize(script_dir, supplied_url):
    target, hostname, port = parse_target(supplied_url)
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        raise InitError("The initializer requires a POSIX filesystem.")
    if os.environ.get("ENGAGEMENT_DIR"):
        raise InitError("ENGAGEMENT_DIR is already set and overrides the active marker. Use an idle session without an engagement override.")
    root = script_dir.parent.resolve(strict=True)
    verify_directory(root)
    if not (root / ".opencode" / "opencode.json").is_file():
        raise InitError("Run the initializer from an installed OpenCode runtime or the checkout's agent directory.")

    # Read the existing static templates, never a previous engagement or seed.
    schema = (script_dir / "schema.sql").read_text(encoding="utf-8")
    intel = (script_dir / "templates" / "intel.md").read_bytes()
    wrapper = (script_dir / "templates" / "rtcurl.sh").read_bytes()
    os.umask(0o077)
    engagements = root / "engagements"
    try:
        engagements.mkdir(mode=0o700)
    except FileExistsError:
        pass
    verify_directory(engagements)
    active = engagements / ".active"
    verify_marker(active)

    now = datetime.now().astimezone()
    host_label = re.sub(r"[^a-z0-9-]", "-", hostname.lower()).strip("-")[:120] or "target"
    name = f"{now:%Y-%m-%d-%H%M%S}-{host_label}"
    destination = engagements / name
    if os.path.lexists(destination):
        raise InitError("An engagement with this timestamp and host already exists. No data was overwritten.")
    start = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Build a complete workspace outside engagements/ so the resolver cannot
    # discover a partially initialized directory via its latest-dir fallback.
    with tempfile.TemporaryDirectory(dir=root, prefix=".init-stage-") as stage:
        workspace = Path(stage) / "workspace"
        workspace.mkdir(mode=0o700)
        metadata = {
            "target": target, "hostname": hostname, "port": port,
            "scope": [hostname], "status": "initialized",
            "start_time": start, "phases_completed": [],
            "current_phase": "not_started", "confirm_mode": "manual",
            "testing_started": False,
        }
        new_file(workspace / "scope.json", json.dumps(metadata, indent=2) + "\n")
        new_file(
            workspace / "log.md",
            f"# Engagement Log\n\n- **Target**: {target}\n"
            f"- **Date**: {now:%Y-%m-%d}\n- **Status**: Initialized (testing not started)\n"
            "\n---\n\nWorkspace initialized and selected; no testing started.\n",
        )
        new_file(
            workspace / "findings.md",
            f"# Findings\n\n- **Target**: {target}\n"
            f"- **Engagement Date**: {now:%Y-%m-%d}\n- **Finding Count**: 0\n\n---\n",
        )
        new_file(workspace / "intel.md", intel)
        new_file(workspace / "auth.json", json.dumps({
            "cookies": {}, "headers": {}, "tokens": {},
            "discovered_credentials": [], "validated_credentials": [], "credentials": [],
        }, indent=2) + "\n")
        for subdirectory in ("tools", "downloads", "scans", "pids"):
            (workspace / subdirectory).mkdir(mode=0o700)
        # Preserve the existing static helper byte-for-byte; never invoke it.
        new_file(workspace / "tools" / "rtcurl", wrapper, executable=True)
        new_file(workspace / "user-agent.txt", "RedteamAgent/manual-init\n")
        new_file(workspace / "cases.db", b"")
        connection = sqlite3.connect(workspace / "cases.db")
        try:
            connection.executescript(schema)
            if connection.execute("SELECT COUNT(*) FROM cases").fetchone()[0] != 0:
                raise InitError("The initialized case database must be empty.")
            connection.commit()
        finally:
            connection.close()

        # Claim only a new destination, then move the prepared directory into
        # it. Never overwrite an existing engagement.
        verify_marker(active)
        try:
            destination.mkdir(mode=0o700)
        except FileExistsError:
            raise InitError("An engagement already exists; no data was overwritten.") from None
        try:
            os.rename(workspace, destination)
        except OSError:
            # This is only the empty reservation we just created.
            try:
                destination.rmdir()
            except OSError:
                pass
            raise

    # Use the same relative marker format as the native resolver. Replace only
    # the marker after successful initialization, never another engagement.
    marker_path = None
    try:
        verify_marker(active)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=engagements, prefix=".active-init-",
            delete=False,
        ) as marker:
            marker_path = Path(marker.name)
            marker.write(f"engagements/{name}\n")
        os.replace(marker_path, active)
    finally:
        if marker_path is not None:
            marker_path.unlink(missing_ok=True)
    return destination


parser = argparse.ArgumentParser(
    description="Initialize and select an engagement without starting testing. A URL is target metadata, not proof of authorization."
)
parser.add_argument("url", help="One HTTP(S) target URL (without credentials or query)")
args = parser.parse_args(sys.argv[2:])
try:
    result = initialize(Path(sys.argv[1]), args.url)
except InitError as exc:
    print(f"FAIL: {exc}", file=sys.stderr)
    sys.exit(1)
except (OSError, UnicodeError, sqlite3.Error, RuntimeError):
    print("FAIL: Could not complete initialization or selection. Inspect local state; no existing engagement data was overwritten.", file=sys.stderr)
    sys.exit(1)

print(f"Initialized and selected engagement: {result}")
print("Testing has not started. Selection is not proof of authorization.")
PY
