"""Screen base class and application router."""

from __future__ import annotations

import curses
import logging
import traceback

from bookish_pkg.tui.theme import Theme
from bookish_pkg.tui.utils import draw_box, safe_addstr, truncate

log = logging.getLogger(__name__)


class Screen:
    """Base class for every Bookish screen.

    Subclasses implement ``render`` and ``handle_input``. Navigation is done
    through the :class:`App` instance (``self.app.push``, ``pop``, ``replace``).
    """

    name = "screen"
    # -1 blocks until a key is pressed. Animated screens use a positive
    # timeout so the loop can repaint while a background task runs.
    input_timeout_ms = -1

    def __init__(self, app: "App", **kwargs) -> None:
        self.app = app
        self.context = app.context
        self.kwargs = kwargs
        self.on_mount()

    def on_mount(self) -> None:
        pass

    def on_unmount(self) -> None:
        pass

    def on_resize(self, height: int, width: int) -> None:
        pass

    def on_tick(self) -> None:
        """Called before every frame; animated screens can override it."""

    def render(self, stdscr, theme: Theme) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def handle_input(self, ch: int) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class App:
    """Owns the curses loop, the screen stack and the shared context."""

    def __init__(self, stdscr, context: dict | None = None) -> None:
        self.stdscr = stdscr
        self.context = context if context is not None else {}
        self.context.setdefault("status", ("", "info"))
        self.context["stdscr"] = stdscr
        self.theme = Theme()
        self._registry: dict[str, type[Screen]] = {}
        self.stack: list[Screen] = []
        self.running = False

    # ------------------------------------------------------------------
    # Registration / navigation
    # ------------------------------------------------------------------
    def register(self, name: str, screen_cls: type[Screen]) -> None:
        self._registry[name] = screen_cls

    def push(self, name: str, **kwargs) -> Screen:
        screen_cls = self._registry[name]
        screen = screen_cls(self, **kwargs)
        self.stack.append(screen)
        return screen

    def pop(self) -> None:
        if not self.stack:
            self.running = False
            return
        screen = self.stack.pop()
        screen.on_unmount()
        if not self.stack:
            self.running = False

    def replace(self, name: str, **kwargs) -> Screen:
        if self.stack:
            self.stack.pop().on_unmount()
        return self.push(name, **kwargs)

    def pop_to(self, name: str) -> None:
        """Pop screens until the top screen has the requested name."""
        while len(self.stack) > 1 and self.stack[-1].name != name:
            self.stack.pop().on_unmount()
        if not self.stack:
            self.running = False

    def quit(self) -> None:
        while self.stack:
            self.stack.pop().on_unmount()
        self.running = False

    def set_status(self, message: str, category: str = "info") -> None:
        self.context["status"] = (message, category)

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def run(self) -> None:
        try:
            self.theme.init()
            try:
                curses.curs_set(0)
            except curses.error:
                pass
            try:
                self.stdscr.keypad(True)
            except curses.error:
                pass

            self.running = True
            while self.running and self.stack:
                try:
                    screen = self.stack[-1]
                    screen.on_tick()
                    if not self.running or not self.stack:
                        break
                    screen = self.stack[-1]

                    self.stdscr.erase()
                    screen.render(self.stdscr, self.theme)
                    self.stdscr.refresh()
                    try:
                        self.stdscr.timeout(screen.input_timeout_ms)
                    except Exception:
                        pass
                    ch = self.stdscr.getch()
                    if ch == -1:
                        continue
                    if ch == curses.KEY_RESIZE:
                        height, width = self.stdscr.getmaxyx()
                        screen.on_resize(height, width)
                        continue
                    screen.handle_input(ch)
                except KeyboardInterrupt:
                    self.running = False
                except Exception as exc:  # pragma: no cover - defensive
                    log.exception("Unhandled error in TUI")
                    self._show_error(exc)
                    self.running = False
        finally:
            try:
                curses.curs_set(1)
            except curses.error:
                pass

    def _show_error(self, exc: Exception) -> None:
        try:
            self.stdscr.erase()
            height, width = self.stdscr.getmaxyx()
            modal_h = min(14, max(7, height - 4))
            modal_w = min(90, max(40, width - 6))
            x = max(0, (width - modal_w) // 2)
            y = max(0, (height - modal_h) // 2)
            draw_box(
                self.stdscr,
                y,
                x,
                modal_h,
                modal_w,
                title="Error inesperado",
                theme=self.theme,
            )
            message = f"{type(exc).__name__}: {exc}"
            safe_addstr(
                self.stdscr,
                y + 2,
                x + 2,
                truncate(message, modal_w - 4),
                self.theme.get("danger"),
            )
            detail_lines = traceback.format_exc().splitlines()[-5:]
            for index, line in enumerate(detail_lines):
                if y + 4 + index >= y + modal_h - 2:
                    break
                safe_addstr(
                    self.stdscr,
                    y + 4 + index,
                    x + 2,
                    truncate(line, modal_w - 4),
                    self.theme.get("muted"),
                )
            safe_addstr(
                self.stdscr,
                y + modal_h - 2,
                x + 2,
                "Presiona cualquier tecla para salir.",
                self.theme.get("warning"),
            )
            self.stdscr.refresh()
            try:
                self.stdscr.timeout(-1)
            except Exception:
                pass
            self.stdscr.getch()
        except Exception:
            pass
