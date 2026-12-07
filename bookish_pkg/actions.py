"""
Assignment actions used by the TUI screens.

Keeping the side effects here (Gemini, Neovim, Playwright, Moodle) lets the
screens stay focused on rendering and navigation.
"""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile

from bookish_pkg.config import (
    ASSIGNMENTS_FILE,
    STUDENT_ENROLMENT,
    STUDENT_NAME,
)
from bookish_pkg.paths import draft_path, find_assignment_pdf, presentation_path
from bookish_pkg.serializers import load_assignments, save_assignments
from bookish_pkg.tui.suspend import suspend_curses
from bookish_pkg.utils import build_cover_page_html, open_draft_in_editor

log = logging.getLogger(__name__)


def _status(context: dict, message: str, category: str = "info") -> None:
    context["status"] = (message, category)
    logger = context.get("logger")
    if logger is not None:
        logger.log(message, category)


def _field(assignment, name: str, default=""):
    if hasattr(assignment, name):
        return getattr(assignment, name) or default
    return assignment.get(name, default) or default


def has_pdf(assignment) -> bool:
    return find_assignment_pdf(assignment) is not None


def remove_assignment_from_cache(context: dict, assignment) -> None:
    """Remove an uploaded assignment from the on-disk cache and in-memory lists."""
    target_url = _field(assignment, "url")
    target_id = _field(assignment, "id")

    try:
        cached = load_assignments(ASSIGNMENTS_FILE)
    except Exception as exc:
        log.warning("Could not reload cache while removing assignment: %s", exc)
        cached = []

    remaining = [
        item
        for item in cached
        if not (
            (target_url and item.url == target_url)
            or (target_id and item.id == target_id)
        )
    ]
    if len(remaining) != len(cached):
        try:
            save_assignments(ASSIGNMENTS_FILE, remaining)
        except Exception as exc:
            log.warning("Could not persist cache after removal: %s", exc)

    for key in ("assignments", "pending"):
        items = context.get(key, [])
        context[key] = [
            item
            for item in items
            if not (
                (target_url and _field(item, "url") == target_url)
                or (target_id and _field(item, "id") == target_id)
            )
        ]


def prepare_draft_prompt(context: dict, assignment) -> tuple[bool, str | None]:
    """Validate the API key and open the prompt editor.

    Returns ``(can_continue, custom_prompt)``. ``custom_prompt`` is ``None``
    when the user aborted the editor.
    """
    from bookish_pkg.config import AI_PROVIDER, OPENCODE_API_KEY
    from bookish_pkg.generator import open_prompt_editor

    if AI_PROVIDER == "opencode":
        if not OPENCODE_API_KEY:
            _status(context, "OPENCODE_API_KEY no está configurada.", "error")
            return False, None
    elif not os.environ.get("GEMINI_API_KEY"):
        _status(context, "GEMINI_API_KEY no está configurada.", "error")
        return False, None

    return True, open_prompt_editor(context.get("stdscr"), assignment)


def generate_draft_markdown(assignment, custom_prompt: str | None = None) -> str:
    """Run Gemini and write the Markdown draft. Intended for a worker thread.

    This function deliberately does not touch the TUI or ``context`` so it can
    run while the loading screen animates.
    """
    from bookish_pkg.generator import generate_assignment_draft_auto

    title = _field(assignment, "title", "Sin Título")
    draft_content = generate_assignment_draft_auto(
        title=title,
        description=_field(assignment, "description"),
        course_code=_field(assignment, "course_code"),
        course_name=_field(assignment, "course_name"),
        due_date=_field(assignment, "due_date", "Sin fecha límite"),
        additional_info="",
        custom_prompt=custom_prompt,
        image_paths=_field(assignment, "attached_images", []),
    )

    header = build_cover_page_html(
        course_code=_field(assignment, "course_code"),
        title=title,
        student_name=_field(assignment, "student_name", STUDENT_NAME),
        student_enrolment=_field(
            assignment,
            "student_enrolment",
            STUDENT_ENROLMENT,
        ),
        due_date=_field(assignment, "due_date", "Sin fecha límite"),
    )

    md_file = draft_path(assignment)
    os.makedirs(os.path.dirname(md_file), exist_ok=True)
    with open(md_file, "w", encoding="utf-8") as handle:
        handle.write(header + "\n\n" + draft_content)

    assignment["md_file"] = md_file
    return md_file


def finalize_draft(context: dict, assignment, md_file: str) -> bool:
    """Open the generated Markdown in the editor and compile it to PDF."""
    from bookish_pkg.converter import convert_md_to_pdf

    title = _field(assignment, "title", "Sin Título")
    _status(context, f"Borrador guardado: {os.path.basename(md_file)}", "success")

    if not open_draft_in_editor(md_file):
        _status(
            context,
            "Edición abortada (:cq). El borrador queda en disco sin compilar.",
            "warning",
        )
        return False

    try:
        convert_md_to_pdf(target=md_file)
    except Exception as exc:
        _status(context, f"Error convirtiendo a PDF: {exc}", "error")
        log.exception("PDF conversion failed")
        return False

    _status(context, f"PDF generado para '{title}'.", "success")
    return True


