#!/usr/bin/env python3
"""One-time, human-approved HTTP security-header inspection.

This is intentionally not a general scanner, request client, or exploit runner.
"""
import argparse
from contextlib import contextmanager, ExitStack
from datetime import datetime, timedelta, timezone
import json
import ipaddress
import os
from pathlib import Path
import re
import socket
import ssl
import sqlite3
import stat
import sys
import time
from uuid import uuid4
from urllib.parse import urlsplit

OPERATION = "http-security-header-presence"
TOOL = "inspect_approved_headers"
MAX_HEADER_BYTES = 16_384
DEADLINE_SECONDS = 3
APPROVAL_SECONDS = 120
PENDING_SECONDS = 600
PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
HEADER_NAMES = (
    "content-security-policy", "x-content-type-options", "x-frame-options",
    "referrer-policy", "permissions-policy",
)


def now_utc():
    return datetime.now(timezone.utc)


def parse_time(value):
    return datetime.fromisoformat(value)


def validate_url(url):
    """Exact authorized HTTPS URL or fixed numeric loopback static lab fixture."""
    if not isinstance(url, str) or len(url) > 512 or not url.isascii():
        raise ValueError("expected a short exact ASCII URL")
    loopback = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{3,4})/demo", url)
    if loopback and 1024 <= int(loopback.group(1)) <= 65535:
        return ("http", "127.0.0.1", int(loopback.group(1)), "/demo")
    if not re.fullmatch(r"https://[a-z0-9.-]+(?:/[A-Za-z0-9._~/-]*)?", url):
        raise ValueError("use an exact HTTPS DNS hostname and literal path or the local /demo fixture")
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    labels = host.split(".")
    if len(host) > 253 or len(labels) < 2 or any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in labels):
        raise ValueError("invalid DNS hostname")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("HTTPS targets must use a DNS hostname, not an IP literal")
    if labels[-1].isdigit() or host.endswith((".localhost", ".local", ".internal", ".home", ".lan")):
        raise ValueError("local or non-DNS hostname is not supported")
    path = parsed.path or "/"
    if "//" in path or any(part in (".", "..") for part in path.split("/")):
        raise ValueError("ambiguous URL path is not supported")
    return ("https", host, 443, path)


def public_endpoint(host, port):
    """Resolve just once; reject any non-public answer and pin the chosen address."""
    endpoints = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    if not endpoints:
        raise ValueError("DNS resolution returned no addresses")
    chosen = None
    for family, kind, proto, _, sockaddr in endpoints:
        if family not in (socket.AF_INET, socket.AF_INET6) or sockaddr[1] != port:
            raise ValueError("unsupported DNS result")
        ip = ipaddress.ip_address(sockaddr[0])
        if (not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_multicast or ip.is_reserved or ip.is_unspecified
                or (ip.version == 6 and (ip.ipv4_mapped is not None or sockaddr[3] != 0))):
            raise ValueError("non-public DNS answer rejected")
        if chosen is None:
            chosen = (family, sockaddr)
    return chosen


def check_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("invalid request ID")


