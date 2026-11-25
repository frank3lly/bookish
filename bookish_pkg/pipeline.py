"""Bookish startup flow and splash screen.

The interactive assignment workflow lives in :mod:`bookish_pkg.tui`; this
module only handles startup concerns: environment checks, Moodle sync, cache
loading and handing control to the calendar screen.
"""

from __future__ import annotations

import logging
import os
import sys
import time
import warnings
from contextlib import contextmanager

# Suppress external library deprecation and runtime warnings that corrupt curses TUI
warnings.filterwarnings("ignore")

from bookish_pkg.capabilities import check_capabilities
from bookish_pkg.config import (
    ASSIGNMENTS_FILE,
    ATTACHMENTS_DIR,
    ATTACHMENTS_MEDIA_DIR,
    DRAFTS_DIR,
    HANDOFF_DIR,
    LOGS_DIR,
    PDFS_DIR,
    PRESENTATIONS_DIR,
    PROJECT_ROOT,
    STATE_FILE,
)
from bookish_pkg.handoff import (
    create_handoff_file,
    handle_agent_handoff,
    launch_agent,
)
from bookish_pkg.logging_config import setup_logging
from bookish_pkg.models import CacheCorruptedError
from bookish_pkg.scraper import login_and_save_session, load_session_and_scrape
from bookish_pkg.serializers import load_assignments
from bookish_pkg.tui.app import App
from bookish_pkg.tui.brand import BOOKISH_BANNER
from bookish_pkg.tui.screens import (
    AssignmentDetailScreen,
    CalendarScreen,
    CompletionScreen,
    LoadingScreen,
    UploadScreen,
)
from bookish_pkg.tui.theme import Theme

log = logging.getLogger(__name__)


