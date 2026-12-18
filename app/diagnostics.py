"""On-disk diagnostics never copy log text, exception messages or tracebacks."""

import logging
from logging.handlers import RotatingFileHandler

LOG_NAME = "Luma-events.log"


def failure_kind(exc):
    # Don't serialize arbitrary exception classes or messages from media libraries.
    for kind in (PermissionError, FileNotFoundError, OSError, MemoryError, ValueError, RuntimeError):
        if isinstance(exc, kind):
            return kind.__name__
    return "Error"


class EventFormatter(logging.Formatter):
    def format(self, record):
        site = (
            record.module
            if record.module
            in {"catalog", "cleanup_api", "exporter", "main", "media", "places", "server", "similar", "trash"}
            else "app"
        )
        result = f"{self.formatTime(record)} {record.levelname} {site}:{record.lineno}"
        if record.exc_info:
            result += " " + failure_kind(record.exc_info[1])
        code = getattr(record, "startup_code", None)
        if record.msg == "Startup failed" and type(code) is str:
            from .startup import Problem

            if code in Problem.__members__:
                result += " startup=" + code
        if (
            record.msg == "FFmpeg exited with code %d"
            and isinstance(record.args, tuple)
            and len(record.args) == 1
            and type(record.args[0]) is int
        ):
            result += f" FFmpeg exit={record.args[0]}"
        return result


def event_log(home):
    handler = RotatingFileHandler(home / LOG_NAME, maxBytes=512000, backupCount=1, encoding="utf-8")
    handler.addFilter(logging.Filter("luma"))
    handler.setFormatter(EventFormatter())
    return handler
