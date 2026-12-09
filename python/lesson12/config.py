import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from this file's folder, not the current directory. Copilot starts the
# server from a different working directory, so a relative lookup would not find it.
load_dotenv(Path(__file__).resolve().parent / ".env")


def required_setting(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


DATABASE_URL = required_setting("DATABASE_URL")