@contextmanager
def database(path):
    path = Path(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("ledger must be a private regular file owned by this user")
    conn = sqlite3.connect(path, timeout=3)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def get_record(db, request_id):
    check_id(request_id)
    row = db.execute("SELECT * FROM lab_request WHERE id=?", (request_id,)).fetchone()
    if not row:
        raise ValueError("unknown request")
    validate_url(row["url"])
    if row["operation"] != OPERATION:
        raise ValueError("operation not supported")
    return row


def prepare(path, url, now=None):
    now = now or now_utc()
    validate_url(url)
    request_id = uuid4().hex
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with database(path) as db:
        db.execute("""CREATE TABLE lab_request (
          id TEXT PRIMARY KEY, operation TEXT NOT NULL, url TEXT NOT NULL,
          state TEXT NOT NULL CHECK (state IN
            ('pending','approved','rejected','running','completed','failed')),
          requested_at TEXT NOT NULL, request_expires TEXT NOT NULL,
          decided_at TEXT, approval_expires TEXT, attempted_at TEXT,
          finished_at TEXT, result TEXT)""")
        db.execute("""INSERT INTO lab_request
          (id, operation, url, state, requested_at, request_expires)
          VALUES (?, ?, ?, 'pending', ?, ?)""",
          (request_id, OPERATION, url, now.isoformat(),
           (now + timedelta(seconds=PENDING_SECONDS)).isoformat()))
    return {"request_id": request_id, "operation": OPERATION, "url": url,
            "state": "pending", "request_expires": (now + timedelta(seconds=PENDING_SECONDS)).isoformat()}


def decide(path, request_id, approve, now=None):
    """Record one decision; CLI approval requires a separate interactive terminal."""
    now = now or now_utc()
    with database(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = get_record(db, request_id)
        if row["state"] != "pending":
            raise ValueError("request already decided or attempted")
        if approve and parse_time(row["request_expires"]) <= now:
            raise ValueError("pending request expired")
        expiry = min(parse_time(row["request_expires"]), now + timedelta(seconds=APPROVAL_SECONDS))
        state = "approved" if approve else "rejected"
        db.execute("UPDATE lab_request SET state=?, decided_at=?, approval_expires=? WHERE id=?",
                   (state, now.isoformat(), expiry.isoformat() if approve else None, request_id))
    return {"request_id": request_id, "state": state,
            "approval_expires": expiry.isoformat() if approve else None}


def status(path):
    with database(path) as db:
        row = db.execute("SELECT * FROM lab_request").fetchone()
        if not row or db.execute("SELECT count(*) FROM lab_request").fetchone()[0] != 1:
            raise ValueError("invalid ledger")
        return dict(get_record(db, row["id"]))


def claim(path, request_id, now):
    """Atomically consume approval before any network operation; failures do not restore it."""
    with database(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = get_record(db, request_id)
        if row["state"] != "approved":
            raise ValueError("a new, unused human approval is required")
        expiry = parse_time(row["approval_expires"])
        if expiry <= now or parse_time(row["request_expires"]) <= now:
            raise ValueError("approval expired")
        db.execute("UPDATE lab_request SET state='running', attempted_at=? WHERE id=?",
                   (now.isoformat(), request_id))
        return row["url"], expiry


def inspect_headers(url, not_after=None):
    """One ordinary HEAD, with no credentials, redirect, payload, retries, or body output."""
    scheme, host, port, path = validate_url(url)
    deadline = time.monotonic() + DEADLINE_SECONDS

    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0 or (not_after is not None and now_utc() >= not_after):
            raise TimeoutError("header check deadline or approval expiry reached")
        return seconds

    # TLS on normal HTTPS targets is verified; only the fixed loopback demo allows HTTP.
    family, address = public_endpoint(host, port) if scheme == "https" else (
        socket.AF_INET, ("127.0.0.1", port))
    host_header = host if scheme == "https" else f"{host}:{port}"
    request = (
        f"HEAD {path} HTTP/1.1\r\nHost: {host_header}\r\n"
        "Connection: close\r\nUser-Agent: RedteamAgent-HeaderCheck/1\r\n\r\n"
    ).encode("ascii")
    buffer = bytearray()
    with ExitStack() as stack:
        raw = stack.enter_context(socket.socket(family, socket.SOCK_STREAM))
        raw.settimeout(remaining())
        raw.connect(address)
        conn = raw
        if scheme == "https":
            context = ssl.create_default_context()
            conn = stack.enter_context(context.wrap_socket(
                raw, server_hostname=host, do_handshake_on_connect=False))
            conn.settimeout(remaining())
            conn.do_handshake()
        conn.settimeout(remaining())
        conn.sendall(request)
        while b"\r\n\r\n" not in buffer and len(buffer) < MAX_HEADER_BYTES:
            conn.settimeout(remaining())
            chunk = conn.recv(min(4096, MAX_HEADER_BYTES - len(buffer)))
            if not chunk:
                break
            buffer.extend(chunk)
    if b"\r\n\r\n" not in buffer:
        raise ValueError("incomplete or oversized response headers")
    header_bytes = bytes(buffer).split(b"\r\n\r\n", 1)[0]
    lines = header_bytes.split(b"\r\n")
    match = re.fullmatch(rb"HTTP/1\.[01] ([1-5][0-9]{2})(?: [^\r\n]*)?", lines[0])
    if not match:
        raise ValueError("invalid HTTP response")
    code = int(match.group(1))
    if not 200 <= code < 300:
        return {"status": code, "outcome": "stopped: expected successful response",
                "redirect_followed": False}
    seen = set()
    for line in lines[1:]:
        name, sep, _value = line.partition(b":")
        if not sep or not re.fullmatch(rb"[A-Za-z0-9!#$%&'*+.^_`|~-]+", name):
            raise ValueError("invalid response header")
        seen.add(name.decode("ascii").lower())
    return {"status": code, "outcome": "header presence observed",
            "headers_present": {name: name in seen for name in (
                (*HEADER_NAMES, "strict-transport-security") if scheme == "https" else HEADER_NAMES)},
            "redirect_followed": False,
            "note": "Presence/absence only; not evidence of exploitability. HTTPS uses certificate verification; no TLS vulnerability probes."}


def execute_approved(path, request_id):
    url, expiry = claim(path, request_id, now_utc())
    try:
        if now_utc() >= expiry:
            raise TimeoutError("approval expired before connection")
        result = inspect_headers(url, expiry)
        state = "completed"
    except (OSError, ValueError):
        # No remote-supplied text, raw headers, exception strings or bodies in output.
        result = {"outcome": "stopped: connection, timeout, or response validation failed"}
        state = "failed"
    with database(path) as db:
        db.execute("""UPDATE lab_request SET state=?, finished_at=?, result=?
                      WHERE id=? AND state='running'""",
                   (state, now_utc().isoformat(), json.dumps(result), request_id))
    return {"request_id": request_id, "state": state, "operation": OPERATION,
            "url": url, **result}


TOOL_SCHEMA = {
    "name": TOOL,
    "description": "Inspect header presence on one preapproved exact HTTPS URL or local /demo fixture. "
                   "Requires a fresh one-time human approval; no URL or request override.",
    "inputSchema": {"type": "object", "properties": {
        "request_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"}},
                    "required": ["request_id"], "additionalProperties": False}
}


def dispatch(path, message):
    """Minimal legacy MCP stdio surface; no approval, shell, resource or other methods."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    if "id" not in message:
        return None
    response = {"jsonrpc": "2.0", "id": message["id"]}
    method = message.get("method")
    params = message.get("params", {})
    if not isinstance(params, dict):
        return {**response, "error": {"code": -32602, "message": "Invalid parameters"}}
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {"protocolVersion": version if version in PROTOCOLS else PROTOCOLS[-1],
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "approved-header-check", "version": "1.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [TOOL_SCHEMA]}
    elif method == "tools/call":
        args = params.get("arguments")
        if params.get("name") != TOOL or not isinstance(args, dict) or set(args) != {"request_id"}:
            return {**response, "error": {"code": -32602, "message": "Only the approved header check is available"}}
        try:
            data = execute_approved(path, args["request_id"])
            result = {"content": [{"type": "text", "text": json.dumps(data)}],
                      "isError": data["state"] != "completed"}
        except (ValueError, OSError, sqlite3.Error):
            result = {"content": [{"type": "text", "text": "Denied: missing, invalid, expired or consumed approval."}],
                      "isError": True}
    else:
        return {**response, "error": {"code": -32601, "message": "Method not available"}}
    return {**response, "result": result}


def serve(path):
    # Only the MCP JSON-RPC wire goes to stdout. Stop on oversized input.
    while True:
        line = sys.stdin.buffer.readline(16_385)
        if not line or len(line) > 16_384:
            return
        try:
            message = json.loads(line)
        except (ValueError, UnicodeError):
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            reply = dispatch(path, message)
        if reply is not None:
            print(json.dumps(reply), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--url", required=True)
    for command in ("approve", "reject"):
        sub = commands.add_parser(command)
        sub.add_argument("request_id")
    commands.add_parser("show")
    commands.add_parser("serve")
    args = parser.parse_args()
    try:
        if args.command == "serve":
            serve(args.ledger)
            return
        if args.command == "prepare":
            result = prepare(args.ledger, args.url)
        elif args.command in ("approve", "reject"):
            record = status(args.ledger)
            if record["id"] != args.request_id:
                raise ValueError("request ID mismatch")
            if args.command == "approve":
                if not sys.stdin.isatty() or not sys.stdout.isatty():
                    raise ValueError("approval requires a human interactive terminal")
                print(f"One HEAD request to {record['url']} (explicitly authorized target only).")
                print("No redirects, credentials, payloads or repeat requests. Confirm you are authorized to inspect this exact URL.")
                if input(f"Type APPROVE {args.request_id} to approve: ") != f"APPROVE {args.request_id}":
                    raise ValueError("approval not confirmed")
            result = decide(args.ledger, args.request_id, args.command == "approve")
        else:
            result = status(args.ledger)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, sqlite3.Error, EOFError) as exc:
        parser.exit(1, f"Rejected: {exc}\n")


if __name__ == "__main__":
    main()
