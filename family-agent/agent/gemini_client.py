"""Vertex AI Gemini client with GCS system context and Calendar tool calling."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Tuple

import vertexai
from vertexai.generative_models import (
    FunctionDeclaration,
    GenerativeModel,
    HarmBlockThreshold,
    HarmCategory,
    Part,
    Tool,
)

from agent.tools import (
    CALENDAR_TOOL_NAME,
    CALENDAR_SEARCH_TOOL_NAME,
    build_calendar_tool_declaration,
    build_calendar_search_tool_declaration,
    execute_calendar_tool,
    execute_calendar_search_tool,
)
from config import GCP_PROJECT, GEMINI_MODEL_ID, VERTEX_LOCATION

logger = logging.getLogger(__name__)

_MAX_TOOL_ROUNDS = 8

_SAFETY_SETTINGS = {
    HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
    HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
    HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
    HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
}


def _init_vertex() -> None:
    if not GCP_PROJECT:
        raise ValueError("GCP_PROJECT must be set for Vertex AI")
    vertexai.init(project=GCP_PROJECT, location=VERTEX_LOCATION)


def _extract_text_from_response(response: Any) -> str:
    if not response.candidates:
        return "I could not produce an answer (no candidates). Try rephrasing your question."
    texts: List[str] = []
    for part in response.candidates[0].content.parts:
        if part.text:
            texts.append(part.text)
    return "".join(texts).strip() or "Done."


def _function_call_parts(parts: List[Part]) -> Tuple[List[Part], List[Tuple[str, Dict[str, Any]]]]:
    """Build function response parts and return executed tool payloads."""
    out: List[Part] = []
    executed: List[Tuple[str, Dict[str, Any]]] = []
    for part in parts:
        fc = part.function_call
        if not fc:
            continue
        name = fc.name or ""
        args = fc.args
        if name == CALENDAR_TOOL_NAME:
            payload = execute_calendar_tool(args)
        elif name == CALENDAR_SEARCH_TOOL_NAME:
            payload = execute_calendar_search_tool(args)
        else:
            logger.warning("Unknown tool requested: %s", name)
            payload = {"success": False, "error": f"Unknown tool: {name}"}
        if isinstance(payload, dict):
            executed.append((name, payload))
        out.append(Part.from_function_response(name=name, response=payload))
    return out, executed


def run_family_agent(user_message: str, gcs_context: str) -> str:
    """
    Run Gemini 1.5 Flash with concatenated GCS text as system instruction context,
    and the Calendar tool bound. Handles tool rounds until a final natural-language reply.
    """
    _init_vertex()

    create_fd: FunctionDeclaration = build_calendar_tool_declaration()
    search_fd: FunctionDeclaration = build_calendar_search_tool_declaration()
    calendar_tool = Tool(function_declarations=[create_fd, search_fd])

    system_instruction = (
        "You are a private family assistant. Answer using the reference documents below "
        "when they apply. For scheduling requests, call the Calendar tool with accurate "
        "ISO 8601 start_time and end_time (include timezone offset for "
        "America/Los_Angeles when appropriate). "
        "For questions about when an event is (for example trips or appointments), "
        "use CalendarSearch over an appropriate time window. "
        "For listing events on a day/week/month, use CalendarSearch with ONLY a time window "
        "(no query) to list everything.\n\n"
        "--- Reference documents ---\n"
        f"{gcs_context}"
    )

    model = GenerativeModel(
        GEMINI_MODEL_ID,
        system_instruction=system_instruction,
        tools=[calendar_tool],
        safety_settings=_SAFETY_SETTINGS,
    )

    chat = model.start_chat()
    executed_tools: List[Tuple[str, Dict[str, Any]]] = []

    try:
        response = chat.send_message(user_message)
    except Exception as e:
        logger.exception("Gemini send_message failed: %s", e)
        return "Sorry, the assistant hit an error while processing your message."

    rounds = 0
    while rounds < _MAX_TOOL_ROUNDS:
        rounds += 1
        if not response.candidates:
            return "I could not complete that request."

        model_parts = list(response.candidates[0].content.parts)
        call_parts = [p for p in model_parts if p.function_call]

        if not call_parts:
            text = _extract_text_from_response(response)
            # If we created an event, append an event link for verification.
            for name, payload in reversed(executed_tools):
                if name == CALENDAR_TOOL_NAME and payload.get("success") and payload.get("html_link"):
                    link = str(payload.get("html_link"))
                    cal_id = str(payload.get("calendar_id", ""))
                    if link and link not in text:
                        suffix = f"\n\nEvent link: {link}"
                        if cal_id:
                            suffix += f"\nCalendar: {cal_id}"
                        return f"{text}{suffix}"
            return text

        try:
            fr_parts, just_executed = _function_call_parts(model_parts)
            executed_tools.extend(just_executed)
            if not fr_parts:
                return _extract_text_from_response(response)
            response = chat.send_message(fr_parts)
        except Exception as e:
            logger.exception("Gemini tool round failed: %s", e)
            return "Sorry, something went wrong while updating the calendar or finishing the reply."

    logger.warning("Exceeded max tool rounds (%s)", _MAX_TOOL_ROUNDS)
    return _extract_text_from_response(response)