def reopen_existing_draft(context: dict, assignment) -> bool:
    """Edit an existing Markdown draft and recompile it without calling the AI."""
    from bookish_pkg.converter import convert_md_to_pdf

    title = _field(assignment, "title", "Sin Título")
    md_file = draft_path(assignment)
    if not os.path.isfile(md_file):
        _status(
            context,
            f"No se encontró el .md de '{title}' para editar.",
            "error",
        )
        return False

    if not open_draft_in_editor(md_file):
        _status(
            context,
            "Edición abortada (:cq). El PDF no se regeneró.",
            "warning",
        )
        return False

    try:
        convert_md_to_pdf(target=md_file)
    except Exception as exc:
        _status(context, f"Error convirtiendo a PDF: {exc}", "error")
        log.exception("PDF conversion failed")
        return False

    _status(context, f"PDF regenerado para '{title}'.", "success")
    return True


def generate_draft(context: dict, assignment) -> bool:
    """Synchronous draft flow kept for compatibility outside the TUI."""
    can_continue, custom_prompt = prepare_draft_prompt(context, assignment)
    if not can_continue:
        return False
    if custom_prompt is None:
        _status(context, "Edición del prompt cancelada.", "warning")
        return False

    _status(
        context,
        f"Generando borrador para '{_field(assignment, 'title', 'Sin Título')}'...",
        "info",
    )
    try:
        md_file = generate_draft_markdown(assignment, custom_prompt)
    except Exception as exc:
        _status(context, f"Error generando borrador: {exc}", "error")
        log.exception("Draft generation failed")
        return False

    return finalize_draft(context, assignment, md_file)


def render_presentation(context: dict, assignment) -> bool:
    from bookish_pkg.converter import render_presentation_png

    title = _field(assignment, "title", "Sin Título")
    try:
        output = render_presentation_png(
            assignment,
            output_path=presentation_path(assignment),
        )
    except Exception as exc:
        _status(context, f"Error generando presentación: {exc}", "error")
        log.exception("Presentation rendering failed")
        return False

    _status(context, f"Presentación guardada: {os.path.basename(output)}", "success")
    return True


def handoff(context: dict, assignment) -> bool:
    from bookish_pkg.handoff import create_handoff_file, handle_agent_handoff

    title = _field(assignment, "title", "Sin Título")
    try:
        handoff_file, output_draft = create_handoff_file(assignment)
    except Exception as exc:
        _status(context, f"Error creando handoff: {exc}", "error")
        log.exception("Handoff creation failed")
        return False

    try:
        handle_agent_handoff(
            context.get("stdscr"),
            handoff_file,
            output_draft,
            title,
        )
    except Exception as exc:
        _status(context, f"Error en handoff: {exc}", "error")
        log.exception("Handoff workflow failed")
        return False

    _status(context, f"Handoff preparado para '{title}'.", "success")
    return True


def upload(context: dict, assignment) -> bool:
    from bookish_pkg.scraper import upload_assignment_submission

    title = _field(assignment, "title", "Sin Título")
    pdf_file = find_assignment_pdf(assignment)
    if not pdf_file:
        _status(
            context,
            f"No hay PDF para '{title}'. Genera el borrador primero.",
            "error",
        )
        return False

    _status(context, f"Subiendo '{title}' a Moodle...", "info")
    success, message = upload_assignment_submission(
        _field(assignment, "url"),
        pdf_file,
    )
    if success:
        remove_assignment_from_cache(context, assignment)
        _status(context, f"✓ {title}: {message}", "success")
        return True

    _status(context, f"✗ {title}: {message}", "error")
    return False


def open_attachments(context: dict, assignment) -> None:
    """Open the extracted attachment text in a read-only editor buffer."""
    from bookish_pkg.generator import (
        _extract_attachment_blocks,
        _has_attachments,
        format_description_for_tui,
    )

    description = _field(assignment, "description")
    if not _has_attachments(description):
        _status(context, "Esta tarea no tiene adjuntos extraídos.", "warning")
        return

    blocks = _extract_attachment_blocks(description)
    if not blocks:
        _status(context, "No se encontró texto de adjuntos.", "warning")
        return

    combined = ""
    for filename, text in blocks:
        combined += f"{'=' * 60}\n  Adjunto: {filename}\n{'=' * 60}\n\n{text}\n\n"

    with tempfile.NamedTemporaryFile(
        suffix=".md",
        mode="w",
        delete=False,
        encoding="utf-8",
        prefix="bookish_adjunto_",
    ) as handle:
        handle.write(combined)
        temp_path = handle.name

    editor = "nvim" if _which("nvim") else (
        os.environ.get("EDITOR") or os.environ.get("VISUAL") or "vim"
    )
    try:
        with suspend_curses(context.get("stdscr")):
            try:
                subprocess.run([editor, "-R", temp_path])
            except FileNotFoundError:
                fallback = os.environ.get("EDITOR") or os.environ.get("VISUAL") or "vim"
                subprocess.run([fallback, "-R", temp_path])
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


def _which(binary: str) -> bool:
    import shutil

    return shutil.which(binary) is not None
