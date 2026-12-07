import calendar
import unittest
from datetime import datetime

from bookish_pkg.models import Assignment
from bookish_pkg.scraper import (
    calendar_month_timestamp,
    clean_calendar_event_name,
)
from bookish_pkg.tui.calendar_logic import (
    clamp_day,
    group_assignments_by_day,
    month_matrix,
    next_month,
    prev_month,
)


def _assignment(title, due, url):
    return Assignment(
        url=url,
        title=title,
        due_datetime=due,
    )


class TestCalendarLogic(unittest.TestCase):
    def test_november_2026_matches_stdlib_calendar(self):
        self.assertEqual(
            month_matrix(2026, 11, firstweekday=0),
            calendar.monthcalendar(2026, 11),
        )

    def test_grouping_by_day_and_undated_bucket(self):
        assignments = [
            _assignment("Uno", datetime(2026, 11, 5, 10, 0), "u1"),
            _assignment("Dos", datetime(2026, 11, 5, 18, 0), "u2"),
            _assignment("Otro mes", datetime(2026, 12, 1, 10, 0), "u3"),
            Assignment(url="u4", title="Sin fecha"),
        ]

        by_day, undated = group_assignments_by_day(assignments, 2026, 11)

        self.assertEqual([item.title for item in by_day[5]], ["Uno", "Dos"])
        self.assertNotIn(1, by_day)
        self.assertEqual([item.title for item in undated], ["Sin fecha"])

    def test_month_transitions_cross_year_boundaries(self):
        self.assertEqual(prev_month(2026, 1), (2025, 12))
        self.assertEqual(next_month(2026, 12), (2027, 1))
        self.assertEqual(prev_month(2026, 6), (2026, 5))
        self.assertEqual(next_month(2026, 6), (2026, 7))

    def test_clamp_day_respects_month_length(self):
        self.assertEqual(clamp_day(2026, 2, 31), 28)
        self.assertEqual(clamp_day(2024, 2, 31), 29)
        self.assertEqual(clamp_day(2026, 11, 0), 1)

    def test_calendar_event_names_are_normalized(self):
        self.assertEqual(
            clean_calendar_event_name("Vencimiento de Practica #13"),
            "Practica #13",
        )
        self.assertEqual(
            clean_calendar_event_name("Determinar compuerta is due"),
            "Determinar compuerta",
        )
        self.assertEqual(
            clean_calendar_event_name("Comparador vence"),
            "Comparador",
        )

    def test_calendar_month_timestamp_handles_year_rollover(self):
        now = datetime(2026, 11, 15)

        self.assertEqual(
            calendar_month_timestamp(0, now),
            int(datetime(2026, 11, 1, 12, 0).timestamp()),
        )
        self.assertEqual(
            calendar_month_timestamp(2, now),
            int(datetime(2027, 1, 1, 12, 0).timestamp()),
        )
        self.assertEqual(
            calendar_month_timestamp(-1, now),
            int(datetime(2026, 10, 1, 12, 0).timestamp()),
        )


if __name__ == "__main__":
    unittest.main()
