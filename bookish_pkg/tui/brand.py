"""Compact pixel-style Bookish wordmark used across screens."""

from __future__ import annotations

from bookish_pkg.tui.utils import safe_addstr

PIXEL_LOGO = [
    "█▀▄ █▀█ █▀█ █▄▀ █ ▄▀  █ █",
    "█▄▀ █▄█ █▄█ █ █ █ ▀▄█ █▀█",
]

PIXEL_LOGO_WIDTH = max(len(line) for line in PIXEL_LOGO)
PIXEL_LOGO_HEIGHT = len(PIXEL_LOGO)

BOOKISH_BANNER = [
    "██████╗  ██████╗  ██████╗ ██╗  ██╗██╗███████╗██╗  ██╗",
    "██╔══██╗██╔═══██╗██╔═══██╗██║ ██╔╝██║██╔════╝██║  ██║",
    "██████╔╝██║   ██║██║   ██║█████╔╝ ██║███████╗███████║",
    "██╔══██╗██║   ██║██║   ██║██╔═██╗ ██║╚════██║██╔══██║",
    "██████╔╝╚██████╔╝╚██████╔╝██║  ██╗██║███████║██║  ██║",
    "╚═════╝  ╚═════╝  ╚═════╝ ╚═╝  ╚═╝╚═╝╚══════╝╚═╝  ╚═╝",
]

BANNER_WIDTH = len(BOOKISH_BANNER[0])
BANNER_HEIGHT = len(BOOKISH_BANNER)


def draw_pixel_logo(stdscr, y: int, x: int, theme, style: str = "primary_bold") -> int:
    """Draw the compact wordmark and return its width in cells."""
    attr = theme.get(style)
    for row, line in enumerate(PIXEL_LOGO):
        safe_addstr(stdscr, y + row, x, line.ljust(PIXEL_LOGO_WIDTH), attr)
    return PIXEL_LOGO_WIDTH


def draw_large_logo(stdscr, y: int, x: int, theme, style: str = "primary_bold") -> None:
    """Draw the same large banner used by the startup splash."""
    attr = theme.get(style)
    for row, line in enumerate(BOOKISH_BANNER):
        safe_addstr(stdscr, y + row, x, line, attr)
