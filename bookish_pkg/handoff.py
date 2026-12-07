"""Agent handoff workflow: context file, clipboard and tmux/OpenCode pane."""

from __future__ import annotations

import os
import re
import shutil
import subprocess

from bookish_pkg.atomic_io import atomic_write_text
from bookish_pkg.config import (
    CONVERTER_FORMAT_FILE,
    PROJECT_ROOT,
    STUDENT_ENROLMENT,
    STUDENT_NAME,
)
from bookish_pkg.paths import draft_path, handoff_path
from bookish_pkg.tui.suspend import suspend_curses
from bookish_pkg.utils import copy_to_clipboard


def _detect_project_path(handoff_content: str) -> str | None:
    """Detect an existing project directory mentioned in the handoff."""
    matches = re.findall(r"((?:~|/)(?:[a-zA-Z0-9_\-\.]+/)*[a-zA-Z0-9_\-\.]+)", handoff_content)
    for candidate in matches:
        clean = candidate.rstrip(",.:;'\"()[]{}")
        expanded = os.path.expanduser(clean)
        if expanded == PROJECT_ROOT or expanded.startswith(os.path.join(PROJECT_ROOT, "data")):
            continue
        if os.path.isdir(expanded):
            return os.path.abspath(expanded)
        if os.path.isfile(expanded):
            return os.path.dirname(os.path.abspath(expanded))
    return None


def _detect_route_from_handoff(handoff_content: str) -> str:
    """Resolve the target project route from the dedicated metadata line."""
    match = re.search(
        r"-\s*\*\*Ruta(?: del Proyecto)?(?:\s*/?\s*Workspace)?:\*\*\s*(.+)",
        handoff_content,
        re.IGNORECASE,
    )
    if match:
        raw_value = match.group(1).strip()
        clean_value = raw_value.strip("`\"'[]()").strip()
        if clean_value and not clean_value.startswith("<") and not clean_value.startswith("["):
            expanded = os.path.expanduser(clean_value)
            if os.path.isdir(expanded):
                return os.path.abspath(expanded)
            if os.path.isfile(expanded):
                return os.path.dirname(os.path.abspath(expanded))
            if clean_value.startswith("/") or clean_value.startswith("~"):
                try:
                    os.makedirs(expanded, exist_ok=True)
                except OSError:
                    pass
                return os.path.abspath(expanded)

    detected = _detect_project_path(handoff_content)
    if detected:
        return detected
    return PROJECT_ROOT


def create_handoff_file(item) -> tuple[str, str]:
    """Build the handoff markdown file for an assignment."""
    title = item.get("title", "Sin Título")
    course_code = item.get("course_code", "")
    due_date = item.get("due_date", "Sin fecha límite")
    description = item.get("description", "")
    student_name = item.get("student_name", STUDENT_NAME)
    student_enrolment = (
        item.get("student_enrolment")
        or item.get("student_enrrolment")
        or STUDENT_ENROLMENT
    )
    additional_info = item.get("additional_info", "")

    output_draft = draft_path(item)
    handoff_path_value = handoff_path(item)

    format_rules = ""
    if os.path.exists(CONVERTER_FORMAT_FILE):
        with open(CONVERTER_FORMAT_FILE, "r", encoding="utf-8") as handle:
            format_rules = handle.read()

    additional_section = ""
    if additional_info:
        additional_section = (
            "## Contexto / Instrucciones Adicionales del Estudiante\n\n"
            f"{additional_info}\n\n---\n\n"
        )

    images_section = ""
    attached_images = item.get("attached_images", [])
    if attached_images:
        images_section = "## Esquemas y Diagramas Extraídos\n\n"
        for image in attached_images:
            images_section += f"- `{os.path.abspath(image)}`\n"
        images_section += "\n---\n\n"

    handoff_content = (
        "# Contexto de Asignación — Handoff para Agente IA\n\n"
        "> [!TIP]\n"
        "> **INSTRUCCIONES DE AGENT HANDOFF (OPENCODE / TMUX)**:\n"
        "> 1. En la línea `- **Ruta del Proyecto:**` (abajo en Metadatos), escribe la ruta del proyecto\n"
        ">    donde deseas que se abra OpenCode (ej: `/home/thegxnster/py/miniProjects/ruleta`).\n"
        ">    Si la dejas vacía, se abrirá en la carpeta de este repositorio.\n"
        "> 2. Modifica o agrega las instrucciones necesarias en este archivo.\n"
        "> 3. Al guardar y cerrar con `:x` o `:wq`:\n"
        ">    - Todo este archivo se COPIARÁ A TU PORTAPAPELES automáticamente.\n"
        ">    - Se abrirá un nuevo pane de tmux en la ruta especificada ejecutando OpenCode.\n"
        ">    - Solo tendrás que pegar el contenido con Ctrl+V y empezar a programar.\n\n"
        "---\n\n"
        "## Metadatos & Configuración\n"
        f"- **Asignatura:** {course_code}\n"
        f"- **Tarea:** {title}\n"
        f"- **Estudiante:** {student_name}\n"
        f"- **Matrícula:** {student_enrolment}\n"
        f"- **Fecha Límite:** {due_date}\n"
        "- **Ruta del Proyecto:** \n\n"
        "---\n\n"
        "## Instrucciones de Moodle\n\n"
        f"{description}\n\n"
        "---\n\n"
        f"{images_section}"
        f"{additional_section}"
        "## Instrucciones para el Agente\n\n"
        "[Escribe o modifica aquí lo que quieres que haga el agente.]\n\n"
        "---\n\n"
        "## Reglas de Formato (CONVERTER_FORMAT.md - Solo si la entrega es un documento PDF)\n\n"
        f"{format_rules}\n"
    )

    os.makedirs(os.path.dirname(handoff_path_value), exist_ok=True)
    atomic_write_text(handoff_path_value, handoff_content)

    return handoff_path_value, output_draft


