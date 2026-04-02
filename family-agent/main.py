"""
Cloud Functions (2nd gen) HTTP entry: Telegram webhook -> allowlist -> Gemini -> reply.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Tuple

import functions_framework
from flask import Request, jsonify

from agent.gemini_client import run_family_agent
from config import (
    ALLOWED_TELEGRAM_USER_IDS,
    GCS_CONTEXT_BUCKET,
    GCP_PROJECT,
    TELEGRAM_BOT_TOKEN,
)
from services.gcs_loader import load_family_context
from services.telegram_client import send_message

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _extract_telegram_message(update: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(update, dict):
        return None
    msg = update.get("message")
    if isinstance(msg, dict):
        return msg
    edited = update.get("edited_message")
    if isinstance(edited, dict):
        return edited
    return None


def _parse_user_and_text(message: Dict[str, Any]) -> Tuple[Optional[int], Optional[str]]:
    from_user = message.get("from") or {}
    user_id: Optional[int] = None
    if isinstance(from_user, dict) and "id" in from_user:
        try:
            user_id = int(from_user["id"])
        except (TypeError, ValueError):
            user_id = None

    text: Optional[str] = None
    raw = message.get("text")
    if isinstance(raw, str):
        text = raw.strip() or None
    elif raw is not None:
        text = str(raw).strip() or None

    return user_id, text


@functions_framework.http
def telegram_webhook(request: Request):
    """
    Telegram sends JSON POST bodies. Validate user, run agent, send Telegram reply.

    Environment:
        GCP_PROJECT, VERTEX_LOCATION, GCS_CONTEXT_BUCKET, TELEGRAM_BOT_TOKEN,
        ALLOWED_TELEGRAM_USER_IDS (comma-separated), GOOGLE_CALENDAR_ID, etc.
    """
    if request.method != "POST":
        return jsonify({"ok": False, "error": "Method not allowed"}), 405

    try:
        update = request.get_json(silent=True) or {}
    except Exception as e:
        logger.warning("Invalid JSON body: %s", e)
        return jsonify({"ok": False, "error": "Invalid JSON"}), 400

    message = _extract_telegram_message(update)
    if not message:
        # Acknowledge non-message updates (callbacks, etc.) without processing
        return jsonify({"ok": True, "skipped": True}), 200

    user_id, text = _parse_user_and_text(message)
    chat = message.get("chat") or {}
    chat_id: Optional[int] = None
    if isinstance(chat, dict) and "id" in chat:
        try:
            chat_id = int(chat["id"])
        except (TypeError, ValueError):
            chat_id = None

    if user_id is None or chat_id is None:
        logger.info("Missing user_id or chat_id; ignoring")
        return jsonify({"ok": True, "skipped": True}), 200

    # Security gate: Telegram user allowlist (must be configured; empty means deny all)
    if not ALLOWED_TELEGRAM_USER_IDS:
        logger.error("ALLOWED_TELEGRAM_USER_IDS is empty; refusing request")
        return jsonify({"ok": False, "error": "Forbidden"}), 403
    if user_id not in ALLOWED_TELEGRAM_USER_IDS:
        logger.warning("Forbidden Telegram user_id=%s", user_id)
        return jsonify({"ok": False, "error": "Forbidden"}), 403

    if not text:
        return jsonify({"ok": True, "skipped": True, "reason": "empty_text"}), 200

    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN is not set")
        return jsonify({"ok": False, "error": "Server misconfiguration"}), 500

    if not GCP_PROJECT:
        logger.error("GCP_PROJECT is not set")
        try:
            send_message(TELEGRAM_BOT_TOKEN, chat_id, "Server error: GCP_PROJECT is not configured.")
        except Exception:
            pass
        return jsonify({"ok": False, "error": "Server misconfiguration"}), 500

    try:
        context = load_family_context(GCS_CONTEXT_BUCKET)
        reply_text = run_family_agent(text, context)
    except Exception as e:
        logger.exception("Agent execution failed: %s", e)
        reply_text = "Sorry, something went wrong while handling your request."

    try:
        send_message(TELEGRAM_BOT_TOKEN, chat_id, reply_text)
    except Exception as e:
        logger.exception("Failed to send Telegram reply: %s", e)
        return jsonify({"ok": False, "error": "Failed to notify Telegram"}), 502

    return jsonify({"ok": True}), 200
