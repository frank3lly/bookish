"""
Safe temporary release of the terminal while running external programs.

Opening Neovim, tmux or any interactive subprocess from curses requires
calling ``curses.endwin()`` and later restoring the screen. Doing that ad hoc
leaves the terminal broken when the subprocess raises. This context manager
guarantees restoration.
"""

from __future__ import annotations

import curses
from contextlib import contextmanager


@contextmanager
def suspend_curses(stdscr=None):
    """Release curses, run the body, then restore the screen.

    ``stdscr`` is optional so callers can use the context manager before
    curses has been initialised (for example in unit tests).
    """
    released = False
    try:
        try:
            curses.endwin()
            released = True
        except Exception:
            pass
        yield
    finally:
        if released and stdscr is not None:
            try:
                stdscr.refresh()
            except Exception:
                pass
