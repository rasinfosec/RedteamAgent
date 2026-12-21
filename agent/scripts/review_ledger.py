#!/usr/bin/env python3
"""Human-operated, local approval records. Does not execute or authorize tools."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
from urllib.parse import urlsplit
from uuid import uuid4

OPERATIONS = ("review-http-evidence", "review-source", "review-report", "manual-validation-review")


def utc_now():
    return datetime.now(timezone.utc)


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("expiry must include a timezone")
    return parsed.astimezone(timezone.utc)


def canonical_url(value):
    """Strict exact URL labels for evidence, never a network destination resolver."""
    if not value.isascii() or any(ch.isspace() or ord(ch) < 33 for ch in value):
        raise ValueError("URL must be plain ASCII without whitespace")
    if any(ch in value for ch in ("?", "#", "\\", "%", "@", "*")):
        raise ValueError("URL must not include credentials, queries, fragments, escaping or wildcards")
    u = urlsplit(value)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("provide an explicit HTTP or HTTPS URL")
    if u.username or u.password:
        raise ValueError("credentials in URLs are not permitted")
    if ":" in u.hostname:
        host = "[" + u.hostname.lower() + "]"
    else:
        host = u.hostname.lower()
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host):
            raise ValueError("invalid host label")
    port = u.port
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("invalid port")
    if port is not None and port != {"http": 80, "https": 443}[u.scheme]:
        host += f":{port}"
    path = u.path or "/"
    if not re.fullmatch(r"/[A-Za-z0-9._~/-]*", path) or any(
            part in (".", "..") for part in path.split("/")) or "//" in path:
        raise ValueError("use an unambiguous literal path")
    return f"{u.scheme}://{host}{path}"


def detail(value):
    value = value.strip()
    if not value or len(value) > 1500 or any(ord(c) < 32 for c in value):
        raise ValueError("provide a nonempty single-line description, at most 1500 characters")
    return value


@contextmanager
def open_ledger(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        raise ValueError("ledger must be a private regular file (mode 0600)")
    if info.st_uid != os.getuid():
        raise ValueError("ledger must be owned by the current user")
    conn = sqlite3.connect(path, timeout=5)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        with conn:
            yield conn
    finally:
        conn.close()


def init_ledger(path, scope_id, urls, expires, human, now=None):
    now = now or utc_now()
    expiry = timestamp(expires)
    if expiry <= now:
        raise ValueError("scope must expire in the future")
    targets = sorted({canonical_url(url) for url in urls})
    if not targets:
        raise ValueError("at least one exact URL is required")
    scope_id, human = detail(scope_id), detail(human)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with open_ledger(path) as db:
        db.executescript("""
            CREATE TABLE scope (id TEXT PRIMARY KEY, human TEXT NOT NULL,
                               created TEXT NOT NULL, expires TEXT NOT NULL);
            CREATE TABLE urls (url TEXT PRIMARY KEY);
            CREATE TABLE requests (
              id TEXT PRIMARY KEY, url TEXT NOT NULL REFERENCES urls(url),
              operation TEXT NOT NULL, finding TEXT NOT NULL, objective TEXT NOT NULL,
              limits TEXT NOT NULL, stop_conditions TEXT NOT NULL, created TEXT NOT NULL);
            CREATE TABLE decisions (
              request_id TEXT PRIMARY KEY REFERENCES requests(id),
              decision TEXT NOT NULL CHECK (decision IN ('approve-review','reject')),
              human TEXT NOT NULL, rationale TEXT NOT NULL, created TEXT NOT NULL);
        """)
        db.execute("INSERT INTO scope VALUES (?, ?, ?, ?)",
                   (scope_id, human, now.isoformat(), expiry.isoformat()))
        db.executemany("INSERT INTO urls VALUES (?)", [(url,) for url in targets])
    return {"scope": scope_id, "urls": targets, "expires": expiry.isoformat(),
            "notice": "Evidence review records only; no tool access is granted."}


def active_scope(db, now):
    scope = db.execute("SELECT * FROM scope").fetchone()
    if not scope or timestamp(scope["expires"]) <= now:
        raise ValueError("scope missing or expired")
    return scope


def request_review(path, url, operation, finding, objective, limits, stop, now=None):
    now = now or utc_now()
    url = canonical_url(url)
    if operation not in OPERATIONS:
        raise ValueError("operation is not an allowed review category")
    fields = tuple(map(detail, (finding, objective, limits, stop)))
    request_id = str(uuid4())
    with open_ledger(path) as db:
        db.execute("BEGIN IMMEDIATE")
        active_scope(db, now)
        if not db.execute("SELECT url FROM urls WHERE url=?", (url,)).fetchone():
            raise ValueError("URL is outside the exact documented scope")
        db.execute("INSERT INTO requests VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (request_id, url, operation, *fields, now.isoformat()))
    return {"request_id": request_id, "status": "pending", "operation": operation,
            "notice": "Review documentation only; no target operation will execute."}


def decide(path, request_id, decision, human, rationale, now=None):
    now = now or utc_now()
    if decision not in ("approve-review", "reject"):
        raise ValueError("decision must approve review or reject")
    human, rationale = detail(human), detail(rationale)
    with open_ledger(path) as db:
        db.execute("BEGIN IMMEDIATE")
        if decision == "approve-review":
            active_scope(db, now)
        if not db.execute("SELECT id FROM requests WHERE id=?", (request_id,)).fetchone():
            raise ValueError("unknown request")
        if db.execute("SELECT request_id FROM decisions WHERE request_id=?", (request_id,)).fetchone():
            raise ValueError("request already decided; create a new request for another review")
        db.execute("INSERT INTO decisions VALUES (?, ?, ?, ?, ?)",
                   (request_id, decision, human, rationale, now.isoformat()))
    return {"request_id": request_id, "decision": decision,
            "notice": "Human decision recorded. No execution permission or approval token issued."}


def show(path, now=None):
    now = now or utc_now()
    with open_ledger(path) as db:
        scope = dict(db.execute("SELECT * FROM scope").fetchone())
        urls = [row["url"] for row in db.execute("SELECT url FROM urls ORDER BY url")]
        requests = [dict(row) for row in db.execute("""
            SELECT r.*, d.decision, d.human AS decided_by, d.rationale,
                   d.created AS decided_at
            FROM requests r LEFT JOIN decisions d ON r.id=d.request_id
            ORDER BY r.created, r.id
        """)]
    return {"scope": scope, "expired": timestamp(scope["expires"]) <= now, "urls": urls,
            "requests": requests, "notice": "Records are not execution authorizations."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True, type=Path, help="private external ledger path")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--scope-id", required=True)
    init.add_argument("--url", required=True, action="append")
    init.add_argument("--expires", required=True, help="ISO 8601 timestamp with timezone")
    init.add_argument("--human", required=True)
    req = commands.add_parser("request")
    req.add_argument("--url", required=True)
    req.add_argument("--operation", required=True, choices=OPERATIONS)
    req.add_argument("--finding", required=True)
    req.add_argument("--objective", required=True)
    req.add_argument("--limits", required=True)
    req.add_argument("--stop", required=True)
    dec = commands.add_parser("decide")
    dec.add_argument("request_id")
    dec.add_argument("--decision", required=True, choices=("approve-review", "reject"))
    dec.add_argument("--human", required=True)
    dec.add_argument("--rationale", required=True)
    commands.add_parser("show")
    args = parser.parse_args()
    try:
        if args.command == "init":
            result = init_ledger(args.ledger, args.scope_id, args.url, args.expires, args.human)
        elif args.command == "request":
            result = request_review(args.ledger, args.url, args.operation, args.finding,
                                    args.objective, args.limits, args.stop)
        elif args.command == "decide":
            result = decide(args.ledger, args.request_id, args.decision, args.human, args.rationale)
        else:
            result = show(args.ledger)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Rejected: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
