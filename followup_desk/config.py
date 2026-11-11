"""Where the app keeps its own files, and its small saved configuration."""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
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

    @staticmethod
    def _path() -> Path:
        return data_dir() / "app.json"

    @classmethod
    def load(cls) -> "AppConfig":
        try:
            raw = json.loads(cls._path().read_text(encoding="utf-8"))
            return cls(workbook=str(raw.get("workbook", "")), enabled=bool(raw.get("enabled", False)))
        except (OSError, ValueError):
            return cls()

    def save(self) -> None:
        target = self._path()
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        os.replace(temp, target)    # atomic: a power cut can never leave a half-written file


def setup_logging(folder: Path) -> None:
    logs = folder / "logs"
    logs.mkdir(exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(logs / "app.log", maxBytes=1_000_000,
                                                   backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
    root = logging.getLogger("followup")
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if sys.stderr is not None:
        root.addHandler(logging.StreamHandler())
