"""Reusable curses widgets used by every Bookish screen."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Sequence

from bookish_pkg.tui.utils import (
    draw_box,
    draw_scrollbar,
    fill_rect,
    pad,
    safe_addstr,
    truncate,
)


@dataclass
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    def inner(self, padding: int = 1) -> "Rect":
        return Rect(
            self.x + padding,
            self.y + padding,
            max(0, self.width - padding * 2),
            max(0, self.height - padding * 2),
        )


class Widget:
    def __init__(self, rect: Rect) -> None:
        self.rect = rect

    def draw(self, stdscr, theme) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class Header(Widget):
    """Top bar with a title and optional breadcrumb/subtitle."""

    def __init__(self, rect: Rect, title: str, subtitle: str = "") -> None:
        super().__init__(rect)
        self.title = title
        self.subtitle = subtitle

    def draw(self, stdscr, theme) -> None:
        fill_rect(
            stdscr,
            self.rect.y,
            self.rect.x,
            self.rect.height,
            self.rect.width,
            theme.get("surface"),
        )
        safe_addstr(
            stdscr,
            self.rect.y,
            self.rect.x + 1,
            truncate(self.title, max(0, self.rect.width - 2)),
            theme.get("primary_bold"),
        )
        if self.subtitle and self.rect.height > 1:
            safe_addstr(
                stdscr,
                self.rect.y + 1,
                self.rect.x + 1,
                truncate(self.subtitle, max(0, self.rect.width - 2)),
                theme.get("muted"),
            )


class Panel(Widget):
    """Bordered container that optionally paints its background."""

    def __init__(self, rect: Rect, title: str = "", style: str = "rounded") -> None:
        super().__init__(rect)
        self.title = title
        self.style = style

    def draw(self, stdscr, theme) -> None:
        draw_box(
            stdscr,
            self.rect.y,
            self.rect.x,
            self.rect.height,
            self.rect.width,
            title=self.title,
            theme=theme,
            style=self.style,
        )


class Label(Widget):
    def __init__(self, rect: Rect, text: str, style: str = "text", align: str = "left") -> None:
        super().__init__(rect)
        self.text = text
        self.style = style
        self.align = align

    def draw(self, stdscr, theme) -> None:
        safe_addstr(
            stdscr,
            self.rect.y,
            self.rect.x,
            pad(self.text, self.rect.width, self.align),
            theme.get(self.style),
        )


class ListBox(Widget):
    """Keyboard-navigable list with scrolling and per-item styling."""

    def __init__(
        self,
        rect: Rect,
        items: Sequence[str] | None = None,
        selected: int = 0,
        style_for: Callable[[int, str], str] | None = None,
    ) -> None:
        super().__init__(rect)
        self.items: list[str] = list(items or [])
        self.selected = selected
        self.style_for = style_for
        self.scroll_offset = 0

    def set_items(self, items: Sequence[str]) -> None:
        self.items = list(items)
        self.selected = max(0, min(self.selected, len(self.items) - 1))

    def move(self, delta: int) -> None:
        if not self.items:
            self.selected = 0
            return
        self.selected = max(0, min(len(self.items) - 1, self.selected + delta))

    def _ensure_visible(self) -> None:
        if self.rect.height <= 0:
            return
        if self.selected < self.scroll_offset:
            self.scroll_offset = self.selected
        elif self.selected >= self.scroll_offset + self.rect.height:
            self.scroll_offset = self.selected - self.rect.height + 1

    def draw(self, stdscr, theme) -> None:
        self._ensure_visible()
        visible = self.items[self.scroll_offset : self.scroll_offset + self.rect.height]
        for row, text in enumerate(visible):
            index = self.scroll_offset + row
            is_selected = index == self.selected
            if is_selected:
                attr = theme.get("highlight_bold")
                prefix = "› "
            else:
                style_name = self.style_for(index, text) if self.style_for else "text"
                attr = theme.get(style_name)
                prefix = "  "
            line = truncate(prefix + text, self.rect.width)
            safe_addstr(stdscr, self.rect.y + row, self.rect.x, pad(line, self.rect.width), attr)

        if len(self.items) > self.rect.height:
            draw_scrollbar(
                stdscr,
                self.rect.x + self.rect.width - 1,
                self.rect.y,
                self.rect.height,
                len(self.items),
                self.rect.height,
                self.scroll_offset,
                theme,
            )


class ScrollableText(Widget):
    """Read-only text pane with vertical scrolling and a scrollbar."""

    def __init__(
        self,
        rect: Rect,
        lines: Sequence[str] | None = None,
        scroll: int = 0,
    ) -> None:
        super().__init__(rect)
        self.lines: list[str] = list(lines or [])
        self.scroll = scroll

    def set_lines(self, lines: Sequence[str]) -> None:
        self.lines = list(lines)
        self.clamp()

    @property
    def max_scroll(self) -> int:
        return max(0, len(self.lines) - self.rect.height)

    def clamp(self) -> None:
        self.scroll = max(0, min(self.max_scroll, self.scroll))

    def move(self, delta: int) -> None:
        self.scroll += delta
        self.clamp()

    def page(self, direction: int) -> None:
        self.move(direction * max(1, self.rect.height))

    def draw(self, stdscr, theme) -> None:
        self.clamp()
        for row in range(self.rect.height):
            index = self.scroll + row
            if index >= len(self.lines):
                break
            safe_addstr(
                stdscr,
                self.rect.y + row,
                self.rect.x,
                truncate(self.lines[index], self.rect.width),
                theme.get("text"),
            )
        if len(self.lines) > self.rect.height:
            draw_scrollbar(
                stdscr,
                self.rect.x + self.rect.width - 1,
                self.rect.y,
                self.rect.height,
                len(self.lines),
                self.rect.height,
                self.scroll,
                theme,
            )


@dataclass
class StatusItem:
    key: str
    label: str
    style: str = "primary_bold"


class StatusBar(Widget):
    """Bottom key-hint bar rendered like OpenCode's command palette hints."""

    def __init__(self, rect: Rect, items: Sequence[StatusItem] | None = None) -> None:
        super().__init__(rect)
        self.items: list[StatusItem] = list(items or [])

    def draw(self, stdscr, theme) -> None:
        fill_rect(
            stdscr,
            self.rect.y,
            self.rect.x,
            self.rect.height,
            self.rect.width,
            theme.get("surface"),
        )
        x = self.rect.x + 1
        limit = self.rect.right - 1
        for item in self.items:
            key_text = f"[{item.key}]"
            label_text = f" {item.label}  "
            if x + len(key_text) + len(label_text) > limit:
                break
            safe_addstr(stdscr, self.rect.y, x, key_text, theme.get(item.style))
            x += len(key_text)
            safe_addstr(stdscr, self.rect.y, x, label_text, theme.get("muted"))
            x += len(label_text)
