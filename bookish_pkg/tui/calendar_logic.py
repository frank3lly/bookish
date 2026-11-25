"""Pure calendar calculations used by the calendar screen.

Keeping this logic free of curses makes it straightforward to unit test.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime
from typing import Iterable

from bookish_pkg.models import Assignment
from bookish_pkg.utils import parse_moodle_due_date

MONTH_NAMES_ES = [
    "",
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
]

WEEKDAY_NAMES_ES = ["Lu", "Ma", "Mi", "Ju", "Vi", "Sá", "Do"]


def month_matrix(year: int, month: int, firstweekday: int = 0) -> list[list[int]]:
    """Return the month grid as weeks of day numbers (0 for padding)."""
    return calendar.Calendar(firstweekday=firstweekday).monthdayscalendar(year, month)


def month_label(year: int, month: int) -> str:
    return f"{MONTH_NAMES_ES[month]} {year}"


def prev_month(year: int, month: int) -> tuple[int, int]:
    if month == 1:
        return year - 1, 12
    return year, month - 1


def next_month(year: int, month: int) -> tuple[int, int]:
    if month == 12:
        return year + 1, 1
    return year, month + 1


def days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def clamp_day(year: int, month: int, day: int) -> int:
    return max(1, min(days_in_month(year, month), day))


def due_datetime_of(assignment: Assignment | dict) -> datetime | None:
    if isinstance(assignment, Assignment):
        if assignment.due_datetime:
            return assignment.due_datetime
        return parse_moodle_due_date(assignment.due_date_raw)
    raw = assignment.get("due_datetime")
    if isinstance(raw, datetime):
        return raw
    return parse_moodle_due_date(assignment.get("due_date", "") or "")


def assignment_title(assignment: Assignment | dict) -> str:
    if isinstance(assignment, Assignment):
        return assignment.title
    return str(assignment.get("title", "") or "")


def assignment_course(assignment: Assignment | dict) -> str:
    if isinstance(assignment, Assignment):
        return assignment.course_code
    return str(assignment.get("course_code", "") or "")


def group_assignments_by_day(
    assignments: Iterable[Assignment | dict],
    year: int,
    month: int,
) -> tuple[dict[int, list[Assignment | dict]], list[Assignment | dict]]:
    """Group assignments by due day for the visible month.

    Returns ``(by_day, undated)``. Assignments due outside the month are
    ignored; assignments without a parseable date go to ``undated``.
    """
    by_day: dict[int, list[Assignment | dict]] = {}
    undated: list[Assignment | dict] = []

    for assignment in assignments:
        due = due_datetime_of(assignment)
        if due is None:
            undated.append(assignment)
            continue
        if due.year == year and due.month == month:
            by_day.setdefault(due.day, []).append(assignment)

    for day in by_day:
        by_day[day].sort(key=lambda item: due_datetime_of(item) or datetime.max)

    undated.sort(key=assignment_title)
    return by_day, undated


def assignments_for_day(
    by_day: dict[int, list[Assignment | dict]],
    day: int,
) -> list[Assignment | dict]:
    return list(by_day.get(day, []))


def urgency(assignment: Assignment | dict, now: datetime | None = None) -> str:
    """Return a semantic style name based on how close the deadline is."""
    due = due_datetime_of(assignment)
    if due is None:
        return "muted"
    now = now or datetime.now()
    remaining = (due - now).total_seconds()
    if remaining < 0:
        return "danger"
    if remaining <= 48 * 3600:
        return "danger"
    if remaining <= 7 * 24 * 3600:
        return "warning"
    return "success"


def today_parts() -> tuple[int, int, int]:
    current = date.today()
    return current.year, current.month, current.day
