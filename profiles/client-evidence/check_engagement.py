#!/usr/bin/env python3
"""Read-only, offline validation of operator-selected engagement metadata."""

import argparse
from datetime import datetime, timezone
import ipaddress
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


class PreflightError(ValueError):
    """Validation failed; messages must not include client-supplied values."""


ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
UTC_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
MAX_JSON_BYTES = 64 * 1024


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PreflightError("Duplicate JSON key.")
        result[key] = value
    return result


def read_metadata(directory, name):
    path = directory / name
    try:
        if path.is_symlink() or not path.is_file():
            raise PreflightError(f"{name} must be a regular, non-symlink file.")
        with path.open("rb") as stream:
            raw = stream.read(MAX_JSON_BYTES + 1)
        if len(raw) > MAX_JSON_BYTES:
            raise PreflightError(f"{name} exceeds the metadata size limit.")
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except (OSError, ValueError, RecursionError) as exc:
        if isinstance(exc, PreflightError):
            raise
        raise PreflightError(f"{name} is unreadable or invalid JSON.") from None
    if not isinstance(document, dict):
        raise PreflightError(f"{name} must contain a JSON object.")
    return document


def exact_host(value):
    if not isinstance(value, str) or not value or not value.isascii():
        raise PreflightError("Scope entries must be exact ASCII hostnames or IP literals.")
    value = value.lower()
    try:
        # Zone identifiers are interface-specific and not supported here.
        if "%" not in value:
            return str(ipaddress.ip_address(value))
    except ValueError:
        pass
    if len(value) > 253 or any(
        not DNS_LABEL.fullmatch(label) for label in value.split(".")
    ):
        raise PreflightError("Scope entries must be exact hostnames or IP literals; wildcards are not accepted.")
    # Reject ambiguous numeric forms rather than treating them as DNS names.
    if all(label.isdigit() for label in value.split(".")):
        raise PreflightError("Ambiguous numeric hostname.")
    return value


def host_set(values):
    if not isinstance(values, list) or not values:
        raise PreflightError("Scope must be a nonempty list of exact hosts.")
    result = set()
    for value in values:
        host = exact_host(value)
        if host in result:
            raise PreflightError("Duplicate scope host.")
        result.add(host)
    return result


def target_host(value):
    if not isinstance(value, str) or any(ord(ch) <= 32 or ord(ch) == 127 for ch in value):
        raise PreflightError("Target must be a valid HTTP or HTTPS URL without credentials.")
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.netloc
            or parsed.hostname is None
            or parsed.username is not None
            or parsed.password is not None
            or "\\" in parsed.netloc
            or parsed.port == 0
        ):
            raise ValueError
        return exact_host(parsed.hostname)
    except ValueError:
        raise PreflightError("Target must be a valid HTTP or HTTPS URL without credentials.") from None


def expires_at(value):
    if not isinstance(value, str) or not UTC_TIMESTAMP.fullmatch(value):
        raise PreflightError("expires_at must be a UTC timestamp in YYYY-MM-DDTHH:MM:SSZ format.")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise PreflightError("expires_at is not a valid UTC timestamp.") from None


def validate_engagement(root, client_id, engagement_id, *, now=None):
    """Check metadata consistency only; do not return or log sensitive data."""
    if not ID_PATTERN.fullmatch(client_id) or not ID_PATTERN.fullmatch(engagement_id):
        raise PreflightError("Client and engagement IDs must be explicit, simple identifiers.")
    try:
        root = Path(root)
        if root.is_symlink() or not root.is_dir():
            raise PreflightError("The explicit engagement root must be an existing directory, not a symlink.")
        root = root.resolve(strict=True)
        directory = root / engagement_id
        if directory.is_symlink() or not directory.is_dir():
            raise PreflightError("The explicit engagement must be an existing direct child directory, not a symlink.")
        directory = directory.resolve(strict=True)
        if directory.parent != root:
            raise PreflightError("Engagement directory is outside the selected root.")
    except (OSError, RuntimeError):
        raise PreflightError("Cannot resolve the explicit engagement directory.") from None

    authorization = read_metadata(directory, "client-authorization.json")
    scope = read_metadata(directory, "scope.json")
    if authorization.get("client_id") != client_id:
        raise PreflightError("Client identity does not match the operator selection.")
    if authorization.get("engagement_id") != engagement_id:
        raise PreflightError("Engagement identity does not match the operator selection.")
    current_time = now if now is not None else datetime.now(timezone.utc)
    if expires_at(authorization.get("expires_at")) <= current_time:
        raise PreflightError("Recorded authorization has expired.")
    approved = host_set(authorization.get("approved_hosts"))
    configured = host_set(scope.get("scope"))
    target = target_host(scope.get("target"))
    if exact_host(scope.get("hostname")) != target:
        raise PreflightError("Target and scope hostname do not agree.")
    if target not in configured:
        raise PreflightError("Target is absent from the configured scope.")
    if not configured.issubset(approved):
        raise PreflightError("Configured scope exceeds the recorded approved hosts.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engagement-root", type=Path, required=True)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--engagement-id", required=True)
    args = parser.parse_args(argv)
    try:
        validate_engagement(args.engagement_root, args.client_id, args.engagement_id)
    except PreflightError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print("PASS: offline metadata consistency checks only; no execution authorization granted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
