import unittest
from datetime import datetime

from bookish_pkg.models import Assignment, stable_assignment_id


class TestAssignmentModel(unittest.TestCase):
    def test_legacy_enrolment_field_is_migrated(self):
        assignment = Assignment.from_dict(
            {
                "url": "https://moodle.example/mod/assign/view.php?id=1",
                "title": "Tarea legacy",
                "student_enrrolment": "2024-1234",
            }
        )

        self.assertEqual(assignment.student_enrolment, "2024-1234")
        self.assertEqual(assignment.student_enrrolment, "2024-1234")
        self.assertEqual(assignment["student_enrrolment"], "2024-1234")

    def test_id_is_stable_for_the_same_url(self):
        url = "https://moodle.example/mod/assign/view.php?id=99"
        first = Assignment.from_dict({"url": url, "title": "Primer título"})
        second = Assignment.from_dict({"url": url, "title": "Otro título"})

        self.assertEqual(first.id, second.id)
        self.assertEqual(first.id, stable_assignment_id(url))

    def test_is_overdue_with_known_dates(self):
        assignment = Assignment(
            url="https://moodle.example/1",
            title="Vencida",
            due_datetime=datetime(2020, 1, 1, 12, 0),
        )
        self.assertTrue(assignment.is_overdue(now=datetime(2026, 1, 1)))

        future = Assignment(
            url="https://moodle.example/2",
            title="Futura",
            due_datetime=datetime(2030, 1, 1, 12, 0),
        )
        self.assertFalse(future.is_overdue(now=datetime(2026, 1, 1)))

    def test_submission_metadata_roundtrip(self):
        assignment = Assignment.from_dict(
            {
                "url": "https://moodle.example/submitted",
                "title": "Entregada",
                "is_submitted": True,
                "last_checked": 123.5,
            }
        )

        self.assertTrue(assignment.is_submitted)
        self.assertEqual(assignment.last_checked, 123.5)
        raw = assignment.to_dict()
        self.assertTrue(raw["is_submitted"])
        self.assertEqual(raw["last_checked"], 123.5)

    def test_dict_compatibility_and_serialization(self):
        assignment = Assignment.from_dict(
            {
                "url": "https://moodle.example/3",
                "title": "Tarea",
                "description": "Instrucciones",
                "attached_images": ["a.png"],
            }
        )
        assignment["additional_info"] = "extra"

        self.assertEqual(assignment.get("title"), "Tarea")
        self.assertEqual(assignment.get("missing", "fallback"), "fallback")
        self.assertEqual(assignment.to_dict()["student_enrolment"], "")


if __name__ == "__main__":
    unittest.main()
