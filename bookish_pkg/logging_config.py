"""
Persistent logging configuration.

Curses owns the terminal, so exceptions and warnings printed to stderr can be
swallowed or corrupt the screen. A rotating file handler guarantees that
diagnostics survive for post-mortem debugging.
"""

from __future__ import annotations

import logging
import logging.handlers
import os

from bookish_pkg.config import LOGS_DIR, LOG_DATE_FORMAT, LOG_FORMAT


def setup_logging(level: int = logging.DEBUG) -> logging.Logger:
    """Configure the ``bookish_pkg`` logger with a rotating file handler.

    The function is idempotent: calling it more than once does not duplicate
    handlers.
    """
    # Never let Python's "last resort" logger write to stderr while curses
    # owns the terminal.
    logging.lastResort = logging.NullHandler()
    logging.raiseExceptions = False

    logger = logging.getLogger("bookish_pkg")
    logger.setLevel(level)
    logger.propagate = False

    if any(isinstance(h, logging.handlers.RotatingFileHandler) for h in logger.handlers):
        return logger

    try:
        os.makedirs(LOGS_DIR, exist_ok=True)
        log_path = os.path.join(LOGS_DIR, "bookish.log")
        handler = logging.handlers.RotatingFileHandler(
            log_path,
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setLevel(level)
        handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT))
        logger.addHandler(handler)
    except OSError:
        # A read-only data directory must not prevent Bookish from starting.
        logger.addHandler(logging.NullHandler())

    return logger
