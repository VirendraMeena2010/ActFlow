"""Schemas for the tool registry and action execution."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ToolPermission(BaseModel):
    """Permission required to execute a tool."""

    model_config = ConfigDict(extra="forbid")

    organization_id: str | None = None
    workspace_id: str | None = None
    role: Literal["admin", "member"] | None = None


class ToolDefinition(BaseModel):
    """Immutable tool definition registered in the tool registry."""

    model_config = ConfigDict(extra="forbid")

    identity: str = Field(
        min_length=1, max_length=100, description="Unique tool identity (e.g. 'gmail.send_email')"
    )
    description: str = Field(
        min_length=1, max_length=500, description="Human-readable description of what the tool does"
    )
    input_schema: dict[str, Any] = Field(
        default_factory=dict, description="JSON schema for tool input parameters"
    )
    output_schema: dict[str, Any] = Field(
        default_factory=dict, description="JSON schema for tool output"
    )
    permissions: ToolPermission = Field(
        default_factory=ToolPermission, description="Required permissions to execute"
    )
    requires_approval: bool = Field(
        default=False, description="Whether explicit user approval is required before execution"
    )
    execution_owner: str = Field(
        default="backend", description="Which component owns execution: 'backend' or 'agent'"
    )
    failure_behavior: str = Field(
        default="fail_closed", description="Behavior on failure: 'fail_closed' or 'fail_open'"
    )
    result_structure: dict[str, Any] = Field(
        default_factory=dict, description="Expected result structure for validation"
    )

    @field_validator("failure_behavior")
    @classmethod
    def _validate_failure_behavior(cls, value: str) -> str:
        if value not in ("fail_closed", "fail_open"):
            raise ValueError("failure_behavior must be 'fail_closed' or 'fail_open'")
        return value

    @field_validator("execution_owner")
    @classmethod
    def _validate_execution_owner(cls, value: str) -> str:
        if value not in ("backend", "agent"):
            raise ValueError("execution_owner must be 'backend' or 'agent'")
        return value


class ToolRegistration(BaseModel):
    """Request to register a tool in the registry."""

    model_config = ConfigDict(extra="forbid")

    tool: ToolDefinition


class ToolLookupResult(BaseModel):
    """Result of looking up a tool in the registry."""

    model_config = ConfigDict(extra="forbid")

    found: bool
    tool: ToolDefinition | None = None
    error: str | None = None


class ToolActionRequest(BaseModel):
    """Request to validate and prepare a tool action."""

    model_config = ConfigDict(extra="forbid")

    tool_identity: str = Field(min_length=1, max_length=100)
    action_parameters: dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool | None = None


class ToolActionResult(BaseModel):
    """Result of validating a tool action request."""

    model_config = ConfigDict(extra="forbid")

    allowed: bool
    tool: ToolDefinition | None = None
    requires_approval: bool
    violation_category: str | None = None
    reason: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ToolListResponse(BaseModel):
    """Response listing all registered tools."""

    model_config = ConfigDict(extra="forbid")

    tools: list[ToolDefinition]
    total: int
