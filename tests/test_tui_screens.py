import time
import unittest
from datetime import date, datetime, time as daytime
from unittest import mock

from bookish_pkg.models import Assignment
from bookish_pkg.tui.app import App, Screen
from bookish_pkg.tui.calendar_logic import next_month
from bookish_pkg.tui.screens import (
    AssignmentDetailScreen,
    CalendarScreen,
    CompletionScreen,
    LoadingScreen,
    UploadScreen,
)
from bookish_pkg.tui.suspend import suspend_curses


def _today_assignment(title="Tarea de hoy"):
    today = datetime.now().date()
    due = datetime.combine(today, daytime(23, 59))
    return Assignment(
        url=f"https://moodle.example/{title}",
        title=title,
        due_datetime=due,
        due_date_raw=due.strftime("%d/%m/%Y %H:%M"),
    )


class TestSuspendCurses(unittest.TestCase):
    def test_terminal_is_restored_when_body_raises(self):
        stdscr = mock.MagicMock()
        with mock.patch("curses.endwin") as endwin:
            with self.assertRaises(RuntimeError):
                with suspend_curses(stdscr):
                    raise RuntimeError("fallo")

        endwin.assert_called_once()
        stdscr.refresh.assert_called_once()


class TestCalendarScreen(unittest.TestCase):
    def _app(self, pending=None):
        stdscr = mock.MagicMock()
        stdscr.getmaxyx.return_value = (24, 80)
        app = App(stdscr, {"pending": list(pending or [])})
        app.register("calendar", CalendarScreen)
        app.register("detail", AssignmentDetailScreen)
        app.register("upload", UploadScreen)
        app.register("completion", CompletionScreen)
        app.register("loading", LoadingScreen)
        return app

    def test_navigates_between_months(self):
        app = self._app()
        screen = app.push("calendar")
        screen.year, screen.month = 2026, 1

        screen.handle_input(ord("h"))
        self.assertEqual((screen.year, screen.month), (2025, 12))

        screen.handle_input(ord("l"))
        self.assertEqual((screen.year, screen.month), (2026, 1))

    def test_enter_opens_detail_for_selected_day(self):
        assignment = _today_assignment()
        app = self._app([assignment])
        screen = app.push("calendar")

        screen.year = assignment.due_datetime.year
        screen.month = assignment.due_datetime.month
        screen.selected_day = assignment.due_datetime.day
        screen._reload()

        screen.handle_input(10)

        self.assertEqual(app.stack[-1].name, "detail")
        self.assertIs(app.stack[-1].assignment, assignment)

    def test_empty_day_does_not_open_detail(self):
        app = self._app()
        screen = app.push("calendar")
        screen.selected_day = 1
        screen.by_day = {}

        screen.handle_input(10)

        self.assertEqual(app.stack[-1].name, "calendar")

    def test_detail_list_contains_all_tasks_of_visible_month(self):
        today = date.today()
        year, month = next_month(today.year, today.month)
        first = Assignment(
            url="u1",
            title="Primera",
            due_datetime=datetime(year, month, 10, 12, 0),
        )
        second = Assignment(
            url="u2",
            title="Segunda",
            due_datetime=datetime(year, month, 20, 12, 0),
        )
        app = self._app([first, second])
        screen = app.push("calendar")
        screen.year, screen.month, screen.selected_day = year, month, 10
        screen._reload()

        screen.handle_input(10)

        detail = app.stack[-1]
        self.assertEqual(detail.name, "detail")
        self.assertEqual(len(detail.assignments), 2)
        self.assertIs(detail.assignment, first)

        detail.handle_input(ord("l"))
        self.assertIs(detail.assignment, second)

    def test_empty_current_month_jumps_to_nearest_deadline(self):
        today = date.today()
        year, month = next_month(today.year, today.month)
        assignment = Assignment(
            url="https://moodle.example/future",
            title="Future deadline",
            due_datetime=datetime(year, month, 15, 18, 0),
        )

        app = self._app([assignment])
        screen = app.push("calendar")

        self.assertEqual((screen.year, screen.month), (year, month))
        self.assertEqual(screen.selected_day, 15)


