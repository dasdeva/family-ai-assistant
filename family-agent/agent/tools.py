"""Vertex AI tool schemas and Google Calendar execution."""

from __future__ import annotations

import logging
from typing import Any, Dict

from google.auth import default as google_auth_default
from google.auth.exceptions import DefaultCredentialsError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from config import CALENDAR_TIMEZONE, GOOGLE_CALENDAR_ID

logger = logging.getLogger(__name__)

# Tool name exposed to Gemini (must match FunctionDeclaration name)
CALENDAR_TOOL_NAME = "Calendar"

_SCOPES = ("https://www.googleapis.com/auth/calendar",)


def build_calendar_tool_declaration():
    """Vertex AI ``FunctionDeclaration`` for the Calendar tool (JSON Schema parameters)."""
    from vertexai.generative_models import FunctionDeclaration

    return FunctionDeclaration(
        name=CALENDAR_TOOL_NAME,
        description=(
            "Create a single event on the shared family Google Calendar. "
            "Use when the user asks to schedule, book, or add a calendar event. "
            "Times must be in ISO 8601 format (e.g. 2026-04-05T10:00:00-07:00)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "event_title": {
                    "type": "string",
                    "description": "Short title shown on the calendar.",
                },
                "start_time": {
                    "type": "string",
                    "description": "Event start in ISO 8601 with offset or Z.",
                },
                "end_time": {
                    "type": "string",
                    "description": "Event end in ISO 8601 with offset or Z.",
                },
                "location": {
                    "type": "string",
                    "description": "Physical or virtual location; use empty string if unknown.",
                },
            },
            "required": ["event_title", "start_time", "end_time", "location"],
        },
    )


def _get_calendar_service():
    try:
        credentials, _ = google_auth_default(scopes=list(_SCOPES))
    except DefaultCredentialsError as e:
        logger.exception("Calendar credentials: %s", e)
        raise
    return build("calendar", "v3", credentials=credentials, cache_discovery=False)


def _args_to_dict(raw: Any) -> Dict[str, Any]:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return dict(raw)
    # protobuf Struct / MapComposite
    try:
        return dict(raw)
    except Exception:
        pass
    if hasattr(raw, "items"):
        return {str(k): v for k, v in raw.items()}
    return {}


def execute_calendar_tool(arguments: Any) -> Dict[str, Any]:
    """
    Insert a calendar event using the Cloud Function's default credentials.

    ``arguments`` should include event_title, start_time, end_time, location.
    """
    args = _args_to_dict(arguments)
    title = str(args.get("event_title", "")).strip()
    start_time = str(args.get("start_time", "")).strip()
    end_time = str(args.get("end_time", "")).strip()
    location = str(args.get("location", "")).strip()

    missing = [k for k in ("event_title", "start_time", "end_time") if not str(args.get(k, "")).strip()]
    if missing:
        return {
            "success": False,
            "error": f"Missing required fields: {', '.join(missing)}",
        }

    body: Dict[str, Any] = {
        "summary": title,
        "start": {
            "dateTime": start_time,
            "timeZone": CALENDAR_TIMEZONE,
        },
        "end": {
            "dateTime": end_time,
            "timeZone": CALENDAR_TIMEZONE,
        },
    }
    if location:
        body["location"] = location

    try:
        service = _get_calendar_service()
        created = (
            service.events()
            .insert(calendarId=GOOGLE_CALENDAR_ID, body=body)
            .execute()
        )
    except HttpError as e:
        logger.exception("Calendar API HttpError: %s", e)
        return {
            "success": False,
            "error": f"Calendar API error: {e.resp.status if e.resp else '?'} {e}",
        }
    except Exception as e:
        logger.exception("Unexpected error creating calendar event: %s", e)
        return {"success": False, "error": str(e)}

    event_id = created.get("id", "")
    html_link = created.get("htmlLink", "")
    return {
        "success": True,
        "event_id": event_id,
        "html_link": html_link,
        "message": "Event created successfully.",
    }
