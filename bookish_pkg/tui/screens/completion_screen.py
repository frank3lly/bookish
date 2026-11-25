"""Completion / session summary screen."""

from __future__ import annotations

import curses
import os

from bookish_pkg.paths import find_assignment_pdf
from bookish_pkg.tui.app import Screen
from bookish_pkg.tui.brand import (
    BANNER_HEIGHT,
    BANNER_WIDTH,
    PIXEL_LOGO_HEIGHT,
    PIXEL_LOGO_WIDTH,
    draw_large_logo,
    draw_pixel_logo,
)
from bookish_pkg.tui.calendar_logic import assignment_course, assignment_title
from bookish_pkg.tui.utils import (
    fill_rect,
    safe_addstr,
    terminal_too_small,
    truncate,
)
from bookish_pkg.tui.widgets import Rect, StatusBar, StatusItem


class CompletionScreen(Screen):
    name = "completion"

    def _pdf_entries(self):
        source = self.context.get("pending", [])
        entries = []
        for assignment in source:
            path = find_assignment_pdf(assignment)
            if not path:
                continue
            entries.append(
                (
                    assignment_course(assignment),
                    assignment_title(assignment),
                    os.path.basename(path),
                )
            )
        return entries, len(source)

    def render(self, stdscr, theme) -> None:
        height, width = stdscr.getmaxyx()
        fill_rect(stdscr, 0, 0, height, width, theme.get("surface"))

        if terminal_too_small(height, width):
            safe_addstr(
                stdscr,
                0,
                0,
                "Expande la terminal para ver el resumen (mínimo 60×18).",
                theme.get("danger"),
            )
            return

        entries, pending_count = self._pdf_entries()

        logo_y = 1
        if width >= BANNER_WIDTH + 4 and height >= 22:
            logo_x = (width - BANNER_WIDTH) // 2
            draw_large_logo(stdscr, logo_y, logo_x, theme)
            logo_h = BANNER_HEIGHT
        else:
            logo_x = max(0, (width - PIXEL_LOGO_WIDTH) // 2)
            draw_pixel_logo(stdscr, logo_y, logo_x, theme)
            logo_h = PIXEL_LOGO_HEIGHT

        subtitle = "· Sesión completada ·"
        subtitle_y = logo_y + logo_h + 1
        safe_addstr(
            stdscr,
            subtitle_y,
            max(0, (width - len(subtitle)) // 2),
            subtitle,
            theme.get("muted"),
        )

        count_line = (
            f"PDFs listos para subir: {len(entries)}   ·   "
            f"Tareas pendientes: {pending_count}"
        )
        safe_addstr(
            stdscr,
            subtitle_y + 1,
            max(0, (width - len(count_line)) // 2),
            truncate(count_line, width - 4),
            theme.get("success") if entries else theme.get("warning"),
        )

        list_y = subtitle_y + 3
        available_rows = max(0, height - list_y - 2)
        if not entries:
            message = "No hay PDFs generados todavía."
            safe_addstr(
                stdscr,
                list_y,
                max(0, (width - len(message)) // 2),
                message,
                theme.get("muted"),
            )
        else:
            for index, (course, title, filename) in enumerate(
                entries[:available_rows]
            ):
                course_text = f"[{course}] " if course else ""
                line = f"• {course_text}{title}  →  {filename}"
                safe_addstr(
                    stdscr,
                    list_y + index,
                    2,
                    truncate(line, width - 4),
                    theme.get("text"),
                )

            if len(entries) > available_rows:
                remaining = len(entries) - available_rows
                safe_addstr(
                    stdscr,
                    list_y + max(0, available_rows - 1),
                    2,
                    f"… y {remaining} PDF(s) más",
                    theme.get("muted"),
                )

        footer = StatusBar(
            Rect(0, height - 1, width, 1),
            [
                StatusItem("U", "Subir tareas"),
                StatusItem("V", "Volver al calendario"),
                StatusItem("Q", "Salir"),
            ],
        )
        footer.draw(stdscr, theme)

    def handle_input(self, ch: int) -> None:
        if ch in (ord("q"), ord("Q"), 27):
            self.app.quit()
        elif ch in (ord("v"), ord("V")):
            self.app.pop_to("calendar")
        elif ch in (ord("u"), ord("U")):
            self.app.push("upload")
