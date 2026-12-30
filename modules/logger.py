"""Colored console and file logging utility."""

import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler
from typing import Optional

from colorama import Fore, Style, init as colorama_init

colorama_init(autoreset=True)

_LOG_FORMAT_FILE = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_LEVEL_COLORS = {
    logging.DEBUG: Fore.CYAN,
    logging.INFO: Fore.GREEN,
    logging.WARNING: Fore.YELLOW,
    logging.ERROR: Fore.RED,
    logging.CRITICAL: Fore.MAGENTA + Style.BRIGHT,
}


class ColoredFormatter(logging.Formatter):
    """Custom formatter adding ANSI colors per log level for terminal output."""

    def format(self, record: logging.LogRecord) -> str:
        color = _LEVEL_COLORS.get(record.levelno, Fore.WHITE)
        level_name = "WARN" if record.levelno == logging.WARNING else record.levelname
        timestamp = self.formatTime(record, "%H:%M:%S")
        msg = record.getMessage()
        if record.exc_info:
            msg = f"{msg}\n{self.formatException(record.exc_info)}"
        return (
            f"{Fore.LIGHTBLACK_EX}{timestamp}{Style.RESET_ALL} "
            f"{color}[{level_name:<5}]{Style.RESET_ALL} "
            f"{Fore.BLUE}{record.name}{Style.RESET_ALL}: {msg}"
        )


_configured = False
_current_level = logging.INFO


def _parse_level(level_str: str) -> int:
    mapping = {
        "DEBUG": logging.DEBUG,
        "INFO": logging.INFO,
        "WARN": logging.WARNING,
        "WARNING": logging.WARNING,
        "ERROR": logging.ERROR,
        "CRITICAL": logging.CRITICAL,
    }
    return mapping.get(level_str.upper().strip(), logging.INFO)


def setup_logging(log_dir: str = "logs", level: str = "INFO") -> None:
    """Initialize root logger with colored console handler and rotating file handler."""
    global _configured, _current_level
    _current_level = _parse_level(level)

    root_logger = logging.getLogger("rci")
    root_logger.setLevel(logging.DEBUG)
    root_logger.handlers.clear()
    root_logger.propagate = False

    console_handler = logging.StreamHandler()
    console_handler.setLevel(_current_level)
    console_handler.setFormatter(ColoredFormatter())
    root_logger.addHandler(console_handler)

    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, f"rci_{datetime.now().strftime('%Y%m%d')}.log")
    file_handler = RotatingFileHandler(
        log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(_LOG_FORMAT_FILE, datefmt=_DATE_FORMAT))
    root_logger.addHandler(file_handler)

    _configured = True


def set_log_level(level: str) -> None:
    """Dynamically update console log level."""
    global _current_level
    _current_level = _parse_level(level)
    root_logger = logging.getLogger("rci")
    for handler in root_logger.handlers:
        if isinstance(handler, logging.StreamHandler) and not isinstance(
            handler, RotatingFileHandler
        ):
            handler.setLevel(_current_level)


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """Return a child logger under the 'rci' namespace."""
    if not _configured:
        setup_logging()
    if not name or name == "rci":
        return logging.getLogger("rci")
    return logging.getLogger(f"rci.{name}")