def handle_agent_handoff(stdscr, handoff_path_value: str, output_draft: str, title: str) -> None:
    """Open the handoff in an editor, copy it and launch OpenCode."""
    with suspend_curses(stdscr):
        editor = "nvim" if shutil.which("nvim") else (
            os.environ.get("EDITOR") or os.environ.get("VISUAL") or "vim"
        )
        print(f"\n{'=' * 60}")
        print(f"  Tarea: {title}")
        print("  Abriendo contexto en nvim para edición...")
        print("  NOTA: Especifica la ruta en la línea:")
        print("        - **Ruta del Proyecto:** /tu/ruta/aqui")
        print("  Al salir (:x / :wq), el handoff se copiará a tu portapapeles")
        print("  y se abrirá OpenCode en un nuevo pane de tmux.")
        print(f"{'=' * 60}\n")

        try:
            subprocess.run([editor, handoff_path_value])
        except FileNotFoundError:
            fallback = os.environ.get("EDITOR") or os.environ.get("VISUAL") or "vim"
            subprocess.run([fallback, handoff_path_value])

        content = ""
        if os.path.exists(handoff_path_value):
            with open(handoff_path_value, "r", encoding="utf-8") as handle:
                content = handle.read()

        copied = copy_to_clipboard(content)
        target_route = _detect_route_from_handoff(content)
        opencode_bin = shutil.which("opencode") or "opencode"
        is_in_tmux = bool(os.environ.get("TMUX"))

        print(f"\n{'=' * 60}")
        print(f"  Tarea: {title}")
        print(f"  Ruta detectada: {target_route}")
        if copied:
            print("  ✓ Handoff copiado exitosamente al portapapeles!")
        else:
            print("  ! Aviso: No se detectó herramienta de portapapeles (clip.exe/xclip).")

        if is_in_tmux:
            split_cmd = ["tmux", "split-window", "-c", target_route, f"{opencode_bin}; exec bash"]
            split_result = subprocess.run(split_cmd)
            if split_result.returncode == 0:
                print("  ✓ OpenCode abierto en nuevo pane de tmux en:")
                print(f"    {target_route}")
                print("  → Pega el portapapeles (Ctrl+V) en OpenCode y maneja la sesión.")
            else:
                print("  ! Error abriendo pane en tmux. Abriendo en proceso actual...")
                subprocess.run([opencode_bin], cwd=target_route)
        elif shutil.which("tmux"):
            safe_title = re.sub(r"[^\w\-]+", "_", title).strip("_") or "tarea"
            session_name = f"opencode_{safe_title}"
            subprocess.run(
                [
                    "tmux",
                    "new-session",
                    "-d",
                    "-s",
                    session_name,
                    "-c",
                    target_route,
                    f"{opencode_bin}; exec bash",
                ]
            )
            print(f"  ✓ OpenCode iniciado en sesión tmux: {session_name}")
            print(f"  → Conéctate con: tmux attach -t {session_name}")
        else:
            print(f"  (No estás en tmux) Abriendo OpenCode en {target_route}...")
            try:
                subprocess.run([opencode_bin], cwd=target_route)
            except Exception as exc:
                print(f"  Error ejecutando opencode: {exc}")

        print(f"{'=' * 60}\n")
        try:
            input("Presiona Enter para continuar en Bookish...")
        except (EOFError, KeyboardInterrupt):
            pass


# Backwards compatibility alias
launch_agent = handle_agent_handoff
