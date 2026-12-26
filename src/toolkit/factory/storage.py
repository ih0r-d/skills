"""Keep the Teams trace and its reservations in a private operator directory."""

import os
from pathlib import Path
import stat


def _reject_repository(path):
    if (os.path.lexists(path / ".git")
            or ((path / "HEAD").is_file() and (path / "objects").is_dir())):
        raise ValueError("repository cannot contain storage")


def check_state(root: Path, workspace: Path):
    if root.anchor != "/" or ".." in root.parts or root == Path("/"):
        raise ValueError("absolute local state directory required")
    if root.is_relative_to(workspace) or workspace.is_relative_to(root):
        raise ValueError("workspace overlaps storage")
    for parent in reversed(root.parents):
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.geteuid())
                or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)):
            raise ValueError("untrusted storage parent")
        _reject_repository(parent)
    _reject_repository(root)
    info = root.lstat()
    if info.st_uid != os.geteuid() or info.st_mode != stat.S_IFDIR | 0o700:
        raise ValueError("private operator directory required")
