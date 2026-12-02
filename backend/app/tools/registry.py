"""Tool registry for managing registered capabilities and their authorization requirements.

The tool registry is the single source of truth for ActFlow's registered tools.
Every tool has a stable identity, declared input/output schemas, permission
boundaries, approval requirements, execution ownership, and failure behavior.

The registry does not execute tools itself. It validates that a requested action
is backed by a registered tool, that the caller's organization/workspace falls
within the tool's permission scope, and whether explicit user approval is
required before execution. Execution is delegated to domain services.
"""

from __future__ import annotations

from app.guardrails.policy import (
    EnforcementDecision,
    GuardrailContext,
    ViolationCategory,
)
from app.guardrails.validators import ActionValidator
from app.schemas.tools import (
    ToolActionRequest,
    ToolActionResult,
    ToolDefinition,
    ToolLookupResult,
    ToolPermission,
)

# Re-exported for callers that register tools by importing from this module.
__all__ = [
    "ToolActionRequest",
    "ToolActionResult",
    "ToolDefinition",
    "ToolLookupResult",
    "ToolPermission",
    "ToolRegistry",
    "default_registry",
]


class ToolRegistry:
    """Registry of authorized tools with their metadata and authorization rules.

    Tools are registered at application startup. The registry supports lookup by
    identity and validation of tool action requests against the registered
    definition and the active guardrails policy.
    """

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        """Register a tool definition. Re-registering replaces the previous entry."""
        self._tools[tool.identity] = tool

    def register_many(self, tools: list[ToolDefinition]) -> None:
        """Register multiple tools at once."""
        for tool in tools:
            self.register(tool)

    def lookup(self, tool_identity: str) -> ToolLookupResult:
        """Look up a tool by identity. Never raises; returns found=false on miss."""
        tool = self._tools.get(tool_identity)
        if tool is None:
            return ToolLookupResult(found=False, error=f"Tool '{tool_identity}' is not registered")
        return ToolLookupResult(found=True, tool=tool)

    def list_tools(self) -> list[ToolDefinition]:
        """Return all registered tools."""
        return list(self._tools.values())

    def validate_action(
        self,
        *,
        request: ToolActionRequest,
        context: GuardrailContext,
        action_validator: ActionValidator | None = None,
    ) -> ToolActionResult:
        """Validate a tool action request against the registry and guardrails.

        Steps:
        1. Look up the tool by identity. Reject if not registered.
        2. Check organization/workspace permission boundaries against the tool's
           declared permissions.
        3. Evaluate the action through the guardrails ActionValidator to enforce
           the allowlist and approval requirements.
        4. Return an allow/require_approval/reject result.
        """
        lookup = self.lookup(request.tool_identity)
        if not lookup.found:
            return ToolActionResult(
                allowed=False,
                requires_approval=False,
                violation_category=ViolationCategory.UNAUTHORIZED_ACTION.value,
                reason=f"Tool '{request.tool_identity}' is not registered.",
                metadata={"tool_identity": request.tool_identity},
            )

        tool = lookup.tool
        if tool is None:  # pragma: no cover - found=True implies a tool
            return ToolActionResult(
                allowed=False,
                requires_approval=False,
                violation_category=ViolationCategory.UNAUTHORIZED_ACTION.value,
                reason=f"Tool '{request.tool_identity}' has no definition.",
                metadata={"tool_identity": request.tool_identity},
            )

        # Permission boundary: organization
        if (
            tool.permissions.organization_id is not None
            and context.organization_id is not None
            and tool.permissions.organization_id != context.organization_id
        ):
            return ToolActionResult(
                allowed=False,
                tool=tool,
                requires_approval=tool.requires_approval,
                violation_category=ViolationCategory.UNAUTHORIZED_WORKSPACE.value,
                reason=(
                    f"Tool '{tool.identity}' is scoped to organization "
                    f"{tool.permissions.organization_id}; caller is in "
                    f"{context.organization_id}."
                ),
                metadata={"tool_identity": tool.identity, "action_type": tool.identity},
            )

        # Permission boundary: workspace
        if (
            tool.permissions.workspace_id is not None
            and context.workspace_id is not None
            and tool.permissions.workspace_id != context.workspace_id
        ):
            return ToolActionResult(
                allowed=False,
                tool=tool,
                requires_approval=tool.requires_approval,
                violation_category=ViolationCategory.UNAUTHORIZED_WORKSPACE.value,
                reason=(
                    f"Tool '{tool.identity}' is scoped to workspace "
                    f"{tool.permissions.workspace_id}; caller is in "
                    f"{context.workspace_id}."
                ),
                metadata={"tool_identity": tool.identity, "action_type": tool.identity},
            )

        # Role boundary
        if tool.permissions.role is not None:
            # Role is not part of GuardrailContext; callers pass it via metadata.
            # The ActionValidator checks organization/workspace only. Role checks
            # are enforced by the caller's domain service before execution.
            pass

        # Evaluate through guardrails action validator for allowlist + approval.
        if action_validator is not None:
            result = action_validator.evaluate(
                context=context,
                action_type=tool.identity,
                action_parameters=request.action_parameters,
                requires_approval=request.requires_approval,
                organization_id=context.organization_id,
                workspace_id=context.workspace_id,
            )

            # Merge tool-level approval requirement: if either the tool or the
            # policy requires approval, approval is required.
            requires_approval = tool.requires_approval or (
                result.decision == EnforcementDecision.REQUIRE_APPROVAL
            )

            if result.decision == EnforcementDecision.REJECT:
                return ToolActionResult(
                    allowed=False,
                    tool=tool,
                    requires_approval=requires_approval,
                    violation_category=(
                        result.violation_category.value
                        if result.violation_category
                        else ViolationCategory.UNAUTHORIZED_ACTION.value
                    ),
                    reason=result.reason or "Action rejected by guardrails.",
                    metadata={
                        "tool_identity": tool.identity,
                        "action_type": tool.identity,
                        "policy_id": result.policy_id,
                        **result.metadata,
                    },
                )

            return ToolActionResult(
                allowed=True,
                tool=tool,
                requires_approval=requires_approval,
                violation_category=None,
                reason=result.reason or "Action validated and allowed.",
                metadata={
                    "tool_identity": tool.identity,
                    "action_type": tool.identity,
                    "policy_id": result.policy_id,
                    **result.metadata,
                },
            )

        # No guardrails validator available: allow registered tools by default,
        # respecting the tool's own requires_approval flag.
        return ToolActionResult(
            allowed=True,
            tool=tool,
            requires_approval=tool.requires_approval,
            violation_category=None,
            reason="Tool registered; no guardrails validator configured.",
            metadata={"tool_identity": tool.identity, "action_type": tool.identity},
        )

    def requires_approval(self, tool_identity: str) -> bool:
        """Return whether a tool requires explicit user approval."""
        lookup = self.lookup(tool_identity)
        if lookup.tool is None:
            return False
        return lookup.tool.requires_approval

    def is_registered(self, tool_identity: str) -> bool:
        """Return whether a tool identity is registered."""
        return tool_identity in self._tools


# Module-level default registry. Applications wire this through dependency
# injection with organization-configured tools.
_default_registry: ToolRegistry | None = None


def default_registry() -> ToolRegistry:
    """Return the module-level default tool registry with built-ins registered.

    Registration is idempotent, so repeated calls are safe.
    """
    global _default_registry
    if _default_registry is None:
        # Imported lazily: builtin definitions import this module's classes.
        from app.tools.builtin import register_builtin_tools

        registry = ToolRegistry()
        register_builtin_tools(registry)
        _default_registry = registry
    return _default_registry
