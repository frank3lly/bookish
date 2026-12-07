"""
Shared utility functions used across multiple Bookish modules.

Consolidates duplicated helpers (sanitize_filename, open_file_async,
cover page HTML builder, image inlining) into a single module.
"""

import html
import logging
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime

from bookish_pkg.config import PROJECT_ROOT

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Filename sanitization (was duplicated in scraper, generator, converter)
# ---------------------------------------------------------------------------

def sanitize_filename(name: str) -> str:
    """
    Clean a string for safe use as a filename.
    Strips special characters, replaces whitespace with underscores, lowercases.
    """
    clean = re.sub(r'[^\w\s-]', '', name)
    clean = re.sub(r'[-\s]+', '_', clean)
    return clean.strip().lower()


# ---------------------------------------------------------------------------
# File opener (was in converter.py only)
# ---------------------------------------------------------------------------

def open_file_async(file_path: str) -> None:
    """
    Open a file with the system default viewer (non-blocking).
    Tries wslview -> xdg-open -> open in order.
    """
    for cmd in ("wslview", "xdg-open", "open"):
        if not shutil.which(cmd):
            continue
        try:
            subprocess.Popen(
                [cmd, file_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except OSError as e:
            log.debug("Could not launch %s for %s: %s", cmd, file_path, e)
    log.debug("No file viewer found for %s", file_path)


def open_draft_in_editor(file_path: str) -> bool:
    """
    Opens the generated Markdown draft in Neovim (or $EDITOR / vim) for manual review.
    Loads floating documentation support via temporary Lua script if nvim is used.
    Pauses curses before opening, restores afterwards.
    Returns True if the editor exited with code 0 (:x or :wq).
    Returns False if aborted (:cq or error).
    """
    import tempfile
    from bookish_pkg.docs import generate_nvim_docs_script
    from bookish_pkg.tui.suspend import suspend_curses

    temp_lua_path = None
    editor = "nvim" if shutil.which("nvim") else (os.environ.get("EDITOR") or os.environ.get("VISUAL") or "vim")

    try:
        cmd = [editor]
        if os.path.basename(editor) == "nvim":
            try:
                with tempfile.NamedTemporaryFile(suffix=".lua", prefix="bookish_docs_", mode="w", delete=False, encoding="utf-8") as tf:
                    tf.write(generate_nvim_docs_script())
                    temp_lua_path = tf.name
                cmd.extend(["-c", f"luafile {temp_lua_path}"])
            except Exception as e:
                log.debug(f"Could not prepare Neovim docs script: {e}")

        cmd.append(file_path)
        with suspend_curses(None):
            proc = subprocess.run(cmd)
        return proc.returncode == 0
    except FileNotFoundError:
        editor = os.environ.get("EDITOR") or os.environ.get("VISUAL") or "vim"
        try:
            with suspend_curses(None):
                proc = subprocess.run([editor, file_path])
            return proc.returncode == 0
        except Exception as e:
            log.error(f"Error executing editor fallback '{editor}': {e}")
            return False
    except Exception as e:
        log.error(f"Error opening editor '{editor}': {e}")
        return False
    finally:
        if temp_lua_path and os.path.exists(temp_lua_path):
            try:
                os.remove(temp_lua_path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Cover page HTML builder (was duplicated in converter and pipeline)
# ---------------------------------------------------------------------------

def build_cover_page_html(
    course_code: str = "",
    title: str = "",
    student_name: str = "",
    student_enrolment: str = "",
    due_date: str = "",
) -> str:
    """
    Return the standard UCE cover-page HTML block used in drafts and presentations.
    """
    return (
        f'<div class="cover-page">\n'
        f'  <img src="logo.jpeg" alt="Universidad Central del Este" class="cover-logo" />\n'
        f'  <h2>Facultad de Ciencias e Ingenierías</h2>\n'
        f'  <h3>Escuela de Ingeniería de Software</h3>\n\n'
        f'  <p><strong>Asignatura:</strong> {html.escape(course_code)}</p>\n'
        f'  <p><strong>Asignación:</strong> {html.escape(title)}</p>\n'
        f'  <p><strong>Estudiante:</strong> {html.escape(student_name)}</p>\n'
        f'  <p><strong>Matrícula:</strong> {html.escape(student_enrolment)}</p>\n'
        f'  <p><strong>Fecha Límite:</strong> {html.escape(due_date)}</p>\n'
        f'</div>\n'
    )


# ---------------------------------------------------------------------------
# Image inlining for HTML (was in converter.py)
# ---------------------------------------------------------------------------

# Cache for base64-encoded images to avoid re-reading the same file
_image_cache: dict[str, str] = {}


def normalize_image_path(src: str) -> str:
    """
    Normalizes an image path:
    - Strips surrounding single or double quotes.
    - Replaces backslashes with forward slashes.
    - Translates Windows drive letter paths (e.g. C:\\... or C:/...) to /mnt/<drive>/... if on Linux/WSL.
    """
    if not src or src.startswith(("data:", "http://", "https://")):
        return src

    src = src.strip().strip("'\"")
    src = src.replace("\\", "/")

    # Check for Windows drive letter like C:/ or D:/
    m = re.match(r"^([a-zA-Z]):/(.*)", src)
    if m:
        drive_letter = m.group(1).lower()
        rest = m.group(2)
        wsl_mount = f"/mnt/{drive_letter}"
        if os.path.exists(wsl_mount) or sys.platform.startswith("linux"):
            src = f"{wsl_mount}/{rest}"

    return src


def image_data_uri(src: str, base_dir: str | None = None) -> str:
    """
    Resolve an image path and return a base64 data URI.
    Checks: base_dir -> CWD -> data/images/ -> logo.jpeg special case.
    Results are cached in-memory to avoid redundant disk reads.
    """
    if not src or src.startswith(("data:", "http://", "https://")):
        return src

    src = normalize_image_path(src)

    resolved = None

    # Special case: logo.jpeg -> institutional logo
    if src == "logo.jpeg":
        resolved = os.path.join(PROJECT_ROOT, "data", "images", "Universidad_Central_del_Este.jpeg")
    else:
        # Candidate 1: relative to base_dir
        if base_dir:
            cand = os.path.abspath(os.path.join(base_dir, src))
            if os.path.exists(cand):
                resolved = cand
        # Candidate 2: direct / CWD-relative
        if not resolved and os.path.exists(src):
            resolved = os.path.abspath(src)
        # Candidate 3: data/images/
        if not resolved:
            cand = os.path.join(PROJECT_ROOT, "data", "images", src)
            if os.path.exists(cand):
                resolved = cand

    if not resolved or not os.path.exists(resolved):
        log.warning("Image not found: '%s'", src)
        return src

    try:
        stat = os.stat(resolved)
        cache_key = f"{resolved}::{stat.st_mtime_ns}::{stat.st_size}"
    except OSError:
        cache_key = f"{resolved}::unknown"
    if cache_key in _image_cache:
        return _image_cache[cache_key]

    import base64

    ext = os.path.splitext(resolved)[1].lower()
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".svg": "image/svg+xml",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
    }
    mime = mime_map.get(ext, "image/png")

    try:
        with open(resolved, "rb") as img_file:
            b64_str = base64.b64encode(img_file.read()).decode("utf-8")
        uri = f"data:{mime};base64,{b64_str}"
        if len(_image_cache) > 200:
            _image_cache.clear()
        _image_cache[cache_key] = uri
        return uri
    except OSError as e:
        log.warning("Could not encode image '%s': %s", resolved, e)
        return src


def inline_images(html: str, base_dir: str | None = None) -> str:
    """Replace every src='...' in HTML with its base64 data URI."""
    def _replace(match):
        return f'src="{image_data_uri(match.group(1), base_dir=base_dir)}"'
    return re.sub(r"""src=["']([^"']+)["']""", _replace, html)


# ---------------------------------------------------------------------------
# Clipboard helper (WSL clip.exe, Linux xclip / xsel / wl-copy)
# ---------------------------------------------------------------------------

def copy_to_clipboard(text: str) -> bool:
    """
    Copies text to system clipboard.
    Works across WSL (clip.exe), X11 (xclip / xsel), and Wayland (wl-copy).
    Returns True if copied to at least one clipboard.
    """
    copied = False

    # 1. WSL clip.exe (copies to Windows host clipboard)
    if shutil.which("clip.exe"):
        try:
            subprocess.run(
                ["clip.exe"],
                input=text.encode("utf-16le"),
                check=True,
                stderr=subprocess.DEVNULL,
            )
            copied = True
        except Exception as e:
            log.debug("clip.exe failed: %s", e)

    # 2. Linux X11 xclip
    if shutil.which("xclip"):
        try:
            subprocess.run(
                ["xclip", "-selection", "clipboard"],
                input=text.encode("utf-8"),
                check=True,
                stderr=subprocess.DEVNULL,
            )
            copied = True
        except Exception as e:
            log.debug("xclip failed: %s", e)

    # 3. Linux X11 xsel
    if shutil.which("xsel"):
        try:
            subprocess.run(
                ["xsel", "--clipboard", "--input"],
                input=text.encode("utf-8"),
                check=True,
                stderr=subprocess.DEVNULL,
            )
            copied = True
        except Exception as e:
            log.debug("xsel failed: %s", e)

    # 4. Wayland wl-copy
    if shutil.which("wl-copy"):
        try:
            subprocess.run(
                ["wl-copy"],
                input=text.encode("utf-8"),
                check=True,
                stderr=subprocess.DEVNULL,
            )
            copied = True
        except Exception as e:
            log.debug("wl-copy failed: %s", e)

    return copied


# ---------------------------------------------------------------------------
# Moodle Due Date Parsing & Overdue Checking
# ---------------------------------------------------------------------------

SPANISH_MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
    "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12
}


def parse_moodle_due_date(date_str: str) -> datetime | None:
    """
    Parses Spanish or English Moodle deadline strings into a datetime object.
    Supports 24h and 12h (am/pm) time formats.
    Examples:
      - 'viernes, 16 de octubre de 2026, 12:00'
      - 'martes, 20 de octubre de 2026, 14:00'
      - '16 October 2026, 12:00'
      - 'October 16, 2026, 11:59 PM'
    Returns None if date cannot be parsed or if no due date is set.
    """
    if not date_str or "sin fecha" in date_str.lower():
        return None

    # Spanish pattern: 'viernes, 16 de octubre de 2026, 12:00 [pm/am]'
    m = re.search(
        r'(\d{1,2})\s+de\s+([a-zA-ZáéíóúÁÉÍÓÚñÑ]+)(?:\s+de\s+(\d{4}))?(?:[,\s]+(\d{1,2}):(\d{2})(?:\s*([ap]\.?\s*m\.?))?)?',
        date_str,
        re.IGNORECASE
    )
    if m:
        day = int(m.group(1))
        month_name = m.group(2).lower()
        year = int(m.group(3)) if m.group(3) else datetime.now().year
        hour = int(m.group(4)) if m.group(4) is not None else 23
        minute = int(m.group(5)) if m.group(5) is not None else 59
        ampm = m.group(6)
        if ampm:
            ampm_clean = ampm.lower().replace(".", "").strip()
            if ampm_clean == "pm" and hour < 12:
                hour += 12
            elif ampm_clean == "am" and hour == 12:
                hour = 0
        month = SPANISH_MONTHS.get(month_name)
        if month:
            try:
                return datetime(year, month, day, hour, minute)
            except ValueError:
                pass

    # English pattern 1: '16 October 2026, 12:00 [pm/am]'
    m2 = re.search(
        r'(\d{1,2})\s+([a-zA-Z]+)\s+(\d{4})(?:[,\s]+(\d{1,2}):(\d{2})(?:\s*([ap]\.?\s*m\.?))?)?',
        date_str,
        re.IGNORECASE
    )
    if m2:
        day = int(m2.group(1))
        month_name = m2.group(2).lower()
        year = int(m2.group(3))
        hour = int(m2.group(4)) if m2.group(4) is not None else 23
        minute = int(m2.group(5)) if m2.group(5) is not None else 59
        ampm = m2.group(6)
        if ampm:
            ampm_clean = ampm.lower().replace(".", "").strip()
            if ampm_clean == "pm" and hour < 12:
                hour += 12
            elif ampm_clean == "am" and hour == 12:
                hour = 0
        month = SPANISH_MONTHS.get(month_name)
        if month:
            try:
                return datetime(year, month, day, hour, minute)
            except ValueError:
                pass

    # English pattern 2: 'October 16, 2026, 12:00 [pm/am]'
    m3 = re.search(
        r'([a-zA-Z]+)\s+(\d{1,2}),?\s+(\d{4})(?:[,\s]+(\d{1,2}):(\d{2})(?:\s*([ap]\.?\s*m\.?))?)?',
        date_str,
        re.IGNORECASE
    )
    if m3:
        month_name = m3.group(1).lower()
        day = int(m3.group(2))
        year = int(m3.group(3))
        hour = int(m3.group(4)) if m3.group(4) is not None else 23
        minute = int(m3.group(5)) if m3.group(5) is not None else 59
        ampm = m3.group(6)
        if ampm:
            ampm_clean = ampm.lower().replace(".", "").strip()
            if ampm_clean == "pm" and hour < 12:
                hour += 12
            elif ampm_clean == "am" and hour == 12:
                hour = 0
        month = SPANISH_MONTHS.get(month_name)
        if month:
            try:
                return datetime(year, month, day, hour, minute)
            except ValueError:
                pass

    # Optional fallback for formats not covered above. Guarded so arbitrary
    # text without a year is not misparsed as a date.
    if re.search(r"\d{4}", date_str):
        try:
            from dateutil import parser as dateutil_parser

            parsed = dateutil_parser.parse(date_str, dayfirst=True, fuzzy=True)
            if not re.search(r"\d{1,2}:\d{2}", date_str):
                parsed = parsed.replace(hour=23, minute=59)
            return parsed
        except Exception:
            pass

    return None


def is_assignment_overdue(date_str: str, now: datetime | None = None) -> bool:
    """
    Determines whether an assignment's deadline has passed.
    Returns True if the due date is strictly in the past, False otherwise.
    """
    dt = parse_moodle_due_date(date_str)
    if not dt:
        return False
    if now is None:
        now = datetime.now()
    return dt < now


