"""Environment-driven configuration and security allowlist."""

from __future__ import annotations

import os
from typing import FrozenSet

# GCP
GCP_PROJECT: str = os.environ.get("GCP_PROJECT", "")
VERTEX_LOCATION: str = os.environ.get("VERTEX_LOCATION", "us-central1")
GCS_CONTEXT_BUCKET: str = os.environ.get("GCS_CONTEXT_BUCKET", "family-context-bucket")

# Google Calendar (shared family calendar)
GOOGLE_CALENDAR_ID: str = os.environ.get(
    "GOOGLE_CALENDAR_ID",
    "primary",
)

# Telegram
TELEGRAM_BOT_TOKEN: str = os.environ.get("TELEGRAM_BOT_TOKEN", "")

# Comma-separated Telegram user IDs allowed to use the bot
def _parse_allowed_users() -> FrozenSet[int]:
    raw = os.environ.get("ALLOWED_TELEGRAM_USER_IDS", "")
    ids: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.add(int(part))
        except ValueError:
            continue
    return frozenset(ids)


ALLOWED_TELEGRAM_USER_IDS: FrozenSet[int] = _parse_allowed_users()

# Fixed timezone for calendar events (per spec)
CALENDAR_TIMEZONE: str = "America/Los_Angeles"

# Gemini model on Vertex AI
#
# Note: Gemini 1.5 model IDs were retired/legacy; prefer Gemini 2.x IDs.
GEMINI_MODEL_ID: str = os.environ.get("GEMINI_MODEL_ID", "gemini-2.5-flash")
