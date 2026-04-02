"""Send outbound messages via the Telegram Bot API (HTTP)."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

import requests

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"


def send_message(
    bot_token: str,
    chat_id: int,
    text: str,
    *,
    parse_mode: Optional[str] = None,
    timeout_seconds: float = 30.0,
) -> Dict[str, Any]:
    """
    POST ``sendMessage`` to Telegram. Returns the JSON-decoded API response.

    Raises:
        ValueError: If ``bot_token`` is missing.
        requests.RequestException: On network or HTTP failure after retries are exhausted
            (caller may catch and log).
    """
    if not bot_token:
        raise ValueError("TELEGRAM_BOT_TOKEN is not configured")

    url = f"{TELEGRAM_API_BASE}/bot{bot_token}/sendMessage"
    payload: Dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode

    try:
        resp = requests.post(url, json=payload, timeout=timeout_seconds)
        resp.raise_for_status()
    except requests.RequestException as e:
        logger.exception("Telegram sendMessage failed for chat_id=%s: %s", chat_id, e)
        raise

    try:
        body = resp.json()
    except ValueError as e:
        logger.error("Telegram response was not JSON: %s", e)
        raise

    if not body.get("ok"):
        logger.error("Telegram API error: %s", body)
        raise RuntimeError(f"Telegram API returned ok=false: {body}")

    return body
