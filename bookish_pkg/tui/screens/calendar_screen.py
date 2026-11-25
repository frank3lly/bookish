"""Monthly assignment calendar, the home screen of Bookish."""

from __future__ import annotations

import curses
from datetime import date, datetime

from bookish_pkg.models import Assignment
from bookish_pkg.tui.brand import PIXEL_LOGO_HEIGHT, draw_pixel_logo
from bookish_pkg.tui.calendar_logic import (
    MONTH_NAMES_ES,
    WEEKDAY_NAMES_ES,
    assignment_course,
    assignment_title,
    clamp_day,
    days_in_month,
    due_datetime_of,
    group_assignments_by_day,
    month_label,
    month_matrix,
    next_month,
    prev_month,
    urgency,
)
from bookish_pkg.tui.app import Screen
from bookish_pkg.tui.utils import (
    draw_hline,
    fill_rect,
    safe_addstr,
    terminal_too_small,
    truncate,
)
from bookish_pkg.tui.widgets import ListBox, Rect, StatusBar, StatusItem


class CalendarScreen(Screen):
    name = "calendar"

    def __init__(self, app, **kwargs) -> None:
        super().__init__(app, **kwargs)
        today = date.today()
        self.assignments: list[Assignment] = list(self.context.get("pending", []))
        self.year = kwargs.get("year", today.year)
        self.month = kwargs.get("month", today.month)
        self.selected_day = kwargs.get("selected_day", today.day)
        self.selected_day = clamp_day(self.year, self.month, self.selected_day)
        self.selected_assignment = 0
        self.by_day: dict[int, list[Assignment]] = {}
        self.undated: list[Assignment] = []
        self._reload()
        self._jump_to_nearest_month_if_empty()

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------
    def _reload(self) -> None:
        self.assignments = list(self.context.get("pending", self.assignments))
        self.by_day, self.undated = group_assignments_by_day(
            self.assignments, self.year, self.month
        )
        self.selected_day = clamp_day(self.year, self.month, self.selected_day)
        self._clamp_assignment_selection()

    def _clamp_assignment_selection(self) -> None:
        items = self.day_items()
        if not items:
            self.selected_assignment = 0
        else:
            self.selected_assignment = max(0, min(len(items) - 1, self.selected_assignment))

    def _jump_to_nearest_month_if_empty(self) -> None:
        """Open the next month with deadlines when the current one is empty."""
        if self.by_day or not self.assignments:
            return

        due_dates = [
            due
            for due in (due_datetime_of(assignment) for assignment in self.assignments)
            if due is not None
        ]
        if not due_dates:
            return

        target = min(due_dates)
        if (target.year, target.month) == (self.year, self.month):
            return

        previous_label = month_label(self.year, self.month)
        self.year, self.month = target.year, target.month
        self.selected_day = target.day
        self.selected_assignment = 0
        self._reload()
        self.app.set_status(
            f"Sin pendientes en {previous_label}; mostrando "
            f"{month_label(self.year, self.month)}.",
            "info",
        )

    def day_items(self) -> list[Assignment]:
        return list(self.by_day.get(self.selected_day, []))

    def _change_month(self, direction: int) -> None:
        if direction < 0:
            self.year, self.month = prev_month(self.year, self.month)
        else:
            self.year, self.month = next_month(self.year, self.month)
        self.selected_day = 1
        self.selected_assignment = 0
        self._reload()
        self.app.set_status(f"Mes: {month_label(self.year, self.month)}", "info")

    def _change_day(self, delta: int) -> None:
        self.selected_day = clamp_day(self.year, self.month, self.selected_day + delta)
        self.selected_assignment = 0

    def _go_today(self) -> None:
        today = date.today()
        self.year, self.month, self.selected_day = today.year, today.month, today.day
        self.selected_assignment = 0
        self._reload()

    def _open_selected(self) -> None:
        items = self.day_items()
        if not items:
            self.app.set_status("No hay asignaciones para este día.", "warning")
            return

        # Detail navigation should walk every deadline in the visible month,
        # not only the tasks of the selected day.
        month_items = [
            assignment
            for day in sorted(self.by_day)
            for assignment in self.by_day[day]
        ]
        month_items.sort(
            key=lambda assignment: due_datetime_of(assignment) or datetime.max
        )

        selected = items[min(self.selected_assignment, len(items) - 1)]
        index = next(
            (
                position
                for position, assignment in enumerate(month_items)
                if assignment is selected
            ),
            0,
        )
        self.app.set_status("", "info")
        self.app.push(
            "detail",
            assignments=month_items,
            index=index,
            origin="calendar",
        )

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def render(self, stdscr, theme) -> None:
        height, width = stdscr.getmaxyx()
        fill_rect(stdscr, 0, 0, height, width, theme.get("surface"))

        if terminal_too_small(height, width):
            safe_addstr(
                stdscr,
                0,
                0,
                "Expande la terminal para ver el calendario (mínimo 60×18).",
                theme.get("danger"),
            )
            safe_addstr(
                stdscr,
                1,
                0,
                "Presiona Q para salir.",
                theme.get("muted"),
            )
            return

        self._reload()

        # Header -------------------------------------------------------
        logo_width = draw_pixel_logo(stdscr, 0, 2, theme)
        info_x = 2 + logo_width + 3
        safe_addstr(
            stdscr,
            0,
            info_x,
            "Calendario académico",
            theme.get("muted"),
        )
        count_label = "pendientes" if width >= 78 else "pend."
        subtitle = (
            f"{month_label(self.year, self.month)}  ·  "
            f"{len(self.assignments)} {count_label}"
        )
        safe_addstr(stdscr, 1, info_x, subtitle, theme.get("muted"))

        # Layout -------------------------------------------------------
        footer_h = 1
        status_h = 1
        # One blank line between the brand/header and the weekday row.
        weekday_y = PIXEL_LOGO_HEIGHT + 1
        grid_y = weekday_y + 2
        max_grid_h = height - footer_h - status_h - grid_y - 4
        row_h = max(1, min(4, max_grid_h // 6))
        panel_y = grid_y + 6 * row_h
        panel_h = max(4, height - footer_h - status_h - panel_y)

        cal_x = 1
        cal_w = width - 2
        cell_w = max(5, cal_w // 7)

        # Weekday header ----------------------------------------------
        for column, name in enumerate(WEEKDAY_NAMES_ES):
            x = cal_x + column * cell_w
            safe_addstr(
                stdscr,
                weekday_y,
                x + max(0, (cell_w - len(name)) // 2),
                name,
                theme.get("primary"),
            )
        draw_hline(
            stdscr,
            weekday_y + 1,
            cal_x,
            min(cal_w, cell_w * 7),
            theme.get("border"),
        )

        # Month grid ---------------------------------------------------
        matrix = month_matrix(self.year, self.month, firstweekday=0)
        today = date.today()
        for row_index, week in enumerate(matrix):
            for column, day in enumerate(week):
                x = cal_x + column * cell_w
                y = grid_y + row_index * row_h
                if y + row_h > panel_y:
                    break
                if day == 0:
                    fill_rect(stdscr, y, x, row_h, cell_w, theme.get("surface"))
                    continue

                is_selected = day == self.selected_day
                is_today = (
                    day == today.day
                    and self.month == today.month
                    and self.year == today.year
                )
                items = self.by_day.get(day, [])
                self._draw_day_cell(
                    stdscr,
                    theme,
                    x,
                    y,
                    cell_w,
                    row_h,
                    day,
                    items,
                    is_selected,
                    is_today,
                )

        # Selected-day panel ------------------------------------------
        self._draw_day_panel(
            stdscr,
            theme,
            cal_x,
            panel_y,
            min(cal_w, cell_w * 7),
            panel_h,
        )

        # Status + footer ---------------------------------------------
        status_message, status_category = self.context.get("status", ("", "info"))
        if status_h and status_message:
            style = {
                "success": "success",
                "warning": "warning",
                "error": "danger",
                "danger": "danger",
            }.get(status_category, "muted")
            safe_addstr(
                stdscr,
                height - 2,
                2,
                truncate(status_message, width - 4),
                theme.get(style),
            )

        if width < 70:
            footer_items = [
                StatusItem("hl", "Mes"),
                StatusItem("jk", "Día"),
                StatusItem("⏎", "Abrir"),
                StatusItem("U", "Subir"),
                StatusItem("Q", "Salir"),
            ]
        elif width < 90:
            footer_items = [
                StatusItem("h/l", "Mes"),
                StatusItem("j/k", "Día"),
                StatusItem("Enter", "Abrir"),
                StatusItem("U", "Subir"),
                StatusItem("Q", "Salir"),
            ]
        else:
            footer_items = [
                StatusItem("h/l", "Mes"),
                StatusItem("j/k", "Día"),
                StatusItem("n/p", "Tarea"),
                StatusItem("Enter", "Abrir"),
                StatusItem("U", "Subir"),
                StatusItem("G", "Hoy"),
                StatusItem("Q", "Salir"),
            ]
        footer = StatusBar(Rect(0, height - 1, width, 1), footer_items)
        footer.draw(stdscr, theme)

    def _draw_day_cell(
        self,
        stdscr,
        theme,
        x: int,
        y: int,
        width: int,
        height: int,
        day: int,
        items: list[Assignment],
        is_selected: bool,
        is_today: bool,
    ) -> None:
        if is_selected:
            base_attr = theme.get("highlight")
            number_attr = theme.get("highlight_bold")
        elif is_today:
            base_attr = theme.get("surface")
            number_attr = theme.get("primary_bold")
        else:
            base_attr = theme.get("surface")
            number_attr = theme.get("text")

        fill_rect(stdscr, y, x, height, width, base_attr)
        safe_addstr(stdscr, y, x + 1, f"{day:2d}", number_attr)

        if items:
            dots = "●" * min(3, len(items))
            if is_selected:
                dot_attr = theme.get("highlight_bold")
            else:
                dot_attr = theme.get(urgency(items[0]))
            if height >= 2:
                safe_addstr(stdscr, y + 1, x + 1, dots, dot_attr)
                if len(items) > 3:
                    safe_addstr(
                        stdscr,
                        y + 1,
                        x + 1 + len(dots),
                        f"+{len(items) - 3}",
                        dot_attr,
                    )
            else:
                safe_addstr(
                    stdscr,
                    y,
                    x + max(4, width - len(dots) - 1),
                    dots,
                    dot_attr,
                )

    def _draw_day_panel(
        self,
        stdscr,
        theme,
        x: int,
        y: int,
        width: int,
        height: int,
    ) -> None:
        from bookish_pkg.tui.widgets import Panel

        title = f"{self.selected_day} de {MONTH_NAMES_ES[self.month]}"
        panel = Panel(Rect(x, y, width, height), title=title)
        panel.draw(stdscr, theme)

        items = self.day_items()
        inner = Rect(x + 2, y + 1, max(0, width - 4), max(0, height - 2))

        if not items:
            safe_addstr(
                stdscr,
                inner.y,
                inner.x,
                "Sin asignaciones para este día.",
                theme.get("muted"),
            )
            if self.undated:
                safe_addstr(
                    stdscr,
                    inner.y + 1,
                    inner.x,
                    f"{len(self.undated)} tarea(s) sin fecha de entrega.",
                    theme.get("warning"),
                )
            return

        lines = []
        styles = []
        for assignment in items:
            due = due_datetime_of(assignment)
            time_text = due.strftime("%H:%M") if due else "--:--"
            course = assignment_course(assignment)
            course_text = f"[{course}] " if course else ""
            lines.append(f"{time_text}  {course_text}{assignment_title(assignment)}")
            styles.append(urgency(assignment))

        listbox = ListBox(
            inner,
            lines,
            selected=self.selected_assignment,
            style_for=lambda index, _text: styles[index] if index < len(styles) else "text",
        )
        listbox.draw(stdscr, theme)

        if len(items) > 1:
            hint = f"n/p para elegir ({self.selected_assignment + 1}/{len(items)})"
            safe_addstr(
                stdscr,
                y + height - 1,
                x + width - len(hint) - 2,
                hint,
                theme.get("muted"),
            )

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------
    def handle_input(self, ch: int) -> None:
        if ch in (ord("q"), ord("Q"), 27):
            self.app.quit()
        elif ch in (curses.KEY_LEFT, ord("h")):
            self._change_month(-1)
        elif ch in (curses.KEY_RIGHT, ord("l")):
            self._change_month(1)
        elif ch in (curses.KEY_UP, ord("k")):
            self._change_day(-1)
        elif ch in (curses.KEY_DOWN, ord("j")):
            self._change_day(1)
        elif ch in (ord("g"), ord("G")):
            self._go_today()
        elif ch in (ord("n"), ord("]")):
            items = self.day_items()
            if items:
                self.selected_assignment = (self.selected_assignment + 1) % len(items)
        elif ch in (ord("p"), ord("[")):
            items = self.day_items()
            if items:
                self.selected_assignment = (self.selected_assignment - 1) % len(items)
        elif ch in (10, 13, curses.KEY_ENTER, ord(" ")):
            self._open_selected()
        elif ch in (ord("u"), ord("U")):
            self.app.push("upload")
        elif ch in (ord("r"), ord("R")):
            self._reload()
            self.app.set_status("Calendario recargado.", "success")
