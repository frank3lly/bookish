"""
Serialization and validation for Bookish's on-disk cache.

Responsibilities:
- Read ``assignments.json`` defensively (legacy fields, corrupted files).
- Migrate old entries into :class:`Assignment` instances.
- Write the cache atomically and keep a ``.bak`` copy of the previous file.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Iterable

from bookish_pkg.atomic_io import atomic_write_json, backup_file
from bookish_pkg.models import Assignment, CacheCorruptedError

log = logging.getLogger(__name__)


def _read_json(path: str):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def load_assignments(path: str) -> list[Assignment]:
    """Load and validate the assignment cache.

    A corrupt primary file falls back to ``<path>.bak``. If neither can be
    read, :class:`CacheCorruptedError` is raised with an actionable message.
    """
    if not os.path.exists(path):
        return []

    candidates = [path, path + ".bak"]
    last_error: Exception | None = None

    for candidate in candidates:
        if not os.path.exists(candidate):
            continue
        try:
            raw = _read_json(candidate)
        except (json.JSONDecodeError, OSError, UnicodeDecodeError) as exc:
            last_error = exc
            log.warning("Could not read assignments cache '%s': %s", candidate, exc)
            continue

        if not isinstance(raw, list):
            last_error = ValueError(
                f"Expected a list in '{candidate}', got {type(raw).__name__}"
            )
            log.warning(str(last_error))
            continue

        assignments_by_url: dict[str, Assignment] = {}
        order: list[str] = []
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                log.warning("Skipping non-dict assignment at index %s", index)
                continue
            if not item.get("url") or not item.get("title"):
                log.warning("Skipping assignment without url/title at index %s", index)
                continue
            try:
                assignment = Assignment.from_dict(item)
            except Exception as exc:  # pragma: no cover - defensive
                log.warning("Skipping malformed assignment at index %s: %s", index, exc)
                continue

            existing = assignments_by_url.get(assignment.url)
            if existing is None:
                order.append(assignment.url)
                assignments_by_url[assignment.url] = assignment
            elif assignment.scraped_at >= existing.scraped_at:
                # Duplicate URLs in old caches: keep the newest entry.
                assignments_by_url[assignment.url] = assignment

        return [assignments_by_url[url] for url in order]

    raise CacheCorruptedError(
        f"The assignments cache '{path}' is corrupted or unreadable. "
        "Run 'bookish --refresh' to rebuild it from Moodle. "
        f"Details: {last_error}"
    )


def assignment_to_dict(assignment: Assignment | dict) -> dict:
    """Return a JSON-serializable dictionary for an assignment."""
    if isinstance(assignment, Assignment):
        return assignment.to_dict()
    # Normalize legacy dicts so runtime-only datetime objects never reach JSON.
    return Assignment.from_dict(assignment).to_dict()


def save_assignments(path: str, assignments: Iterable[Assignment | dict]) -> None:
    """Persist assignments atomically, keeping a backup of the previous cache."""
    data = [assignment_to_dict(assignment) for assignment in assignments]
    backup_file(path)
    atomic_write_json(path, data)


def load_assignments_as_dicts(path: str) -> list[dict]:
    """Convenience helper for callers that still expect plain dictionaries."""
    return [assignment.to_dict() for assignment in load_assignments(path)]
