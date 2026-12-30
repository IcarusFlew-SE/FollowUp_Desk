"""Where the app keeps its own files, and its small saved configuration."""
from __future__ import annotations

import copy
import json
import logging
import logging.handlers
import os
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    folder = Path(base) / "FollowUpDesk"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@dataclass
class AppConfig:
    workbook: str = ""      # path of the client's Excel file
    enabled: bool = False   # remembered ON/OFF state, restored after a restart or power cut
    details_file: str = ""  # customer-details (POS) file picked in the app; the setting details_file wins over it

    @staticmethod
    def _path() -> Path:
        return data_dir() / "app.json"

    @classmethod
    def load(cls) -> "AppConfig":
        try:
            raw = json.loads(cls._path().read_text(encoding="utf-8"))
            return cls(workbook=str(raw.get("workbook", "")), enabled=bool(raw.get("enabled", False)),
                       details_file=str(raw.get("details_file", "")))
        except (OSError, ValueError):
            return cls()

    def save(self) -> None:
        target = self._path()
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        os.replace(temp, target)    # atomic: a power cut can never leave a half-written file


class PlainFormatter(logging.Formatter):
    """For app.log, which the shop may read: a date, then one plain sentence. No levels, no program code."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s  %(message)s", datefmt="%d %b %Y %H:%M")

    def format(self, record: logging.LogRecord) -> str:
        quiet = copy.copy(record)                         # the traceback goes to technical.log only
        quiet.exc_info = quiet.exc_text = quiet.stack_info = None
        text = super().format(quiet)
        if record.exc_info or record.levelno >= logging.WARNING:
            text += "  (technical details for support: technical.log)"
        return text


class TechnicalFormatter(logging.Formatter):
    """Tracebacks can quote a cell, or the WhatsApp address with the number and the message: hide those parts."""

    def formatException(self, ei) -> str:
        text = re.sub(r"(https?://[^\s?]+\?)[^\s\"']*", r"\1***", super().formatException(ei))
        return re.sub(r"\d(?:[ -]?\d){6,}", "***", text)


def setup_logging(folder: Path) -> None:
    """Two files in <folder>/logs: app.log in plain English for the shop, technical.log with full details
    (program errors and their tracebacks) for whoever supports the app."""
    logs = folder / "logs"
    logs.mkdir(exist_ok=True)
    plain = logging.handlers.RotatingFileHandler(logs / "app.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    plain.setFormatter(PlainFormatter())
    technical = logging.handlers.RotatingFileHandler(logs / "technical.log", maxBytes=1_000_000, backupCount=3,
                                                     encoding="utf-8")
    technical.setLevel(logging.WARNING)
    technical.setFormatter(TechnicalFormatter("%(asctime)s %(levelname)s %(threadName)s %(message)s"))
    root = logging.getLogger("followup")
    root.setLevel(logging.INFO)
    root.addHandler(plain)
    root.addHandler(technical)
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setFormatter(PlainFormatter())
        root.addHandler(console)