class TestAssignmentDetailScreen(unittest.TestCase):
    def _app_with_calendar(self, assignments):
        stdscr = mock.MagicMock()
        stdscr.getmaxyx.return_value = (24, 80)
        app = App(stdscr, {"pending": list(assignments)})
        app.register("calendar", CalendarScreen)
        app.register("detail", AssignmentDetailScreen)
        app.register("upload", UploadScreen)
        app.register("completion", CompletionScreen)
        app.register("loading", LoadingScreen)
        app.push("calendar")
        return app

    def test_h_l_change_assignment_and_v_returns_to_calendar(self):
        first = Assignment(url="u1", title="Primera")
        second = Assignment(url="u2", title="Segunda")
        app = self._app_with_calendar([first, second])
        detail = app.push("detail", assignments=[first, second], index=0)

        detail.handle_input(ord("l"))
        self.assertEqual(detail.index, 1)
        self.assertIs(detail.assignment, second)

        detail.handle_input(ord("h"))
        self.assertEqual(detail.index, 0)

        detail.handle_input(ord("v"))
        self.assertEqual(app.stack[-1].name, "calendar")

    def test_j_k_scroll_instructions_without_changing_assignment(self):
        first = Assignment(url="u1", title="Primera")
        second = Assignment(url="u2", title="Segunda")
        app = self._app_with_calendar([first, second])
        detail = app.push("detail", assignments=[first, second], index=0)
        detail.max_scroll = 5

        detail.handle_input(ord("j"))
        self.assertEqual(detail.scroll_pos, 1)
        self.assertEqual(detail.index, 0)

        detail.handle_input(ord("k"))
        self.assertEqual(detail.scroll_pos, 0)
        self.assertEqual(detail.index, 0)

    def test_assignment_navigation_wraps_around(self):
        first = Assignment(url="u1", title="Primera")
        second = Assignment(url="u2", title="Segunda")
        app = self._app_with_calendar([first, second])
        detail = app.push("detail", assignments=[first, second], index=1)

        detail.handle_input(ord("l"))
        self.assertEqual(detail.index, 0)
        self.assertEqual(app.stack[-1].name, "detail")

        detail.handle_input(ord("h"))
        self.assertEqual(detail.index, 1)
        self.assertEqual(app.stack[-1].name, "detail")

    def test_upload_refreshes_remaining_assignments(self):
        first = Assignment(url="u1", title="Primera")
        second = Assignment(url="u2", title="Segunda")
        app = self._app_with_calendar([first, second])
        detail = app.push("detail", assignments=[first, second], index=0)

        app.context["pending"] = [second]
        detail._refresh_after_upload()

        self.assertEqual(detail.assignments, [second])
        self.assertEqual(detail.index, 0)

    def test_y_opens_loading_screen_for_ai_generation(self):
        assignment = Assignment(url="u1", title="Primera")
        app = self._app_with_calendar([assignment])
        detail = app.push("detail", assignments=[assignment], index=0)

        with mock.patch(
            "bookish_pkg.tui.screens.assignment_detail_screen."
            "prepare_draft_prompt",
            return_value=(True, "prompt"),
        ), mock.patch(
            "bookish_pkg.tui.screens.assignment_detail_screen."
            "generate_draft_markdown",
            return_value="/tmp/draft.md",
        ):
            detail.handle_input(ord("y"))

        self.assertEqual(app.stack[-1].name, "loading")

    def test_m_reopens_existing_markdown(self):
        assignment = Assignment(url="u1", title="Primera")
        app = self._app_with_calendar([assignment])
        detail = app.push("detail", assignments=[assignment], index=0)

        with mock.patch(
            "bookish_pkg.tui.screens.assignment_detail_screen."
            "reopen_existing_draft"
        ) as reopen:
            detail.handle_input(ord("m"))

        reopen.assert_called_once_with(detail.context, assignment)


class TestLoadingScreen(unittest.TestCase):
    def _app(self):
        stdscr = mock.MagicMock()
        stdscr.getmaxyx.return_value = (24, 80)
        app = App(stdscr)
        app.register("calendar", CalendarScreen)
        app.register("loading", LoadingScreen)
        app.push("calendar")
        return app

    def test_runs_task_and_delivers_result(self):
        app = self._app()
        received = {}
        screen = app.push(
            "loading",
            task=lambda: "draft.md",
            on_finished=lambda result, error: received.update(
                result=result,
                error=error,
            ),
        )

        for _ in range(100):
            if screen.done:
                break
            time.sleep(0.01)

        self.assertTrue(screen.done)
        screen.finished_at = time.monotonic() - 1
        screen.on_tick()

        self.assertEqual(received["result"], "draft.md")
        self.assertIsNone(received["error"])
        self.assertEqual(app.stack[-1].name, "calendar")

    def test_renders_logo_message_and_progress_bar(self):
        app = self._app()
        screen = app.push(
            "loading",
            title="Generando borrador",
            message="Generando borrador para Prueba...",
            task=lambda: time.sleep(0.05),
        )
        theme = mock.MagicMock()
        theme.get.return_value = 0
        stdscr = mock.MagicMock()
        stdscr.getmaxyx.return_value = (24, 80)

        screen.render(stdscr, theme)

        text = "".join(
            str(call.args[2])
            for call in stdscr.addstr.call_args_list
            if len(call.args) >= 3
        )
        self.assertIn("Generando borrador", text)
        self.assertIn("0%", text)


