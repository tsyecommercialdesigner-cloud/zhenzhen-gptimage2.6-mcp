"""One allow-listed JSONL stream per backend. Ignore the original log message."""

import json
import logging
import re
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler

from ..domain.models import TaskStatus
from ..domain.policy import PHASES


class Stream(RotatingFileHandler):
    unavailable = False

    def handleError(self, record):
        self.unavailable = True


class Event(logging.Formatter):
    def __init__(self, models, version):
        super().__init__()
        self.models = {(r.provider, r.model) for r in models}
        self.version = version

    def format(self, record):
        fields = vars(record)
        event = fields.get("event", "scheduler")
        if event not in {
            "startup",
            "shutdown",
            "scheduler",
            "provider",
            "tool",
            "cleanup",
            "migration",
            "configuration",
            "storage",
            "storage.write_failed",
        }:
            event = "unknown"
        data = {
            "schema_version": 2,
            "version": self.version,
            "at": int(record.created * 1000),
            "level": logging.getLevelName(record.levelno),
            "event": event,
            "component": {
                "startup": "runtime",
                "shutdown": "runtime",
                "scheduler": "scheduler",
                "provider": "providers",
                "tool": "mcp_api",
                "cleanup": "artifacts",
                "migration": "repository",
                "configuration": "bootstrap",
                "storage": "storage",
                "storage.write_failed": "repository",
            }.get(event, "unknown"),
        }
        for k in (
            "task_id",
            "attempt_id",
            "trace_id",
            "operation_id",
            "backend_instance_id",
            "batch_id",
        ):
            if re.fullmatch(
                "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                str(fields.get(k)),
            ):
                data[k] = fields[k]
        if fields.get("provider") in {p for p, _ in self.models}:
            data["provider"] = fields["provider"]
        if fields.get("phase_name") in {"estimate", "submit", "upload", "query"}:
            data["operation"] = fields["phase_name"]
        if (fields.get("provider"), fields.get("model")) in self.models:
            data.update(provider=fields["provider"], model=fields["model"])
        if fields.get("phase") in PHASES:
            data["phase"] = fields["phase"]
        if fields.get("status") in {s.value for s in TaskStatus}:
            data["status"] = fields["status"]
        for key in ("elapsed_ms", "count", "bytes", "http_status", "ok"):
            if type(fields.get(key)) in (int, bool):
                data[key] = fields[key]
        return json.dumps(data, separators=(",", ":"))


@contextmanager
def events(root, options, models, version):
    folder = root / "logs"
    path = folder / "imagegen.log"
    logger = logging.getLogger("zhenzhen_imagegen")
    old = (logger.level, logger.propagate)
    logger.setLevel(options.level)
    logger.propagate = False
    try:
        if folder.is_symlink() or folder.is_junction() or path.is_symlink():
            raise OSError
        folder.mkdir(exist_ok=True)
        handler = Stream(
            path,
            maxBytes=options.max_file_mib * 1048576,
            backupCount=options.backup_count,
            encoding="utf8",
        )
        handler.setFormatter(Event(models, version))
    except OSError:
        handler = logging.NullHandler()
    logger.addHandler(handler)
    try:
        logger.info("start", extra={"event": "startup"})
        yield handler
    finally:
        logger.info("stop", extra={"event": "shutdown"})
        logger.removeHandler(handler)
        handler.close()
        logger.setLevel(old[0])
        logger.propagate = old[1]
