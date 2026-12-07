"""
Stable, collision-resistant paths for generated assignment artifacts.

Historically Bookish derived draft/PDF/handoff filenames only from the
assignment title. If a teacher renamed a task, previous work became orphaned.
These helpers keep the legacy path when an old file exists and otherwise use a
stable ``<id>_<slug>`` basename for new files.
"""

from __future__ import annotations

import os

from bookish_pkg.config import (
    DEFAULT_OUTPUT_DIR,
    DRAFTS_DIR,
    HANDOFF_DIR,
    PDFS_DIR,
    PRESENTATIONS_DIR,
)
from bookish_pkg.models import Assignment


def _field(assignment: Assignment | dict, name: str, default: str = "") -> str:
    if isinstance(assignment, Assignment):
        return str(getattr(assignment, name, default) or default)
    return str(assignment.get(name, default) or default)


def assignment_work_dir(assignment: Assignment | dict, base_dir: str) -> str:
    """Return a stable, collision-resistant directory for an assignment."""
    return os.path.join(base_dir, stable_basename(assignment))


def stable_basename(assignment: Assignment | dict) -> str:
    """Return ``<id>_<slug>`` (or just the slug for legacy dicts)."""
    if isinstance(assignment, Assignment):
        slug = assignment.safe_title()
        identifier = assignment.id
    else:
        from bookish_pkg.utils import sanitize_filename

        slug = sanitize_filename(_field(assignment, "title")) or "sin_titulo"
        identifier = _field(assignment, "id")

    return f"{identifier}_{slug}" if identifier else slug


def _legacy_or_stable(directory: str, assignment: Assignment | dict, extension: str) -> str:
    if isinstance(assignment, Assignment):
        slug = assignment.safe_title()
    else:
        from bookish_pkg.utils import sanitize_filename

        slug = sanitize_filename(_field(assignment, "title")) or "sin_titulo"

    legacy = os.path.join(directory, f"{slug}{extension}")
    if os.path.exists(legacy):
        return legacy
    return os.path.join(directory, f"{stable_basename(assignment)}{extension}")


def draft_path(assignment: Assignment | dict) -> str:
    return _legacy_or_stable(DRAFTS_DIR, assignment, ".md")


def pdf_path(assignment: Assignment | dict) -> str:
    return _legacy_or_stable(PDFS_DIR, assignment, ".pdf")


def presentation_path(assignment: Assignment | dict) -> str:
    return _legacy_or_stable(PRESENTATIONS_DIR, assignment, ".png")


def handoff_path(assignment: Assignment | dict) -> str:
    return _legacy_or_stable(HANDOFF_DIR, assignment, ".md")


def attachment_media_dir(assignment: Assignment | dict) -> str:
    """Directory where embedded images for an assignment are extracted."""
    from bookish_pkg.config import ATTACHMENTS_MEDIA_DIR

    if isinstance(assignment, Assignment):
        slug = assignment.safe_title()
    else:
        from bookish_pkg.utils import sanitize_filename

        slug = sanitize_filename(_field(assignment, "title")) or "sin_titulo"

    legacy = os.path.join(ATTACHMENTS_MEDIA_DIR, slug)
    if os.path.exists(legacy):
        return legacy
    return os.path.join(ATTACHMENTS_MEDIA_DIR, stable_basename(assignment))


def find_assignment_pdf(assignment: Assignment | dict) -> str | None:
    """Find a generated PDF for an assignment, case-insensitively."""
    explicit = _field(assignment, "pdf_path")
    if explicit and os.path.isfile(explicit) and os.path.getsize(explicit) > 0:
        return os.path.abspath(explicit)

    title = _field(assignment, "title")
    if not title:
        return None

    from bookish_pkg.utils import sanitize_filename

    safe_title = sanitize_filename(title).lower()
    candidates = [pdf_path(assignment)]

    for search_dir in dict.fromkeys((DEFAULT_OUTPUT_DIR, PDFS_DIR)):
        if not os.path.isdir(search_dir):
            continue
        direct = os.path.join(search_dir, f"{safe_title}.pdf")
        if os.path.isfile(direct) and os.path.getsize(direct) > 0:
            return direct
        for filename in os.listdir(search_dir):
            if not filename.lower().endswith(".pdf"):
                continue
            base = os.path.splitext(filename)[0].lower()
            if base == safe_title or base.endswith(f"_{safe_title}"):
                full_path = os.path.join(search_dir, filename)
                if os.path.getsize(full_path) > 0:
                    return full_path

    for candidate in candidates:
        if os.path.isfile(candidate) and os.path.getsize(candidate) > 0:
            return os.path.abspath(candidate)

    return None
