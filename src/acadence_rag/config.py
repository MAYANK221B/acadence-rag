"""Local service configuration. Never search arbitrary working directories."""

from pathlib import Path

from dotenv import load_dotenv


def load_local_config() -> None:
    root = Path(__file__).resolve().parents[2]
    if (root / "pyproject.toml").is_file():
        load_dotenv(root / ".env", override=False, interpolate=False)