class BookishLogger:
    """Splash/progress renderer used only during startup.

    Once the screen router takes over, ``headless`` is set to ``True`` so log
    calls no longer paint over the active screen.
    """

    def __init__(self, stdscr):
        self.stdscr = stdscr
        self.logs = []
        self.had_error = False
        self.show_splash = True
        self.progress_percent = 0
        self.progress_message = "Iniciando Bookish..."
        self.error_message = ""
        self.headless = False
        self.theme = Theme()
        self.theme.init()

    def set_progress(self, percent: int, message: str):
        self.progress_percent = max(0, min(100, percent))
        self.progress_message = message
        self.log(f"{percent}% - {message}", category="step")

    def log(self, message, category="info"):
        if category == "warning":
            category = "warn"
        timestamp = time.strftime("%H:%M:%S")
        self.logs.append((timestamp, message, category))
        # Keep the in-memory buffer bounded during long sessions.
        if len(self.logs) > 2000:
            self.logs = self.logs[-1000:]

        if category == "error":
            log.error(message)
        elif category == "warn":
            log.warning(message)
        else:
            log.info("[%s] %s", category.upper(), message)

        if self.headless:
            return

        # Warnings are useful in the log file but must not paint over the
        # splash screen. Errors get a clean, centered line while the splash
        # remains visible.
        if category == "warn":
            return
        if category == "error":
            self.had_error = True
            self.error_message = message
        self.render_splash()

    def render_splash(self):
        import curses

        self.stdscr.erase()
        height, width = self.stdscr.getmaxyx()
        if height < 10 or width < 40:
            self.stdscr.addstr(0, 0, "Bookish - Cargando...", curses.A_BOLD)
            self.stdscr.refresh()
            return

        banner_w = len(BOOKISH_BANNER[0])
        banner_h = len(BOOKISH_BANNER)
        total_content_h = banner_h + 6
        start_y = max(1, (height - total_content_h) // 2)

        blue_attr = self.theme.get("primary_bold")
        if width >= banner_w + 2:
            start_x = (width - banner_w) // 2
            for idx, line in enumerate(BOOKISH_BANNER):
                y = start_y + idx
                if y < height - 5:
                    self.stdscr.attron(blue_attr)
                    self.stdscr.addstr(y, start_x, line)
                    self.stdscr.attroff(blue_attr)
            sub_y = start_y + banner_h + 1
        else:
            compact = "== BOOKISH =="
            self.stdscr.attron(blue_attr)
            self.stdscr.addstr(start_y, max(0, (width - len(compact)) // 2), compact)
            self.stdscr.attroff(blue_attr)
            sub_y = start_y + 2

        subtitle = "continuous improvement, every day."
        if sub_y < height - 4:
            sub_attr = self.theme.get("accent") | curses.A_DIM
            sub_x = max(0, (width - len(subtitle)) // 2)
            self.stdscr.attron(sub_attr)
            self.stdscr.addstr(sub_y, sub_x, subtitle)
            self.stdscr.attroff(sub_attr)

        bar_y = sub_y + 3
        if bar_y < height - 1:
            bar_width = min(36, max(12, width - 20))
            filled = int((self.progress_percent / 100) * bar_width)
            empty = bar_width - filled
            bar_str = f"[{'█' * filled}{'░' * empty}] {self.progress_percent}%"
            bar_x = max(0, (width - len(bar_str)) // 2)

            self.stdscr.attron(blue_attr)
            self.stdscr.addstr(bar_y, bar_x, bar_str)
            self.stdscr.attroff(blue_attr)

            msg_y = bar_y + 1
            if msg_y < height:
                msg_text = self.progress_message[: width - 4]
                msg_x = max(0, (width - len(msg_text)) // 2)
                self.stdscr.addstr(msg_y, msg_x, msg_text, curses.A_DIM)

        if self.error_message and height >= 3:
            error_text = "⚠ " + self.error_message
            error_text = error_text[: width - 4]
            error_x = max(0, (width - len(error_text)) // 2)
            try:
                self.stdscr.addstr(
                    height - 2,
                    error_x,
                    error_text,
                    self.theme.get("danger"),
                )
            except Exception:
                pass

        self.stdscr.refresh()

    def render(self):
        import curses

        self.stdscr.erase()
        height, width = self.stdscr.getmaxyx()
        if height < 10 or width < 40:
            self.stdscr.addstr(0, 0, "Terminal demasiado pequeña.", curses.A_REVERSE)
            self.stdscr.refresh()
            return
        header = " Bookish TUI"
        header_attr = self.theme.get("primary_bold")
        self.stdscr.attron(header_attr)
        self.stdscr.addstr(0, 0, header + " " * max(0, width - len(header) - 1))
        self.stdscr.attroff(header_attr)
        self.stdscr.addstr(2, 2, "Registro de Ejecución en Tiempo Real:", curses.A_BOLD)
        self.stdscr.addstr(3, 2, "─" * max(10, width - 4))
        max_visible_logs = max(1, height - 7)
        visible_logs = self.logs[-max_visible_logs:]
        for idx, (t, msg, cat) in enumerate(visible_logs):
            y = 4 + idx
            if y >= height - 2:
                break
            color_pair = self.theme.get("accent")
            prefix = "[INFO]"
            if cat == "success":
                color_pair = self.theme.get("success")
                prefix = "[  OK  ]"
            elif cat == "warn":
                color_pair = self.theme.get("warning")
                prefix = "[ WARN ]"
            elif cat == "error":
                color_pair = self.theme.get("danger")
                prefix = "[ERROR ]"
            elif cat == "step":
                color_pair = self.theme.get("primary_bold")
                prefix = "[PASO ]"
            self.stdscr.attron(color_pair)
            self.stdscr.addstr(y, 2, f"{t} {prefix} ")
            self.stdscr.attroff(color_pair)
            max_text_w = max(10, width - 20)
            self.stdscr.addstr(y, 18, msg[:max_text_w])
        footer_y = height - 1
        self.stdscr.addstr(
            footer_y,
            2,
            "Procesando tareas universitarias... Espere por favor.",
            self.theme.get("muted"),
        )
        self.stdscr.refresh()


@contextmanager
def _quiet_console():
    """Keep stray library prints/logs from corrupting the curses splash."""
    sink = open(os.devnull, "w", encoding="utf-8")
    old_stdout, old_stderr = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = sink, sink
    try:
        yield
    finally:
        sys.stdout, sys.stderr = old_stdout, old_stderr
        try:
            sink.close()
        except OSError:
            pass


def ensure_directories() -> None:
    for directory in (
        os.path.join(PROJECT_ROOT, "data"),
        DRAFTS_DIR,
        PDFS_DIR,
        PRESENTATIONS_DIR,
        HANDOFF_DIR,
        LOGS_DIR,
        ATTACHMENTS_DIR,
        ATTACHMENTS_MEDIA_DIR,
    ):
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError as exc:
            log.warning("Could not create directory '%s': %s", directory, exc)


def _log_capabilities(logger: BookishLogger) -> None:
    try:
        capabilities = check_capabilities()
    except Exception as exc:  # pragma: no cover - defensive
        log.debug("Capability check failed: %s", exc)
        return

    for capability in capabilities:
        if capability.available:
            continue
        suffix = " (requerido)" if capability.required else ""
        logger.log(
            f"Capacidad no disponible: {capability.name}{suffix} — "
            f"{capability.detail}",
            "warn",
        )


def _pending_assignments(assignments):
    """Return assignments that are still actionable in the calendar."""
    return [
        assignment
        for assignment in assignments
        if not assignment.is_overdue() and not assignment.is_submitted
    ]


def _sync_from_moodle(logger: BookishLogger, force_refresh: bool) -> None:
    username = os.environ.get("BOOKISH_USERNAME")
    password = os.environ.get("BOOKISH_PASS")
    session_exists = os.path.exists(STATE_FILE) and os.path.getsize(STATE_FILE) > 0

    if not session_exists and username and password:
        logger.set_progress(25, f"Iniciando sesión en Moodle como {username}...")
        try:
            login_and_save_session(username, password)
            logger.set_progress(40, "Sesión de Moodle guardada exitosamente.")
        except Exception as exc:
            logger.log(f"Error al iniciar sesión en Moodle: {exc}", "error")
    elif session_exists:
        logger.set_progress(35, "Sesión de Moodle activa detectada.")
    else:
        logger.set_progress(35, "Omitiendo login automático.")

    sync_desc = (
        "Sincronización forzada completa..."
        if force_refresh
        else "Sincronizando tareas y calendario..."
    )
    logger.set_progress(50, sync_desc)
    try:
        total, reused, scraped = load_session_and_scrape(force_refresh=force_refresh)
        logger.set_progress(
            85,
            f"Scraping completado: {reused} en caché, {scraped} nuevas.",
        )
    except Exception as exc:
        if "expired" in str(exc).lower() and username and password:
            logger.set_progress(60, "Sesión expirada. Re-autenticando en Moodle...")
            try:
                login_and_save_session(username, password)
                total, reused, scraped = load_session_and_scrape(
                    force_refresh=force_refresh
                )
                logger.set_progress(
                    85,
                    f"Scraping completado tras login: {reused} en caché, "
                    f"{scraped} nuevas.",
                )
            except Exception as retry_err:
                logger.log(f"Error en re-autenticación: {retry_err}", "error")
        else:
            logger.log(f"Advertencia en scraping: {exc}", "warn")


def _load_cache_with_recovery(logger: BookishLogger, force_refresh: bool):
    """Load the cache, rebuilding it once if it is corrupted."""
    try:
        return load_assignments(ASSIGNMENTS_FILE), None
    except CacheCorruptedError as exc:
        logger.log(str(exc), "error")
        if not os.path.exists(STATE_FILE):
            return [], str(exc)

        logger.log("Reconstruyendo caché corrupta desde Moodle...", "warn")
        try:
            load_session_and_scrape(force_refresh=True)
            return load_assignments(ASSIGNMENTS_FILE), None
        except Exception as retry_err:
            logger.log(
                f"No se pudo reconstruir la caché: {retry_err}",
                "error",
            )
            return [], str(exc)


def run_bookish_pipeline(stdscr, force_refresh: bool = False):
    """Synchronize Moodle and open the calendar as the first screen."""
    setup_logging()
    with _quiet_console():
        ensure_directories()
        logger = BookishLogger(stdscr)
        logger.set_progress(10, "Iniciando pipeline de Bookish...")

        _log_capabilities(logger)
        _sync_from_moodle(logger, force_refresh)

        logger.set_progress(100, "Abriendo calendario académico...")

        assignments, cache_error = _load_cache_with_recovery(
            logger,
            force_refresh,
        )
        pending = _pending_assignments(assignments)
        logger.headless = True

    context = {
        "assignments": assignments,
        "pending": pending,
        "logger": logger,
        "force_refresh": force_refresh,
    }
    if cache_error:
        context["status"] = (cache_error, "error")

    app = App(stdscr, context)
    app.register("calendar", CalendarScreen)
    app.register("detail", AssignmentDetailScreen)
    app.register("upload", UploadScreen)
    app.register("completion", CompletionScreen)
    app.register("loading", LoadingScreen)
    app.push("calendar")
    app.run()


def main():
    force_refresh = False
    if len(sys.argv) > 1:
        arg = sys.argv[1].lower()
        if arg in ("--version", "-v"):
            try:
                from bookish_pkg import __version__

                print(f"bookish {__version__}")
            except ImportError:
                print("bookish (version unknown)")
            return
        elif arg in ("docs", "--docs", "cheat", "cheatsheet"):
            from bookish_pkg.docs import get_converter_cheatsheet

            print(get_converter_cheatsheet())
            return
        elif arg in ("--help", "-h"):
            print("Usage: bookish [options]")
            print("")
            print("Academic automation engine for UCE Moodle.")
            print("")
            print("Options:")
            print("  --refresh, -r, --sync  Force full re-scrape of all assignments from Moodle")
            print("  docs, --docs, cheat    Show converter formatting cheat sheet and exit")
            print("  --version, -v          Show version and exit")
            print("  --help, -h             Show this help and exit")
            print("")
            print("Environment variables:")
            print("  BOOKISH_USERNAME      Moodle username for auto-login")
            print("  BOOKISH_PASS          Moodle password for auto-login")
            print("  GEMINI_API_KEY        Google Gemini API key for draft generation")
            print("  BOOKISH_OUTPUT_DIR    Custom output directory")
            return
        elif arg in ("--refresh", "-r", "--sync"):
            force_refresh = True

    try:
        import curses

        curses.wrapper(
            lambda stdscr: run_bookish_pipeline(
                stdscr,
                force_refresh=force_refresh,
            )
        )
    except KeyboardInterrupt:
        print("\nEjecución cancelada por el usuario.", file=sys.stderr)
    except Exception as exc:
        print(f"\nError durante la ejecución: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
