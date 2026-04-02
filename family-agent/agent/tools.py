"""Vertex AI tool schemas and Google Calendar execution."""

from __future__ import annotations

import logging
from typing import Any, Dict

from dateutil import parser as date_parser
from google.auth import default as google_auth_default
from google.auth.exceptions import DefaultCredentialsError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from config import CALENDAR_TIMEZONE, GOOGLE_CALENDAR_ID
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

# Tool name exposed to Gemini (must match FunctionDeclaration name)
CALENDAR_TOOL_NAME = "Calendar"
CALENDAR_SEARCH_TOOL_NAME = "CalendarSearch"

_SCOPES = ("https://www.googleapis.com/auth/calendar",)
_TZ = ZoneInfo(CALENDAR_TIMEZONE)


def _to_rfc3339(value: str) -> str:
    """
    Normalize a user/model-provided datetime string into RFC3339.

    Accepts ISO 8601, or common date strings. If tzinfo is missing, assumes
    America/Los_Angeles (CALENDAR_TIMEZONE).
    """
    if not value:
        return value
    dt = date_parser.parse(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_TZ)
    return dt.isoformat()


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


def build_calendar_search_tool_declaration():
    """Vertex AI ``FunctionDeclaration`` for searching upcoming calendar events."""
    from vertexai.generative_models import FunctionDeclaration

    return FunctionDeclaration(
        name=CALENDAR_SEARCH_TOOL_NAME,
        description=(
            "Search and/or list events on the shared family Google Calendar. "
            "Use when the user asks when something is, what's coming up, to list events for a day/month, "
            "or to look up an event. Always provide a time window. "
            "If listing all events in a window, omit the query (or pass empty string)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Optional keywords to search for in events, e.g. 'Turkey trip'. Leave empty to list all.",
                },
                "time_min": {
                    "type": "string",
                    "description": "Start of search window in ISO 8601 with offset or Z.",
                },
                "time_max": {
                    "type": "string",
                    "description": "End of search window in ISO 8601 with offset or Z.",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum number of events to return (1-10).",
                },
            },
            "required": ["time_min", "time_max"],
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
    start_time_raw = str(args.get("start_time", "")).strip()
    end_time_raw = str(args.get("end_time", "")).strip()
    location = str(args.get("location", "")).strip()

    missing = [k for k in ("event_title", "start_time", "end_time") if not str(args.get(k, "")).strip()]
    if missing:
        return {
            "success": False,
            "error": f"Missing required fields: {', '.join(missing)}",
        }

    try:
        start_time = _to_rfc3339(start_time_raw)
        end_time = _to_rfc3339(end_time_raw)
    except Exception as e:
        return {"success": False, "error": f"Invalid datetime format: {e}"}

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
        "calendar_id": GOOGLE_CALENDAR_ID,
        "event_id": event_id,
        "html_link": html_link,
        "summary": created.get("summary", title),
        "start": (created.get("start") or {}).get("dateTime") or (created.get("start") or {}).get("date"),
        "end": (created.get("end") or {}).get("dateTime") or (created.get("end") or {}).get("date"),
        "message": "Event created successfully.",
    }


def execute_calendar_search_tool(arguments: Any) -> Dict[str, Any]:
    """Search events using Calendar API events.list with `q` and time window."""
    args = _args_to_dict(arguments)
    query = str(args.get("query", "")).strip()
    time_min_raw = str(args.get("time_min", "")).strip()
    time_max_raw = str(args.get("time_max", "")).strip()

    try:
        max_results = int(args.get("max_results", 5))
    except (TypeError, ValueError):
        max_results = 5
    max_results = max(1, min(10, max_results))

    missing = [k for k in ("time_min", "time_max") if not str(args.get(k, "")).strip()]
    if missing:
        return {"success": False, "error": f"Missing required fields: {', '.join(missing)}"}

    try:
        time_min = _to_rfc3339(time_min_raw)
        time_max = _to_rfc3339(time_max_raw)
    except Exception as e:
        return {"success": False, "error": f"Invalid datetime format: {e}"}

    try:
        service = _get_calendar_service()
        list_kwargs: Dict[str, Any] = {
            "calendarId": GOOGLE_CALENDAR_ID,
            "timeMin": time_min,
            "timeMax": time_max,
            "singleEvents": True,
            "orderBy": "startTime",
            "maxResults": max_results,
        }
        if query:
            list_kwargs["q"] = query
        resp = (
            service.events()
            .list(
                **list_kwargs,
            )
            .execute()
        )
    except HttpError as e:
        logger.exception("Calendar search HttpError: %s", e)
        return {"success": False, "error": f"Calendar API error: {e.resp.status if e.resp else '?'} {e}"}
    except Exception as e:
        logger.exception("Unexpected error searching calendar: %s", e)
        return {"success": False, "error": str(e)}

    items = resp.get("items", []) or []
    simplified = []
    for it in items:
        start = (it.get("start") or {}).get("dateTime") or (it.get("start") or {}).get("date")
        end = (it.get("end") or {}).get("dateTime") or (it.get("end") or {}).get("date")
        simplified.append(
            {
                "id": it.get("id", ""),
                "summary": it.get("summary", ""),
                "start": start,
                "end": end,
                "location": it.get("location", ""),
                "html_link": it.get("htmlLink", ""),
            }
        )

    return {"success": True, "events": simplified, "count": len(simplified)}
