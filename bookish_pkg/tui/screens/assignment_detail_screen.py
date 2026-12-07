"""Assignment detail screen with the full action palette."""

from __future__ import annotations

import curses
import os
import textwrap

from bookish_pkg.actions import (
    finalize_draft,
    generate_draft_markdown,
    handoff,
    open_attachments,
    prepare_draft_prompt,
    render_presentation,
    reopen_existing_draft,
    upload,
)
from bookish_pkg.generator import format_description_for_tui
from bookish_pkg.paths import draft_path, find_assignment_pdf
from bookish_pkg.tui.app import Screen
from bookish_pkg.tui.brand import draw_pixel_logo
from bookish_pkg.tui.calendar_logic import (
    assignment_course,
    assignment_title,
    due_datetime_of,
    urgency,
)
from bookish_pkg.tui.utils import (
    fill_rect,
    safe_addstr,
    terminal_too_small,
    truncate,
)
from bookish_pkg.tui.widgets import Panel, Rect, ScrollableText, StatusBar, StatusItem


class AssignmentDetailScreen(Screen):
    name = "detail"

    def __init__(self, app, assignments=None, index=0, origin="calendar", **kwargs) -> None:
        super().__init__(app, **kwargs)
        self.assignments = list(assignments or [])
        self.index = max(0, min(index, max(0, len(self.assignments) - 1)))
        self.origin = origin
        self.scroll_pos = 0
        self.max_scroll = 0
        self._wrapped_lines: list[str] = []
        self._wrapped_width = -1

    # ------------------------------------------------------------------
    # Data helpers
    # ------------------------------------------------------------------
    @property
    def assignment(self):
        if not self.assignments:
            return None
        return self.assignments[self.index]

    def _title(self) -> str:
        return assignment_title(self.assignment) if self.assignment else "Sin título"

    def _course(self) -> str:
        return assignment_course(self.assignment) if self.assignment else ""

    def _description_lines(self, width: int) -> list[str]:
        if not self.assignment:
            return ["No hay asignaciones para mostrar."]
        if width == self._wrapped_width and self._wrapped_lines:
            return self._wrapped_lines

        raw = str(self.assignment.get("description", "") or "")
        if not raw.strip():
            return ["Sin instrucciones disponibles para esta tarea."]
        formatted = format_description_for_tui(raw)
        lines: list[str] = []
        for paragraph in formatted.splitlines():
            if not paragraph.strip():
                lines.append("")
            else:
                lines.extend(textwrap.wrap(paragraph, width=max(10, width)) or [""])
        self._wrapped_lines = lines
        self._wrapped_width = width
        return lines

    def _due_text(self) -> str:
        due = due_datetime_of(self.assignment) if self.assignment else None
        if due:
            return due.strftime("%d/%m/%Y %H:%M")
        return "Sin fecha"

    def _state_text(self) -> str:
        if not self.assignment:
            return ""
        due = due_datetime_of(self.assignment)
        if due is None:
            return "Sin fecha"
        from datetime import datetime

        remaining = (due - datetime.now()).total_seconds()
        if remaining < 0:
            return "Vencida"
        if remaining <= 48 * 3600:
            return "Vence pronto"
        return "Pendiente"

    def _state_style(self) -> str:
        return urgency(self.assignment) if self.assignment else "muted"

    def _move_assignment(self, delta: int) -> None:
        if not self.assignments:
            return
        # Cyclic navigation: after the last task comes the first one again.
        self.index = (self.index + delta) % len(self.assignments)
        self.scroll_pos = 0
        self.max_scroll = 0
        self._wrapped_lines = []

    def _scroll(self, delta: int) -> None:
        self.scroll_pos = max(0, min(self.max_scroll, self.scroll_pos + delta))

    def _next_or_back(self) -> None:
        if self.index + 1 < len(self.assignments):
            self._move_assignment(1)
        else:
            self.app.pop()

    def _refresh_after_upload(self) -> None:
        """Drop the uploaded assignment from the current detail list."""
        uploaded = self.assignment
        uploaded_url = uploaded.get("url") if uploaded is not None else None
        self.assignments = [
            assignment
            for assignment in self.assignments
            if assignment is not uploaded
            and not (uploaded_url and assignment.get("url") == uploaded_url)
        ]
        if not self.assignments:
            self.app.pop()
            return
        self.index = min(self.index, len(self.assignments) - 1)
        self.scroll_pos = 0
        self.max_scroll = 0
        self._wrapped_lines = []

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
                "Expande la terminal para ver el detalle (mínimo 60×18).",
                theme.get("danger"),
            )
            safe_addstr(stdscr, 1, 0, "Presiona Q para salir.", theme.get("muted"))
            return

        if not self.assignment:
            safe_addstr(stdscr, 2, 2, "No hay asignaciones para mostrar.", theme.get("warning"))
            return

        # Header -------------------------------------------------------
        course = self._course()
        logo_width = draw_pixel_logo(stdscr, 0, 2, theme)
        info_x = 2 + logo_width + 3
        safe_addstr(stdscr, 0, info_x, "Detalle de la tarea", theme.get("muted"))
        safe_addstr(
            stdscr,
            1,
            info_x,
            f"Tarea {self.index + 1} de {len(self.assignments)}",
            theme.get("muted"),
        )
        breadcrumb = (
            f"Calendario › {course + ' › ' if course else ''}"
            f"{truncate(self._title(), 70)}"
        )
        safe_addstr(stdscr, 2, 2, breadcrumb, theme.get("muted"))

        # Metadata panel ----------------------------------------------
        pdf_path = find_assignment_pdf(self.assignment)
        pdf_ready = pdf_path is not None
        md_file = draft_path(self.assignment)
        can_edit_md = os.path.isfile(md_file)
        edit_available = pdf_ready and can_edit_md

        meta_y = 4
        meta_h = 6 if pdf_ready else 5
        meta_panel = Panel(Rect(1, meta_y, width - 2, meta_h), title="Detalle de la tarea")
        meta_panel.draw(stdscr, theme)

        label_x = 3
        value_x = 17
        safe_addstr(stdscr, meta_y + 1, label_x, "Asignatura:", theme.get("primary"))
        safe_addstr(
            stdscr,
            meta_y + 1,
            value_x,
            truncate(f"{course or '—'}  {self.assignment.get('course_name', '')}", width - value_x - 2),
            theme.get("text"),
        )
        safe_addstr(stdscr, meta_y + 2, label_x, "Vence:", theme.get("primary"))
        safe_addstr(
            stdscr,
            meta_y + 2,
            value_x,
            f"{self._due_text()}   ·   {self._state_text()}",
            theme.get(self._state_style()),
        )
        safe_addstr(stdscr, meta_y + 3, label_x, "Entrega:", theme.get("primary"))
        pdf_state = "PDF listo para subir" if pdf_ready else "Sin PDF generado"
        safe_addstr(
            stdscr,
            meta_y + 3,
            value_x,
            pdf_state,
            theme.get("success") if pdf_ready else theme.get("muted"),
        )
        if pdf_ready:
            safe_addstr(stdscr, meta_y + 4, label_x, "Editar:", theme.get("primary"))
            if can_edit_md:
                edit_text = "[M] Modificar .md"
                edit_style = "warning"
            else:
                edit_text = "No se encontró el .md original"
                edit_style = "muted"
            safe_addstr(
                stdscr,
                meta_y + 4,
                value_x,
                truncate(edit_text, width - value_x - 2),
                theme.get(edit_style),
            )

        # Description panel -------------------------------------------
        status_h = 1
        footer_h = 1
        desc_y = meta_y + meta_h
        desc_h = max(4, height - desc_y - status_h - footer_h)
        desc_panel = Panel(Rect(1, desc_y, width - 2, desc_h), title="Instrucciones")
        desc_panel.draw(stdscr, theme)

        inner = Rect(3, desc_y + 1, max(0, width - 6), max(0, desc_h - 2))
        lines = self._description_lines(inner.width)
        text_pane = ScrollableText(inner, lines, scroll=self.scroll_pos)
        text_pane.draw(stdscr, theme)
        self.scroll_pos = text_pane.scroll
        self.max_scroll = text_pane.max_scroll

        if "[INICIO ADJUNTO:" in str(self.assignment.get("description", "")):
            hint = "Ctrl+O ver adjuntos"
            safe_addstr(
                stdscr,
                desc_y + desc_h - 1,
                3,
                hint,
                theme.get("muted"),
            )

        # Status line --------------------------------------------------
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
                height - 2,
                2,
                truncate(status_message, width - 4),
                theme.get(style),
            )

        # Footer -------------------------------------------------------
        if width < 80:
            footer_items = [
                StatusItem("Y", "IA"),
                StatusItem("jk", "Scroll"),
                StatusItem("hl", "Tarea"),
                StatusItem("v", "Cal"),
                StatusItem("Q", "Salir"),
            ]
        elif width < 100:
            footer_items = [StatusItem("Y", "IA")]
            if edit_available:
                footer_items.append(StatusItem("M", "MD"))
            footer_items.extend(
                [
                    StatusItem("U", "Subir"),
                    StatusItem("jk", "Scroll"),
                    StatusItem("hl", "Tarea"),
                    StatusItem("v", "Cal"),
                    StatusItem("Q", "Salir"),
                ]
            )
        elif width < 120:
            footer_items = [StatusItem("Y", "Borrador")]
            if edit_available:
                footer_items.append(StatusItem("M", "Editar"))
            footer_items.extend(
                [
                    StatusItem("P", "PNG"),
                    StatusItem("U", "Subir"),
                    StatusItem("jk", "Scroll"),
                    StatusItem("hl", "Tarea"),
                    StatusItem("v", "Cal"),
                    StatusItem("Q", "Salir"),
                ]
            )
        else:
            footer_items = [StatusItem("Y", "Borrador")]
            if edit_available:
                footer_items.append(StatusItem("M", "Editar"))
            footer_items.extend(
                [
                    StatusItem("P", "PNG"),
                    StatusItem("H", "Handoff"),
                    StatusItem("U", "Subir"),
                    StatusItem("N", "Omitir"),
                    StatusItem("jk", "Scroll"),
                    StatusItem("hl", "Tarea"),
                    StatusItem("v", "Cal"),
                    StatusItem("Q", "Salir"),
                ]
            )
        footer = StatusBar(Rect(0, height - 1, width, 1), footer_items)
        footer.draw(stdscr, theme)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _start_draft(self) -> None:
        if not self.assignment:
            return

        can_continue, custom_prompt = prepare_draft_prompt(
            self.context,
            self.assignment,
        )
        if not can_continue:
            return
        if custom_prompt is None:
            self.app.set_status("Edición del prompt cancelada.", "warning")
            return

        assignment = self.assignment
        title = assignment_title(assignment)
        self.app.push(
            "loading",
            title="Generando borrador",
            message=f"Generando borrador para '{title}'...",
            task=lambda: generate_draft_markdown(assignment, custom_prompt),
            on_finished=self._finish_draft,
        )

    def _finish_draft(self, md_file, error) -> None:
        if error is not None:
            self.app.set_status(
                f"Error generando borrador: {error}",
                "error",
            )
            return
        if not md_file:
            return
        self.app.set_status(
            f"Borrador guardado: {os.path.basename(md_file)}",
            "success",
        )
        finalize_draft(self.context, self.assignment, md_file)

    def _start_upload(self) -> None:
        if not self.assignment:
            return
        if find_assignment_pdf(self.assignment) is None:
            self.app.set_status(
                f"No hay PDF para '{assignment_title(self.assignment)}'.",
                "warning",
            )
            return

        assignment = self.assignment
        self.app.push(
            "loading",
            title="Subiendo entrega",
            message=f"Subiendo '{assignment_title(assignment)}' a Moodle...",
            task=lambda: upload(self.context, assignment),
            on_finished=self._finish_upload,
        )

    def _finish_upload(self, result, error) -> None:
        if error is not None:
            self.app.set_status(f"Error subiendo entrega: {error}", "error")
            return
        if result:
            self._refresh_after_upload()

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------
    def handle_input(self, ch: int) -> None:
        if not self.assignment:
            self.app.pop()
            return

        # Vim-style navigation for the detail view:
        #   j/k -> scroll instructions, h/l -> previous/next assignment,
        #   v/Esc -> back to the calendar.
        if ch in (ord("j"), curses.KEY_DOWN):
            self._scroll(1)
        elif ch in (ord("k"), curses.KEY_UP):
            self._scroll(-1)
        elif ch == curses.KEY_NPAGE:
            self._scroll(10)
        elif ch == curses.KEY_PPAGE:
            self._scroll(-10)
        elif ch in (ord("h"), curses.KEY_LEFT, ord("[")):
            self._move_assignment(-1)
        elif ch in (ord("l"), curses.KEY_RIGHT, ord("]")):
            self._move_assignment(1)
        elif ch in (ord("n"),):
            self._move_assignment(1)
        elif ch in (ord("v"), ord("V"), 27):
            self.app.pop()
        elif ch == 15:  # Ctrl+O
            open_attachments(self.context, self.assignment)
        elif ch in (ord("y"), ord("Y"), 10, 13, curses.KEY_ENTER):
            self._start_draft()
        elif ch in (ord("m"), ord("M")):
            reopen_existing_draft(self.context, self.assignment)
        elif ch in (ord("p"), ord("P")):
            render_presentation(self.context, self.assignment)
        elif ch in (ord("H"), ord("A"), ord("O")):
            handoff(self.context, self.assignment)
        elif ch in (ord("u"), ord("U")):
            self._start_upload()
        elif ch in (ord("N"),):
            self._next_or_back()
        elif ch in (ord("q"), ord("Q")):
            self.app.push("completion")
