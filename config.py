"""Settings. Keys live in .env next to this file and are never sent to the page."""
import os
from pathlib import Path

from dotenv import dotenv_values, set_key

ROOT = Path(__file__).parent
ENV_FILE = ROOT / ".env"
DATA_DIR = Path(os.getenv("INBOX_SHELF_DATA", ROOT / "data"))
LOG_DIR = Path(os.getenv("INBOX_SHELF_LOGS", ROOT / "logs"))

KEYS = ["GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "GEMINI_API_KEY", "TAVILY_API_KEY", "ANTHROPIC_API_KEY"]


def get(name: str) -> str:
    """Read one setting. .env is read each time, so new keys work without a restart."""
    return (dotenv_values(ENV_FILE).get(name) or os.getenv(name) or "").strip()


def save(values: dict[str, str]) -> None:
    """Write non-empty values to .env, readable only by this Mac user."""
    ENV_FILE.touch(mode=0o600, exist_ok=True)
    ENV_FILE.chmod(0o600)
    for name, value in values.items():
        value = (value or "").strip()
        if name in KEYS and value:
            if name == "GMAIL_APP_PASSWORD":
                value = value.replace(" ", "")  # Google shows it in groups of four
            set_key(ENV_FILE, name, value)


def status() -> dict[str, bool]:
    """Which settings are filled in. Only true/false, never the values."""
    return {name: bool(get(name)) for name in KEYS}
