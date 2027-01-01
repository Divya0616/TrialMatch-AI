"""Settings, read from environment variables (or a local .env file).

Everything has a safe default, so the app runs with no configuration at all.
"""

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _int_env(name, default):
    """Read a whole number from the environment, ignoring invalid values."""
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def load_settings():
    """Return the application settings as a dictionary."""
    return {
        # Signs the session cookie. A random key is fine locally; it only means
        # open forms must be reloaded after the server restarts.
        "SECRET_KEY": os.getenv("SECRET_KEY") or secrets.token_hex(32),
        "DATABASE_PATH": os.getenv("DATABASE_PATH")
        or str(PROJECT_ROOT / "instance" / "trialmatch.db"),
        # How long a saved search or trial is reused before asking the API again.
        "CACHE_HOURS": _int_env("CACHE_HOURS", 24),
        # "1" uses the bundled fictional trials instead of ClinicalTrials.gov.
        "DEMO_MODE": os.getenv("DEMO_MODE", "0") == "1",
        "PORT": _int_env("PORT", 5000),
        "MAX_CONTENT_LENGTH": 64 * 1024,
        "SESSION_COOKIE_SAMESITE": "Lax",
    }
