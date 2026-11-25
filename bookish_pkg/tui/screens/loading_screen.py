"""Animated modal used while a slow background task runs."""

from __future__ import annotations

import logging
import threading
import time

from bookish_pkg.tui.app import Screen
from bookish_pkg.tui.brand import (
    BANNER_HEIGHT,
    BANNER_WIDTH,
    PIXEL_LOGO_HEIGHT,
    PIXEL_LOGO_WIDTH,
    draw_large_logo,
    draw_pixel_logo,
)
from bookish_pkg.tui.utils import fill_rect, safe_addstr, truncate
from bookish_pkg.tui.widgets import Panel, Rect

log = logging.getLogger(__name__)


class LoadingScreen(Screen):
    """Runs ``task`` in a thread while showing logo + progress bar."""

    name = "loading"
    input_timeout_ms = 100

    def __init__(
        self,
        app,
        title: str = "Generando borrador",
        message: str = "La IA está redactando el borrador...",
        task=None,
        on_finished=None,
        **kwargs,
    ) -> None:
        super().__init__(app, **kwargs)
        self.title = title
        self.message = message
        self.task = task
        self.on_finished = on_finished
        self.result = None
        self.error: Exception | None = None
        self.done = False
        self.finished_at = 0.0
        self._delivered = False
        self.started_at = time.monotonic()
        self._thread = threading.Thread(target=self._run_task, daemon=True)
        self._thread.start()

    def _run_task(self) -> None:
        try:
            if self.task is not None:
                self.result = self.task()
        except Exception as exc:  # pragma: no cover - defensive
            self.error = exc
            log.exception("Background loading task failed")
        finally:
            self.done = True
            self.finished_at = time.monotonic()

    def on_tick(self) -> None:
        if not self.done or self._delivered:
            return
        delay = 0.8 if self.error is not None else 0.2
        if time.monotonic() - self.finished_at < delay:
            return

        self._delivered = True
        self.app.pop()
        if self.on_finished is not None:
            self.on_finished(self.result, self.error)

    @property
    def progress(self) -> int:
        if self.done:
            return 100
        elapsed = max(0.0, time.monotonic() - self.started_at)
        return min(95, int(elapsed / 30.0 * 95))

    def render(self, stdscr, theme) -> None:
        height, width = stdscr.getmaxyx()
        fill_rect(stdscr, 0, 0, height, width, theme.get("surface"))

        panel_w = min(max(40, width - 4), 70)
        panel_h = min(max(10, height - 4), 18)
        x = max(0, (width - panel_w) // 2)
        y = max(0, (height - panel_h) // 2)

        Panel(Rect(x, y, panel_w, panel_h), title=self.title).draw(stdscr, theme)

        if panel_w >= BANNER_WIDTH + 4 and panel_h >= BANNER_HEIGHT + 8:
            logo_y = y + 2
            logo_x = x + (panel_w - BANNER_WIDTH) // 2
            draw_large_logo(stdscr, logo_y, logo_x, theme)
            content_y = logo_y + BANNER_HEIGHT + 1
        else:
            logo_y = y + 2
            logo_x = x + max(0, (panel_w - PIXEL_LOGO_WIDTH) // 2)
            draw_pixel_logo(stdscr, logo_y, logo_x, theme)
            content_y = logo_y + PIXEL_LOGO_HEIGHT + 1

        inner_x = x + 2
        inner_w = max(1, panel_w - 4)
        safe_addstr(
            stdscr,
            content_y,
            inner_x,
            truncate(self.message, inner_w),
            theme.get("text"),
        )

        bar_y = content_y + 2
        bar_w = max(10, panel_w - 10)
        filled = int(bar_w * self.progress / 100)
        bar = "█" * filled + "░" * (bar_w - filled)
        bar_x = x + max(0, (panel_w - bar_w) // 2)
        safe_addstr(stdscr, bar_y, bar_x, bar, theme.get("primary_bold"))

        elapsed = max(0.0, time.monotonic() - self.started_at)
        status = f"{self.progress}%  ·  {elapsed:.0f}s"
        if self.done and self.error is not None:
            status = "Error — cerrando..."
            status_attr = theme.get("danger")
        elif self.done:
            status = "100% — listo"
            status_attr = theme.get("success")
        else:
            status_attr = theme.get("muted")
        safe_addstr(
            stdscr,
            bar_y + 1,
            x + max(0, (panel_w - len(status)) // 2),
            status,
            status_attr,
        )

        hint = "Espera un momento, no cierres la terminal."
        safe_addstr(
            stdscr,
            y + panel_h - 2,
            x + max(0, (panel_w - len(hint)) // 2),
            truncate(hint, inner_w),
            theme.get("muted"),
        )

    def handle_input(self, ch: int) -> None:
        # Ignore keys while the background task owns the operation.
        return
