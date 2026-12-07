"""Interactive upload dashboard."""

from __future__ import annotations

import curses

from bookish_pkg.actions import has_pdf, upload
from bookish_pkg.tui.app import Screen
from bookish_pkg.tui.brand import draw_pixel_logo
from bookish_pkg.tui.calendar_logic import assignment_course, assignment_title
from bookish_pkg.tui.utils import (
    fill_rect,
    safe_addstr,
    terminal_too_small,
    truncate,
)
from bookish_pkg.tui.widgets import ListBox, Rect, StatusBar, StatusItem


class UploadScreen(Screen):
    name = "upload"

    def __init__(self, app, **kwargs) -> None:
        super().__init__(app, **kwargs)
        self.items = list(self.context.get("pending", []))
        self.selected = 0

    def _refresh_items(self) -> None:
        self.items = list(self.context.get("pending", []))
        if not self.items:
            self.selected = 0
        else:
            self.selected = max(0, min(self.selected, len(self.items) - 1))

    def _lines(self) -> tuple[list[str], list[str]]:
        lines = []
        styles = []
        for assignment in self.items:
            course = assignment_course(assignment)
            course_text = f"[{course}] " if course else ""
            title = assignment_title(assignment)
            pdf_ready = has_pdf(assignment)
            badge = "PDF listo" if pdf_ready else "Sin PDF"
            lines.append(f"{course_text}{title}   · {badge}")
            styles.append("success" if pdf_ready else "muted")
        return lines, styles

    def render(self, stdscr, theme) -> None:
        height, width = stdscr.getmaxyx()
        fill_rect(stdscr, 0, 0, height, width, theme.get("surface"))

        if terminal_too_small(height, width):
            safe_addstr(
                stdscr,
                0,
                0,
                "Expande la terminal para subir entregas (mínimo 60×18).",
                theme.get("danger"),
            )
            safe_addstr(stdscr, 1, 0, "Presiona C para volver.", theme.get("muted"))
            return

        logo_width = draw_pixel_logo(stdscr, 0, 2, theme)
        info_x = 2 + logo_width + 3
        safe_addstr(stdscr, 0, info_x, "Subir entregas a Moodle", theme.get("muted"))
        safe_addstr(
            stdscr,
            1,
            info_x,
            "Selecciona una tarea y su PDF",
            theme.get("muted"),
        )
        safe_addstr(
            stdscr,
            3,
            2,
            "Selecciona una tarea para subir su PDF:",
            theme.get("text"),
        )

        list_y = 5
        list_h = max(1, height - list_y - 4)
        lines, styles = self._lines()
        if not lines:
            safe_addstr(stdscr, list_y, 2, "No hay tareas pendientes.", theme.get("warning"))
        else:
            listbox = ListBox(
                Rect(2, list_y, width - 4, list_h),
                lines,
                selected=self.selected,
                style_for=lambda index, _text: styles[index] if index < len(styles) else "text",
            )
            listbox.draw(stdscr, theme)

        status_message, status_category = self.context.get("status", ("", "info"))
        if status_message:
            style = {
                "success": "success",
                "warning": "warning",
                "error": "danger",
                "danger": "danger",
            }.get(status_category, "muted")
            safe_addstr(
                stdscr,
                height - 3,
                2,
                truncate(status_message, width - 4),
                theme.get(style),
            )

        if width < 80:
            footer_items = [
                StatusItem("↑↓", "Navegar"),
                StatusItem("⏎", "Subir"),
                StatusItem("T", "Todas"),
                StatusItem("C", "Volver"),
            ]
        else:
            footer_items = [
                StatusItem("↑/↓", "Navegar"),
                StatusItem("Enter", "Subir"),
                StatusItem("1-9", "Rápido"),
                StatusItem("T", "Subir todas"),
                StatusItem("C", "Volver"),
            ]
        footer = StatusBar(Rect(0, height - 1, width, 1), footer_items)
        footer.draw(stdscr, theme)

    def handle_input(self, ch: int) -> None:
        self._refresh_items()

        if ch in (ord("c"), ord("C"), ord("q"), ord("Q"), 27):
            self.app.pop()
        elif ch in (curses.KEY_UP, ord("k")):
            if self.items:
                self.selected = max(0, self.selected - 1)
        elif ch in (curses.KEY_DOWN, ord("j")):
            if self.items:
                self.selected = min(len(self.items) - 1, self.selected + 1)
        elif ord("1") <= ch <= ord("9"):
            target = ch - ord("1")
            if target < len(self.items):
                self.selected = target
                self._upload_selected()
        elif ch in (10, 13, curses.KEY_ENTER, ord(" ")):
            self._upload_selected()
        elif ch in (ord("t"), ord("T")):
            self._upload_all()

    def _upload_selected(self) -> None:
        if not self.items:
            return
        assignment = self.items[self.selected]
        if not has_pdf(assignment):
            self.app.set_status(
                f"'{assignment_title(assignment)}' no tiene PDF generado.",
                "warning",
            )
            return
        self.app.push(
            "loading",
            title="Subiendo entrega",
            message=f"Subiendo '{assignment_title(assignment)}' a Moodle...",
            task=lambda: upload(self.context, assignment),
            on_finished=self._finish_upload_selected,
        )

    def _finish_upload_selected(self, result, error) -> None:
        if error is not None:
            self.app.set_status(f"Error subiendo entrega: {error}", "error")
            return
        self._refresh_items()
        if result and not self.items:
            self.app.pop()

    def _upload_all(self) -> None:
        ready = [item for item in self.items if has_pdf(item)]
        if not ready:
            self.app.set_status("No hay tareas con PDF generado.", "warning")
            return
        total = len(ready)
        self.app.push(
            "loading",
            title="Subiendo entregas",
            message=f"Subiendo {total} entrega(s) a Moodle...",
            task=lambda: [upload(self.context, item) for item in ready],
            on_finished=self._finish_upload_all,
        )

    def _finish_upload_all(self, result, error) -> None:
        if error is not None:
            self.app.set_status(f"Error en subida por lote: {error}", "error")
            self._refresh_items()
            return
        results = list(result or [])
        successes = sum(1 for uploaded in results if uploaded)
        category = "success" if successes == len(results) else "warning"
        self.app.set_status(
            f"Subida por lote: {successes}/{len(results)} completadas.",
            category,
        )
        self._refresh_items()
        if not self.items:
            self.app.pop()
