"""Built-in tool definitions registered in the ActFlow tool registry.

Each definition declares its input contract, permission boundary, approval
requirement and failure behaviour. The registry is the authority on which
action types the backend will accept; ``app.tools.handlers`` owns execution.

Registration is idempotent so startup, tests and workers can all call it.
"""

from __future__ import annotations

from typing import Any

from app.schemas.tools import ToolDefinition
from app.tools.handlers import (
    BUILTIN_TOOL_IDENTITIES,
    CALENDAR_CANCEL_EVENT,
    CALENDAR_CREATE_EVENT,
    CALENDAR_UPDATE_EVENT,
    GMAIL_CREATE_DRAFT,
    GMAIL_SEND_EMAIL,
    ToolHandler,
    get_handler,
)
from app.tools.registry import ToolRegistry


def _email_input_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["to", "subject", "body"],
        "properties": {
            "to": {"type": "array", "items": {"type": "string", "format": "email"}},
            "cc": {"type": "array", "items": {"type": "string", "format": "email"}},
            "bcc": {"type": "array", "items": {"type": "string", "format": "email"}},
            "subject": {"type": "string", "maxLength": 300},
            "body": {"type": "string", "maxLength": 50000},
            "reply_to_message_id": {"type": ["string", "null"]},
            "thread_id": {"type": ["string", "null"]},
        },
    }


_BUILTIN_DEFINITIONS: tuple[ToolDefinition, ...] = (
    ToolDefinition(
        identity=GMAIL_SEND_EMAIL,
        description="Send an email through the connected Gmail account.",
        input_schema=_email_input_schema(),
        output_schema={
            "type": "object",
            "required": ["message_id"],
            "properties": {"message_id": {"type": "string"}},
        },
        requires_approval=True,
        execution_owner="backend",
        failure_behavior="fail_closed",
    ),
    ToolDefinition(
        identity=GMAIL_CREATE_DRAFT,
        description="Create a Gmail draft without sending it.",
        input_schema=_email_input_schema(),
        output_schema={
            "type": "object",
            "required": ["draft_id"],
            "properties": {"draft_id": {"type": "string"}},
        },
        requires_approval=False,
        execution_owner="backend",
        failure_behavior="fail_closed",
    ),
    ToolDefinition(
        identity=CALENDAR_CREATE_EVENT,
        description="Create an event on the connected Google Calendar.",
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["summary", "start", "end"],
            "properties": {
                "summary": {"type": "string", "maxLength": 300},
                "start": {"type": "string", "format": "date-time"},
                "end": {"type": "string", "format": "date-time"},
                "timezone": {"type": "string"},
                "description": {"type": ["string", "null"]},
                "location": {"type": ["string", "null"]},
                "attendees": {"type": "array", "items": {"type": "string"}},
                "calendar_id": {"type": "string"},
            },
        },
        requires_approval=True,
        execution_owner="backend",
        failure_behavior="fail_closed",
    ),
    ToolDefinition(
        identity=CALENDAR_UPDATE_EVENT,
        description="Update an existing Google Calendar event.",
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["event_id"],
            "properties": {
                "event_id": {"type": "string"},
                "calendar_id": {"type": "string"},
                "summary": {"type": ["string", "null"]},
                "start": {"type": ["string", "null"], "format": "date-time"},
                "end": {"type": ["string", "null"], "format": "date-time"},
                "timezone": {"type": ["string", "null"]},
                "description": {"type": ["string", "null"]},
                "location": {"type": ["string", "null"]},
                "attendees": {
                    "type": ["array", "null"],
                    "items": {"type": "string"},
                },
            },
        },
        requires_approval=True,
        execution_owner="backend",
        failure_behavior="fail_closed",
    ),
    ToolDefinition(
        identity=CALENDAR_CANCEL_EVENT,
        description="Cancel (delete) a Google Calendar event.",
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["event_id"],
            "properties": {
                "event_id": {"type": "string"},
                "calendar_id": {"type": "string"},
            },
        },
        requires_approval=True,
        execution_owner="backend",
        failure_behavior="fail_closed",
    ),
)

assert tuple(sorted(item.identity for item in _BUILTIN_DEFINITIONS)) == tuple(
    sorted(BUILTIN_TOOL_IDENTITIES)
), "built-in definitions must cover every implemented handler"


def register_builtin_tools(registry: ToolRegistry) -> None:
    """Register every built-in tool definition with the given registry."""
    registry.register_many(list(_BUILTIN_DEFINITIONS))


def tool_handler(identity: str) -> ToolHandler | None:
    """Return the handler implementing a built-in tool identity."""
    return get_handler(identity)


__all__ = ["register_builtin_tools", "tool_handler"]
