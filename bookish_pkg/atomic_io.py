"""
Atomic file writing helpers.

Bookish persists its cache and session data as JSON. Writing directly with
``json.dump(..., open(path, "w"))`` leaves the file truncated/empty if the
process dies mid-write. These helpers write to a temporary file in the same
directory and then atomically replace the destination with ``os.replace``.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
from typing import Any


def _ensure_parent(path: str) -> str:
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    return parent


def _preserve_mode(tmp_path: str, path: str) -> None:
    """Keep the permissions of an existing destination file."""
    if not os.path.exists(path):
        return
    try:
        os.chmod(tmp_path, stat.S_IMODE(os.stat(path).st_mode))
    except OSError:
        pass


def atomic_write_text(path: str, text: str, encoding: str = "utf-8") -> None:
    """Write ``text`` to ``path`` atomically."""
    parent = _ensure_parent(path)
    fd, tmp_path = tempfile.mkstemp(
        dir=parent, prefix=".bookish_tmp_", suffix=os.path.basename(path)
    )
    try:
        with os.fdopen(fd, "w", encoding=encoding) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        _preserve_mode(tmp_path, path)
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def atomic_write_bytes(path: str, data: bytes) -> None:
    """Write binary ``data`` to ``path`` atomically."""
    parent = _ensure_parent(path)
    fd, tmp_path = tempfile.mkstemp(
        dir=parent, prefix=".bookish_tmp_", suffix=os.path.basename(path)
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _preserve_mode(tmp_path, path)
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def atomic_write_json(path: str, data: Any, indent: int = 2) -> None:
    """Serialize ``data`` as JSON and write it atomically to ``path``."""
    payload = json.dumps(data, indent=indent, ensure_ascii=False)
    atomic_write_text(path, payload)


def backup_file(path: str, suffix: str = ".bak") -> bool:
    """Copy an existing file to ``path + suffix`` before overwriting it."""
    if not os.path.exists(path):
        return False
    backup_path = path + suffix
    try:
        shutil.copy2(path, backup_path)
        return True
    except OSError:
        return False
