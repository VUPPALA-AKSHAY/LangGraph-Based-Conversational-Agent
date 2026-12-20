"""Loads settings from the environment and .env file."""
from pathlib import Path
import os
import tempfile

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def setting(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def checkpoint_path() -> Path:
    configured = setting("CHECKPOINT_DB") or str(Path(tempfile.gettempdir()) / "atlas-agent.sqlite")
    path = Path(configured)
    if not path.is_absolute():
        path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