class TestUploadScreen(unittest.TestCase):
    def test_upload_shows_loading_modal(self):
        assignment = Assignment(url="u1", title="Primera")
        stdscr = mock.MagicMock()
        stdscr.getmaxyx.return_value = (24, 80)
        app = App(stdscr, {"pending": [assignment]})
        app.register("calendar", CalendarScreen)
        app.register("upload", UploadScreen)
        app.register("loading", LoadingScreen)
        app.push("calendar")
        screen = app.push("upload")

        with mock.patch(
            "bookish_pkg.tui.screens.upload_screen.has_pdf",
            return_value=True,
        ), mock.patch(
            "bookish_pkg.tui.screens.upload_screen.upload",
            return_value=True,
        ):
            screen.handle_input(10)

        self.assertEqual(app.stack[-1].name, "loading")


class TestCompletionScreen(unittest.TestCase):
    def test_lists_available_pdfs_and_count(self):
        assignment = Assignment(
            url="u1",
            title="Práctica 12",
            course_code="INF-012-1",
        )
        stdscr = mock.MagicMock()
        stdscr.getmaxyx.return_value = (24, 80)
        app = App(stdscr, {"pending": [assignment]})
        app.register("completion", CompletionScreen)
        screen = app.push("completion")
        theme = mock.MagicMock()
        theme.get.return_value = 0

        with mock.patch(
            "bookish_pkg.tui.screens.completion_screen.find_assignment_pdf",
            return_value="/tmp/practica_12.pdf",
        ):
            screen.render(stdscr, theme)

        text = "".join(
            str(call.args[2])
            for call in stdscr.addstr.call_args_list
            if len(call.args) >= 3
        )
        self.assertIn("PDFs listos para subir: 1", text)
        self.assertIn("practica_12.pdf", text)


class TestPipelineBootstrap(unittest.TestCase):
    def test_calendar_is_the_first_registered_screen(self):
        from bookish_pkg import pipeline

        fake_logger = mock.MagicMock()
        fake_app = mock.MagicMock()

        with mock.patch.object(pipeline, "setup_logging"), \
             mock.patch.object(pipeline, "BookishLogger", return_value=fake_logger), \
             mock.patch.object(pipeline, "_log_capabilities"), \
             mock.patch.object(pipeline, "_sync_from_moodle"), \
             mock.patch.object(
                 pipeline,
                 "_load_cache_with_recovery",
                 return_value=([], None),
             ), \
             mock.patch.object(pipeline, "App", return_value=fake_app):
            pipeline.run_bookish_pipeline(mock.MagicMock())

        fake_app.register.assert_any_call("calendar", CalendarScreen)
        fake_app.register.assert_any_call("detail", AssignmentDetailScreen)
        fake_app.push.assert_called_once_with("calendar")
        fake_app.run.assert_called_once()


class TestAppErrorHandling(unittest.TestCase):
    def test_exception_shows_modal_and_stops_loop(self):
        class BrokenScreen(Screen):
            name = "broken"

            def render(self, stdscr, theme):
                raise RuntimeError("boom")

            def handle_input(self, ch):
                pass

        stdscr = mock.MagicMock()
        stdscr.getmaxyx.return_value = (24, 80)
        stdscr.getch.return_value = 0

        app = App(stdscr)
        app.register("broken", BrokenScreen)
        app.push("broken")

        with mock.patch("curses.curs_set"), mock.patch.object(app.theme, "init"):
            app.run()

        self.assertFalse(app.running)
        texts = [str(call.args[2]) for call in stdscr.addstr.call_args_list if len(call.args) >= 3]
        joined = "".join(texts)
        self.assertIn("Error inesperado", joined)


if __name__ == "__main__":
    unittest.main()
