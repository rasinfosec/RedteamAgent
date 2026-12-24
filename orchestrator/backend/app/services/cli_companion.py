"""Read-only views of an explicitly configured CLI engagement directory.

No runtime helpers are imported or invoked. The CLI is the sole writer of
engagement files. Operator notes belong to the web application's data directory.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterator

DOCUMENTS = {
    "findings.md": "Findings and evidence",
    "report.md": "Report",
    "log.md": "Engagement log",
    "intel.md": "Intelligence summary",
}
MAX_DOCUMENT_BYTES = 512 * 1024
MAX_METADATA_BYTES = 64 * 1024
MAX_NOTE_BYTES = 100 * 1024
MAX_ENGAGEMENTS = 500
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,191}\Z")
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


class CompanionNotFound(Exception):
    pass


@contextmanager
def open_directory(path: Path | str, parent: int | None = None) -> Iterator[int]:
    fd = os.open(path, DIR_FLAGS, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def engagement_directory(root: Path, name: str) -> Iterator[int]:
    if not NAME.fullmatch(name):
        raise CompanionNotFound
    try:
        with open_directory(root) as parent, open_directory(name, parent) as child:
            yield child
    except OSError as exc:
        raise CompanionNotFound from exc


def read_regular(parent: int, name: str, limit: int) -> tuple[str, bool, float]:
    """Never follow links, open devices, or read an unbounded file."""
    before = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise OSError("Not an ordinary engagement file")
    fd = os.open(name, FILE_FLAGS, dir_fd=parent)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or (info.st_dev, info.st_ino) != (before.st_dev, before.st_ino)):
            raise OSError("Not an ordinary engagement file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(limit + 1)
        return raw[:limit].decode("utf-8", errors="replace"), len(raw) > limit, info.st_mtime
    finally:
        os.close(fd)


def timestamp(value: float) -> str:
    return datetime.fromtimestamp(value, UTC).isoformat()


def short_text(value: object, limit: int = 512) -> str:
    return value[:limit] if isinstance(value, str) else ""


def metadata(fd: int) -> tuple[dict, float]:
    try:
        raw, truncated, modified = read_regular(fd, "scope.json", MAX_METADATA_BYTES)
        if truncated:
            raise ValueError("Scope record is too large")
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get("target"), str):
            raise ValueError("Invalid scope record")
        return data, modified
    except (OSError, ValueError, RecursionError) as exc:
        raise CompanionNotFound from exc


def available_documents(fd: int) -> list[dict]:
    result = []
    for name, label in DOCUMENTS.items():
        try:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
            result.append({
                "name": name, "label": label, "bytes": info.st_size,
                "updated_at": timestamp(info.st_mtime),
            })
    return result


def describe(fd: int, name: str, active: str) -> dict:
    data, modified = metadata(fd)
    documents = available_documents(fd)
    phases = data.get("phases_completed")
    phases = phases if isinstance(phases, list) else []
    return {
        "id": name,
        "target": short_text(data.get("target")),
        "status": short_text(data.get("status"), 80) or "unknown",
        "current_phase": short_text(data.get("current_phase"), 80) or "unknown",
        "phases_completed": [short_text(p, 80) for p in phases[:50] if isinstance(p, str)],
        "testing_started": data.get("testing_started") if isinstance(data.get("testing_started"), bool) else None,
        "active": name == active,
        "updated_at": max([timestamp(modified)] + [doc["updated_at"] for doc in documents]),
        "documents": documents,
    }


def active_name(root: Path, fd: int) -> str:
    try:
        text, truncated, _ = read_regular(fd, ".active", 4096)
        if truncated:
            return ""
        marker = Path(text.strip())
        if marker.is_absolute():
            marker = marker.relative_to(root.absolute())
        elif len(marker.parts) == 2 and marker.parts[0] == root.name:
            marker = Path(marker.name)
        if len(marker.parts) == 1 and NAME.fullmatch(marker.name):
            return marker.name
    except (OSError, ValueError):
        pass
    return ""


def list_engagements(root: Path) -> dict:
    with open_directory(root) as parent:
        active = active_name(root, parent)
        names = sorted((n for n in os.listdir(parent) if NAME.fullmatch(n)), reverse=True)
        result = []
        # Limit work on unusually large directories; never fall back to a
        # different directory when the selected one disappears.
        for name in names[:MAX_ENGAGEMENTS]:
            try:
                with open_directory(name, parent) as fd:
                    result.append(describe(fd, name, active))
            except (OSError, CompanionNotFound):
                continue
    result.sort(key=lambda item: item["updated_at"], reverse=True)
    return {"engagements": result, "limited": len(names) > MAX_ENGAGEMENTS}


def read_document(root: Path, engagement_id: str, name: str) -> dict:
    if name not in DOCUMENTS:
        raise CompanionNotFound
    with engagement_directory(root, engagement_id) as fd:
        metadata(fd)
        try:
            content, truncated, modified = read_regular(fd, name, MAX_DOCUMENT_BYTES)
        except OSError as exc:
            raise CompanionNotFound from exc
    return {
        "name": name, "content": content, "truncated": truncated,
        "updated_at": timestamp(modified),
    }


def engagement_key(root: Path, owner_id: int, engagement_id: str) -> str:
    # Revalidate the engagement on every access; notes cannot create a CLI
    # directory or be used as an arbitrary file read/write interface.
    with engagement_directory(root, engagement_id) as fd:
        data, _ = metadata(fd)
    identity = json.dumps([str(root.absolute()), owner_id, engagement_id, data.get("start_time")])
    return hashlib.sha256(identity.encode()).hexdigest()


def _notes_path(data_dir: Path, root: Path, owner_id: int, engagement_id: str) -> Path:
    digest = engagement_key(root, owner_id, engagement_id)
    path = data_dir / "companion-notes" / (digest + ".txt")
    # Notes must never be written anywhere within the CLI directory.
    if path.parent.resolve().is_relative_to(root.resolve()):
        raise OSError("Web notes must be outside the CLI engagement directory")
    return path


def read_notes(data_dir: Path, root: Path, owner_id: int, engagement_id: str) -> str:
    path = _notes_path(data_dir, root, owner_id, engagement_id)
    try:
        with open_directory(path.parent) as fd:
            content, truncated, _ = read_regular(fd, path.name, MAX_NOTE_BYTES)
            if truncated:
                raise OSError("Notes file exceeds size limit")
            return content
    except FileNotFoundError:
        return ""


def write_notes(data_dir: Path, root: Path, owner_id: int, engagement_id: str, content: str) -> None:
    path = _notes_path(data_dir, root, owner_id, engagement_id)
    if len(content.encode("utf-8")) > MAX_NOTE_BYTES:
        raise ValueError("Notes are too large")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".note-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
