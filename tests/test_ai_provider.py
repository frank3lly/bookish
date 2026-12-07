import os
import tempfile
import unittest
from unittest import mock

from bookish_pkg import config, generator


class TestOpenCodeProvider(unittest.TestCase):
    def test_opencode_messages_include_text_and_images(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
            handle.write(b"\x89PNG\r\n\x1a\nfake")
            image_path = handle.name

        try:
            messages = generator.build_opencode_messages(
                title="Circuito",
                description="Analiza el esquema",
                course_code="ING-031",
                course_name="Electrónica",
                due_date="2026-12-31",
                image_paths=[image_path],
            )
        finally:
            os.remove(image_path)

        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("ANÁLISIS MULTIMODAL", messages[0]["content"])
        self.assertEqual(messages[1]["role"], "user")
        parts = messages[1]["content"]
        self.assertEqual(parts[0]["type"], "text")
        self.assertEqual(parts[1]["type"], "image_url")
        self.assertTrue(parts[1]["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_unsupported_vector_images_are_skipped(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
            handle.write(b"\x89PNG\r\n\x1a\nfake")
            image_path = handle.name
        with tempfile.NamedTemporaryFile(suffix=".emf", delete=False) as handle:
            handle.write(b"fake emf")
            emf_path = handle.name

        try:
            messages = generator.build_opencode_messages(
                title="Circuito",
                description="Analiza el esquema",
                course_code="ING-031",
                course_name="Electrónica",
                due_date="2026-12-31",
                image_paths=[emf_path, image_path],
            )
        finally:
            os.remove(image_path)
            os.remove(emf_path)

        parts = messages[1]["content"]
        self.assertEqual(len(parts), 2)
        self.assertEqual(parts[1]["type"], "image_url")

    def test_opencode_request_uses_go_endpoint_and_session_header(self):
        fake_response = mock.MagicMock()
        fake_response.status_code = 200
        fake_response.json.return_value = {
            "choices": [{"message": {"content": "Borrador generado"}}]
        }

        with mock.patch.object(config, "OPENCODE_API_KEY", "test-key"), \
             mock.patch.object(
                 config,
                 "OPENCODE_API_BASE",
                 "https://opencode.ai/zen/go/v1",
             ), \
             mock.patch.object(config, "OPENCODE_MODEL", "deepseek-v4.1-flash"), \
             mock.patch.object(config, "AI_TIMEOUT", 30), \
             mock.patch("httpx.post", return_value=fake_response) as post:
            result = generator.generate_assignment_draft_opencode(
                title="Tarea",
                description="Instrucciones",
                course_code="ING-031",
                course_name="Electrónica",
                due_date="2026-12-31",
                custom_prompt="Responde OK",
            )

        self.assertEqual(result, "Borrador generado")
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://opencode.ai/zen/go/v1/chat/completions")
        self.assertEqual(
            kwargs["headers"]["Authorization"],
            "Bearer test-key",
        )
        self.assertIn("x-opencode-session", kwargs["headers"])
        self.assertEqual(kwargs["json"]["model"], "deepseek-v4.1-flash")

    def test_auto_routes_text_to_opencode(self):
        with mock.patch.object(config, "AI_PROVIDER", "opencode"), \
             mock.patch.object(config, "OPENCODE_API_KEY", "test-key"), \
             mock.patch.object(
                 generator,
                 "generate_assignment_draft_opencode",
                 return_value="opencode-draft",
             ) as opencode, \
             mock.patch.object(
                 generator,
                 "generate_assignment_draft",
                 return_value="gemini-draft",
             ) as gemini:
            result = generator.generate_assignment_draft_auto(
                title="Tarea",
                description="Texto",
                course_code="ING-031",
                course_name="Electrónica",
                due_date="2026-12-31",
            )

        self.assertEqual(result, "opencode-draft")
        opencode.assert_called_once()
        gemini.assert_not_called()

    def test_auto_routes_images_to_opencode_multimodal_model(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
            handle.write(b"\x89PNG\r\n\x1a\nfake")
            image_path = handle.name

        try:
            with mock.patch.object(config, "AI_PROVIDER", "opencode"), \
                 mock.patch.object(config, "MULTIMODAL_PROVIDER", "opencode"), \
                 mock.patch.object(
                     config,
                     "OPENCODE_MULTIMODAL_MODEL",
                     "mimo-v2.6-flash",
                 ), \
                 mock.patch.object(
                     generator,
                     "generate_assignment_draft_opencode",
                     return_value="opencode-vision",
                 ) as opencode:
                result = generator.generate_assignment_draft_auto(
                    title="Circuito",
                    description="Analiza la imagen",
                    course_code="ING-031",
                    course_name="Electrónica",
                    due_date="2026-12-31",
                    image_paths=[image_path],
                )
        finally:
            os.remove(image_path)

        self.assertEqual(result, "opencode-vision")
        self.assertEqual(
            opencode.call_args.kwargs["model"],
            "mimo-v2.6-flash",
        )

    def test_auto_routes_images_to_gemini_when_available(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
            handle.write(b"\x89PNG\r\n\x1a\nfake")
            image_path = handle.name

        try:
            with mock.patch.object(config, "AI_PROVIDER", "opencode"), \
                 mock.patch.object(config, "MULTIMODAL_PROVIDER", "gemini"), \
                 mock.patch.dict(os.environ, {"GEMINI_API_KEY": "gemini-key"}), \
                 mock.patch(
                     "google.genai.Client",
                     return_value=mock.MagicMock(),
                 ), \
                 mock.patch.object(
                     generator,
                     "generate_assignment_draft",
                     return_value="gemini-draft",
                 ) as gemini, \
                 mock.patch.object(
                     generator,
                     "generate_assignment_draft_opencode",
                 ) as opencode:
                result = generator.generate_assignment_draft_auto(
                    title="Circuito",
                    description="Analiza la imagen",
                    course_code="ING-031",
                    course_name="Electrónica",
                    due_date="2026-12-31",
                    image_paths=[image_path],
                )
        finally:
            os.remove(image_path)

        self.assertEqual(result, "gemini-draft")
        gemini.assert_called_once()
        opencode.assert_not_called()


if __name__ == "__main__":
    unittest.main()
