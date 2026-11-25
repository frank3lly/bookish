"""
Centralized curses theme for Bookish.

The palette mirrors OpenCode's dark, blue-accented look: black surfaces, blue
primary accents, white text and muted grays. All color-pair numbers live here
so screens never depend on magic integers.
"""

from __future__ import annotations

import curses


class Theme:
    """Semantic color registry with a graceful monochrome fallback."""

    _PALETTE = {
        "primary": (curses.COLOR_BLUE, curses.COLOR_BLACK),
        "primary_bold": (curses.COLOR_BLUE, curses.COLOR_BLACK),
        "text": (curses.COLOR_WHITE, curses.COLOR_BLACK),
        "muted": (curses.COLOR_WHITE, curses.COLOR_BLACK),
        "success": (curses.COLOR_GREEN, curses.COLOR_BLACK),
        "warning": (curses.COLOR_YELLOW, curses.COLOR_BLACK),
        "danger": (curses.COLOR_RED, curses.COLOR_BLACK),
        "border": (curses.COLOR_BLUE, curses.COLOR_BLACK),
        "highlight": (curses.COLOR_BLACK, curses.COLOR_BLUE),
        "highlight_bold": (curses.COLOR_BLACK, curses.COLOR_BLUE),
        "surface": (curses.COLOR_WHITE, curses.COLOR_BLACK),
        "accent": (curses.COLOR_CYAN, curses.COLOR_BLACK),
        "secondary": (curses.COLOR_MAGENTA, curses.COLOR_BLACK),
        "bg": (curses.COLOR_WHITE, curses.COLOR_BLACK),
    }

    def __init__(self) -> None:
        self.colors: dict[str, int] = {}
        self.monochrome = False
        self.initialized = False

    def init(self) -> None:
        """Initialize curses colors. Safe to call once per screen setup."""
        if self.initialized:
            return
        self.initialized = True

        try:
            curses.start_color()
            curses.use_default_colors()
            self.monochrome = not curses.has_colors()
        except Exception:
            self.monochrome = True

        if self.monochrome:
            self._init_monochrome()
            return

        for index, (name, (foreground, background)) in enumerate(
            self._PALETTE.items(), start=1
        ):
            try:
                curses.init_pair(index, foreground, background)
                self.colors[name] = curses.color_pair(index)
            except Exception:
                self.colors[name] = 0

        self.colors["primary_bold"] = self.colors.get("primary", 0) | curses.A_BOLD
        self.colors["highlight_bold"] = self.colors.get("highlight", 0) | curses.A_BOLD
        self.colors["muted"] = self.colors.get("muted", 0) | curses.A_DIM
        self.colors["border"] = self.colors.get("border", 0) | curses.A_DIM

    def _init_monochrome(self) -> None:
        base = curses.A_NORMAL
        self.colors = {name: base for name in self._PALETTE}
        self.colors["primary_bold"] = curses.A_BOLD
        self.colors["muted"] = curses.A_DIM
        self.colors["border"] = curses.A_DIM
        self.colors["highlight"] = curses.A_REVERSE
        self.colors["highlight_bold"] = curses.A_REVERSE | curses.A_BOLD
        self.colors["surface"] = base
        self.colors["success"] = curses.A_BOLD
        self.colors["warning"] = curses.A_BOLD
        self.colors["danger"] = curses.A_BOLD
        self.colors["accent"] = curses.A_BOLD

    def get(self, name: str, default: int = 0) -> int:
        return self.colors.get(name, default)
