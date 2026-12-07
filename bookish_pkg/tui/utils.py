"""Low-level drawing helpers that never raise ``curses.error``."""

from __future__ import annotations

import curses
import unicodedata

MIN_TERMINAL_HEIGHT = 18
MIN_TERMINAL_WIDTH = 60


def terminal_too_small(height: int, width: int) -> bool:
    return height < MIN_TERMINAL_HEIGHT or width < MIN_TERMINAL_WIDTH


def display_width(text: str) -> int:
    """Return the visual width of ``text`` (approximating wide characters)."""
    width = 0
    for char in text:
        if unicodedata.combining(char):
            continue
        width += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
    return width


def truncate(text: str, width: int, ellipsis: str = "…") -> str:
    """Truncate ``text`` to ``width`` display columns."""
    if width <= 0:
        return ""
    if display_width(text) <= width:
        return text

    ellipsis_width = display_width(ellipsis)
    if width <= ellipsis_width:
        return "." * width

    result = []
    used = 0
    for char in text:
        char_width = 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        if used + char_width > width - ellipsis_width:
            break
        result.append(char)
        used += char_width
    return "".join(result) + ellipsis


def pad(text: str, width: int, align: str = "left") -> str:
    text = truncate(text, width)
    gap = max(0, width - display_width(text))
    if align == "right":
        return " " * gap + text
    if align == "center":
        left = gap // 2
        return " " * left + text + " " * (gap - left)
    return text + " " * gap


def fit_text(text: str, width: int, align: str = "left") -> str:
    """Fit ``text`` into exactly ``width`` cells using the requested alignment."""
    return pad(text, width, align)


def safe_addstr(stdscr, y: int, x: int, text: str, attr: int = 0) -> None:
    """Write text, clipping to the visible area and swallowing curses errors."""
    if not text:
        return
    try:
        height, width = stdscr.getmaxyx()
    except Exception:
        return

    if y < 0 or y >= height or x >= width:
        return
    if x < 0:
        text = text[-x:]
        x = 0

    available = width - x
    if available <= 0:
        return

    clipped = truncate(str(text), available, ellipsis="")
    if not clipped:
        return

    try:
        stdscr.addstr(y, x, clipped, attr)
    except curses.error:
        # Writing to the bottom-right corner raises on some curses builds.
        pass


def fill_rect(stdscr, y: int, x: int, height: int, width: int, attr: int = 0) -> None:
    """Fill a rectangle with spaces using ``attr`` (background painting)."""
    if height <= 0 or width <= 0:
        return
    blank = " " * width
    for row in range(y, y + height):
        safe_addstr(stdscr, row, x, blank, attr)


def draw_box(
    stdscr,
    y: int,
    x: int,
    height: int,
    width: int,
    title: str = "",
    theme=None,
    style: str = "rounded",
    fill: bool = True,
) -> None:
    """Draw a bordered panel with an optional title."""
    if height < 2 or width < 2:
        return

    border_attr = theme.get("border") if theme else 0
    title_attr = theme.get("primary_bold") if theme else curses.A_BOLD

    if style == "rounded":
        top_left, top_right, bottom_left, bottom_right = "╭", "╮", "╰", "╯"
        horizontal, vertical = "─", "│"
    else:
        top_left, top_right, bottom_left, bottom_right = "┌", "┐", "└", "┘"
        horizontal, vertical = "─", "│"

    if fill:
        fill_rect(stdscr, y, x, height, width, theme.get("surface") if theme else 0)

    safe_addstr(
        stdscr,
        y,
        x,
        top_left + horizontal * max(0, width - 2) + top_right,
        border_attr,
    )
    safe_addstr(
        stdscr,
        y + height - 1,
        x,
        bottom_left + horizontal * max(0, width - 2) + bottom_right,
        border_attr,
    )
    for row in range(y + 1, y + height - 1):
        safe_addstr(stdscr, row, x, vertical, border_attr)
        safe_addstr(stdscr, row, x + width - 1, vertical, border_attr)

    if title:
        label = truncate(f" {title} ", max(0, width - 4))
        safe_addstr(stdscr, y, x + 2, label, title_attr)


def center_text(text: str, width: int) -> str:
    """Return ``text`` centered inside exactly ``width`` cells."""
    return pad(text, width, "center")


def draw_hline(stdscr, y: int, x: int, width: int, attr: int = 0, char: str = "─") -> None:
    if width > 0:
        safe_addstr(stdscr, y, x, char * width, attr)


def draw_horizontal_line(stdscr, y: int, x: int, width: int, attr: int = 0) -> None:
    draw_hline(stdscr, y, x, width, attr)


def draw_vertical_line(
    stdscr,
    x: int,
    y: int,
    height: int,
    attr: int = 0,
    char: str = "│",
) -> None:
    if height > 0:
        for offset in range(height):
            safe_addstr(stdscr, y + offset, x, char, attr)


def draw_scrollbar(
    stdscr,
    x: int,
    y: int,
    height: int,
    total: int,
    visible: int,
    position: int,
    theme=None,
) -> None:
    """Draw a vertical scrollbar track/thumb."""
    if height <= 2 or total <= visible:
        return
    track_attr = theme.get("muted") if theme else curses.A_DIM
    thumb_attr = theme.get("primary_bold") if theme else curses.A_BOLD

    safe_addstr(stdscr, y, x, "│" * height, track_attr)
    thumb_height = max(1, int(height * visible / total))
    max_pos = max(1, total - visible)
    thumb_offset = int((height - thumb_height) * position / max_pos)
    safe_addstr(stdscr, y + thumb_offset, x, "█" * thumb_height, thumb_attr)


def render_scrollbar(stdscr, x, y, height, total, visible, position, theme=None) -> None:
    draw_scrollbar(stdscr, x, y, height, total, visible, position, theme)
