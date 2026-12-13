from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
BASE_DIR = Path(__file__).resolve().parents[2]
_DEFAULT_DATA_DIR = Path("/tmp/infraaudit_data") if os.getenv("VERCEL") else (BASE_DIR / "data")
DATA_DIR = Path(os.getenv("INFRAAUDIT_DATA_DIR", _DEFAULT_DATA_DIR))
UPLOAD_DIR = DATA_DIR / "uploads"
EXPORT_DIR = DATA_DIR / "exports"
DB_PATH = Path(os.getenv("INFRAAUDIT_DB_PATH", DATA_DIR / "infraaudit.db"))

_REPO_RULES = BASE_DIR / "rules" / "validation_rules.json"
_LOCAL_RULES = BACKEND_DIR / "rules" / "validation_rules.json"
RULES_PATH = Path(
    os.getenv("INFRAAUDIT_RULES_PATH", _REPO_RULES if _REPO_RULES.exists() else _LOCAL_RULES)
)

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_TEXT_MODEL = os.getenv("OLLAMA_TEXT_MODEL", "qwen2.5:3b")
OLLAMA_ENABLED = os.getenv("INFRAAUDIT_ENABLE_OLLAMA", "auto")  # auto | true | false

WIDTH_TOLERANCE_M = float(os.getenv("INFRAAUDIT_WIDTH_TOLERANCE_M", "0.05"))
SPAN_TOLERANCE_M = float(os.getenv("INFRAAUDIT_SPAN_TOLERANCE_M", "0.05"))
CHAINAGE_TOLERANCE_M = float(os.getenv("INFRAAUDIT_CHAINAGE_TOLERANCE_M", "5.0"))
BOQ_AMOUNT_TOLERANCE_INR = float(os.getenv("INFRAAUDIT_BOQ_TOLERANCE_INR", "1.0"))


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
