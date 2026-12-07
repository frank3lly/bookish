import json
import os
import tempfile
import unittest

from bookish_pkg.models import Assignment, CacheCorruptedError
from bookish_pkg.serializers import load_assignments, save_assignments


class TestSerializers(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.temp_dir.name, "assignments.json")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_corrupt_json_raises_actionable_error(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{not valid json")

        with self.assertRaises(CacheCorruptedError) as ctx:
            load_assignments(self.path)

        message = str(ctx.exception)
        self.assertIn("--refresh", message)
        self.assertIn(self.path, message)

    def test_empty_file_returns_empty_list(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("[]")

        self.assertEqual(load_assignments(self.path), [])

    def test_missing_file_returns_empty_list(self):
        self.assertEqual(load_assignments(self.path), [])

    def test_duplicate_urls_keep_newest_entry(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(
                [
                    {
                        "url": "https://moodle.example/1",
                        "title": "Vieja",
                        "scraped_at": 1,
                    },
                    {
                        "url": "https://moodle.example/1",
                        "title": "Nueva",
                        "scraped_at": 2,
                    },
                ],
                handle,
            )

        loaded = load_assignments(self.path)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].title, "Nueva")

    def test_save_and_reload_preserves_data(self):
        original = [
            Assignment(
                url="https://moodle.example/1",
                title="Tarea uno",
                course_code="ING-031",
            )
        ]

        save_assignments(self.path, original)
        loaded = load_assignments(self.path)

        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].title, "Tarea uno")
        self.assertEqual(loaded[0].course_code, "ING-031")

    def test_backup_is_used_when_primary_is_corrupt(self):
        save_assignments(
            self.path,
            [Assignment(url="https://moodle.example/1", title="Buena")],
        )
        # Second save creates a .bak copy of the previous good file.
        save_assignments(
            self.path,
            [Assignment(url="https://moodle.example/2", title="Nueva")],
        )
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{broken")

        loaded = load_assignments(self.path)
        self.assertEqual(loaded[0].title, "Buena")

    def test_saved_json_has_canonical_enrolment_field(self):
        save_assignments(
            self.path,
            [
                Assignment.from_dict(
                    {
                        "url": "https://moodle.example/1",
                        "title": "Tarea",
                        "student_enrrolment": "2024-9999",
                    }
                )
            ],
        )

        with open(self.path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)

        self.assertEqual(raw[0]["student_enrolment"], "2024-9999")
        self.assertNotIn("student_enrrolment", raw[0])


if __name__ == "__main__":
    unittest.main()
