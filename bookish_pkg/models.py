"""
Typed domain models for Bookish.

The scraper historically produced plain dictionaries. These models give the
rest of the application a stable, validated shape while remaining
dictionary-compatible so legacy code keeps working during the migration.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from bookish_pkg.utils import parse_moodle_due_date, sanitize_filename


def stable_assignment_id(url: str) -> str:
    """Return a short, stable identifier derived from the assignment URL."""
    return hashlib.sha1((url or "").encode("utf-8")).hexdigest()[:12]


@dataclass
class Assignment:
    """A single Moodle assignment with normalized metadata."""

    id: str = ""
    url: str = ""
    title: str = ""
    course_code: str = ""
    course_name: str = ""
    due_date_raw: str = ""
    due_datetime: datetime | None = None
    open_date_raw: str = ""
    description: str = ""
    student_name: str = ""
    student_enrolment: str = ""
    scraped_at: float = 0.0
    attached_images: list[str] = field(default_factory=list)
    is_submitted: bool = False
    last_checked: float = 0.0

    # Runtime-only fields used by the TUI. They are not persisted.
    md_file: str = ""
    png_file: str = ""
    additional_info: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = stable_assignment_id(self.url)
        if not self.due_datetime and self.due_date_raw:
            self.due_datetime = parse_moodle_due_date(self.due_date_raw)
        if not self.due_date_raw and self.due_datetime:
            self.due_date_raw = self.due_datetime.strftime("%Y-%m-%d %H:%M")

    # ------------------------------------------------------------------
    # Legacy dictionary compatibility
    # ------------------------------------------------------------------
    @property
    def due_date(self) -> str:
        return self.due_date_raw

    @due_date.setter
    def due_date(self, value: str) -> None:
        self.due_date_raw = value or ""
        self.due_datetime = parse_moodle_due_date(self.due_date_raw) if self.due_date_raw else None

    @property
    def open_date(self) -> str:
        return self.open_date_raw

    @open_date.setter
    def open_date(self, value: str) -> None:
        self.open_date_raw = value or ""

    @property
    def student_enrrolment(self) -> str:
        """Legacy typo kept for backwards compatibility."""
        return self.student_enrolment

    @student_enrrolment.setter
    def student_enrrolment(self, value: str) -> None:
        self.student_enrolment = value or ""

    def __getitem__(self, key: str) -> Any:
        if key == "student_enrrolment":
            key = "student_enrolment"
        if not hasattr(self, key):
            raise KeyError(key)
        return getattr(self, key)

    def __setitem__(self, key: str, value: Any) -> None:
        if key == "student_enrrolment":
            key = "student_enrolment"
        if key == "due_date":
            self.due_date = value
            return
        if key == "open_date":
            self.open_date = value
            return
        setattr(self, key, value)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    # ------------------------------------------------------------------
    # Behaviour
    # ------------------------------------------------------------------
    def is_overdue(self, now: datetime | None = None) -> bool:
        if not self.due_datetime:
            return False
        return self.due_datetime < (now or datetime.now())

    def safe_title(self) -> str:
        return sanitize_filename(self.title) or self.id or "sin_titulo"

    def pdf_path_candidates(self, output_dir: str) -> list[str]:
        """Return likely PDF paths for this assignment, most specific first."""
        import os

        slug = self.safe_title()
        names = [f"{self.id}_{slug}.pdf"] if self.id else []
        names.append(f"{slug}.pdf")
        return [os.path.join(output_dir, name) for name in names]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "url": self.url,
            "course_code": self.course_code,
            "course_name": self.course_name,
            "open_date": self.open_date_raw,
            "due_date": self.due_date_raw,
            "description": self.description,
            "student_name": self.student_name,
            "student_enrolment": self.student_enrolment,
            "scraped_at": self.scraped_at,
            "attached_images": list(self.attached_images),
            "is_submitted": self.is_submitted,
            "last_checked": self.last_checked,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Assignment":
        if not isinstance(data, dict):
            raise TypeError("Assignment data must be a dictionary")

        url = str(data.get("url") or "")
        title = str(data.get("title") or "")
        due_raw = str(data.get("due_date") or data.get("due_date_raw") or "")
        open_raw = str(data.get("open_date") or data.get("open_date_raw") or "")
        enrolment = str(
            data.get("student_enrolment")
            or data.get("student_enrrolment")
            or ""
        )

        due_dt = data.get("due_datetime")
        if isinstance(due_dt, str):
            due_dt = parse_moodle_due_date(due_dt)
        elif not isinstance(due_dt, datetime):
            due_dt = None

        images = data.get("attached_images") or []
        if isinstance(images, str):
            images = [images]
        elif not isinstance(images, (list, tuple)):
            images = []

        try:
            scraped_at = float(data.get("scraped_at") or 0.0)
        except (TypeError, ValueError):
            scraped_at = 0.0

        try:
            last_checked = float(data.get("last_checked") or 0.0)
        except (TypeError, ValueError):
            last_checked = 0.0

        return cls(
            id=str(data.get("id") or stable_assignment_id(url)),
            url=url,
            title=title,
            course_code=str(data.get("course_code") or ""),
            course_name=str(data.get("course_name") or ""),
            due_date_raw=due_raw,
            due_datetime=due_dt,
            open_date_raw=open_raw,
            description=str(data.get("description") or ""),
            student_name=str(data.get("student_name") or ""),
            student_enrolment=enrolment,
            scraped_at=scraped_at,
            attached_images=list(images),
            is_submitted=bool(data.get("is_submitted")),
            last_checked=last_checked,
        )


class CacheCorruptedError(RuntimeError):
    """Raised when the assignments cache cannot be read or validated."""


@dataclass
class SessionState:
    """Minimal metadata about the saved Playwright session.

    The actual cookies remain in ``state.json`` in Playwright's own format.
    This model is only used to read lightweight metadata when available.
    """

    created_at: float = 0.0
    last_login: float | None = None
    moodle_user: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SessionState":
        try:
            created_at = float(data.get("created_at") or 0.0)
        except (TypeError, ValueError):
            created_at = 0.0
        return cls(
            created_at=created_at,
            last_login=data.get("last_login"),
            moodle_user=data.get("moodle_user"),
        )

    @classmethod
    def load(cls, path: str) -> "SessionState":
        """Read session metadata, returning defaults when unavailable."""
        import json
        import os

        if not os.path.exists(path):
            return cls()
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict):
                return cls.from_dict(data)
        except (OSError, ValueError, TypeError):
            pass
        return cls()

    def save(self, path: str) -> None:
        from bookish_pkg.atomic_io import atomic_write_json

        atomic_write_json(path, self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "created_at": self.created_at,
            "last_login": self.last_login,
            "moodle_user": self.moodle_user,
        }
