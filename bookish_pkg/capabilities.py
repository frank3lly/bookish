"""
Optional external capability detection.

Bookish works best with Neovim, tmux, OpenCode, a clipboard utility and
Tesseract OCR, but none of them should prevent the app from starting. These
helpers report what is available so the TUI can show friendly warnings.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass


@dataclass
class Capability:
    name: str
    available: bool
    detail: str
    required: bool = False


def _first_binary(*names: str) -> str | None:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def check_capabilities() -> list[Capability]:
    editor = _first_binary("nvim", "vim", os.environ.get("EDITOR", ""))
    tmux = _first_binary("tmux")
    opencode = _first_binary("opencode")
    clipboard = _first_binary("clip.exe", "xclip", "xsel", "wl-copy")
    tesseract = _first_binary("tesseract")
    viewer = _first_binary("wslview", "xdg-open", "open")

    return [
        Capability(
            "Editor",
            bool(editor),
            editor or "No nvim/vim/$EDITOR found. Draft editing will fail.",
            required=True,
        ),
        Capability(
            "tmux",
            bool(tmux),
            tmux or "Optional: needed for automatic OpenCode split panes.",
        ),
        Capability(
            "OpenCode",
            bool(opencode),
            opencode or "Optional: needed for the Agent Handoff workflow.",
        ),
        Capability(
            "Clipboard",
            bool(clipboard),
            clipboard or "Optional: handoff prompt cannot be copied automatically.",
        ),
        Capability(
            "Tesseract OCR",
            bool(tesseract),
            tesseract or "Optional: scanned PDFs/images will not be OCR'd.",
        ),
        Capability(
            "Document viewer",
            bool(viewer),
            viewer or "Optional: generated PDFs/PNGs will not open automatically.",
        ),
    ]


def missing_required(capabilities: list[Capability]) -> list[Capability]:
    return [c for c in capabilities if c.required and not c.available]


def check_editor() -> str | None:
    return _first_binary("nvim", "vim", os.environ.get("EDITOR", ""))


def check_tmux() -> str | None:
    return _first_binary("tmux")


def check_opencode() -> str | None:
    return _first_binary("opencode")


def check_clipboard() -> str | None:
    return _first_binary("clip.exe", "xclip", "xsel", "wl-copy")


def check_tesseract() -> str | None:
    return _first_binary("tesseract")
