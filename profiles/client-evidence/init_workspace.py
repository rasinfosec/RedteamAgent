#!/usr/bin/env python3
"""Create an optional, private directory for client evidence on macOS/Linux."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import re
import stat
import sys


ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
PRIVATE_MODE = 0o700


class WorkspaceError(ValueError):
    """Workspace creation failed without revealing client paths or values."""


def validate_id(value):
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise WorkspaceError("Client and engagement IDs must be explicit, simple identifiers.")


@contextmanager
def private_directory(path, *, dir_fd=None):
    # Open the actual directory, not a symlink, and check its owner and mode
    # using the descriptor. Descendant operations are relative to that handle.
    fd = os.open(
        path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd
    )
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode):
            raise WorkspaceError("Workspace components must be directories.")
        if info.st_uid != os.geteuid():
            raise WorkspaceError("Workspace directories must belong to the current user.")
        if stat.S_IMODE(info.st_mode) != PRIVATE_MODE:
            raise WorkspaceError("Workspace directories must have mode 0700.")
        yield fd
    finally:
        os.close(fd)


def initialize_workspace(root, client_id, engagement_id):
    """Create a new engagement below a private, explicitly chosen root.

    Reuse only a private client directory owned by the current user. Never
    reuse an existing engagement or change existing permissions or contents.
    """
    validate_id(client_id)
    validate_id(engagement_id)
    if (
        os.name != "posix"
        or not hasattr(os, "O_DIRECTORY")
        or not hasattr(os, "O_NOFOLLOW")
        or not hasattr(os, "geteuid")
        or not {os.open, os.mkdir}.issubset(os.supports_dir_fd)
    ):
        raise WorkspaceError("This initializer requires POSIX directory descriptor support.")

    try:
        root = Path(root)
        if not root.is_absolute():
            raise WorkspaceError("An explicit absolute workspace root is required.")
        with private_directory(root) as root_fd:
            try:
                os.mkdir(client_id, PRIVATE_MODE, dir_fd=root_fd)
            except FileExistsError:
                # An existing client directory is acceptable only after the
                # same ownership, type and permissions checks as the root.
                pass
            with private_directory(client_id, dir_fd=root_fd) as client_fd:
                try:
                    os.mkdir(engagement_id, PRIVATE_MODE, dir_fd=client_fd)
                except FileExistsError:
                    raise WorkspaceError("The engagement already exists; nothing will be overwritten.") from None
                # Verify the new directory. Do not repair unexpected modes or
                # clean up automatically if verification fails.
                with private_directory(engagement_id, dir_fd=client_fd):
                    pass
    except OSError:
        raise WorkspaceError(
            "Unable to create or verify a private workspace. Check directory type, "
            "ownership, and permissions. No existing permissions were changed."
        ) from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace-root", type=Path, required=True)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--engagement-id", required=True)
    args = parser.parse_args(argv)
    try:
        initialize_workspace(args.workspace_root, args.client_id, args.engagement_id)
    except WorkspaceError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print("PASS: private evidence workspace created; no testing authorization granted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
