"""Unit tests for the tool registry. No database or external service required."""

from __future__ import annotations

from uuid import uuid4

from app.guardrails.policy import (
    GuardrailContext,
    Policy,
    PolicyRule,
    ViolationCategory,
)
from app.guardrails.validators import ActionValidator
from app.schemas.tools import ToolActionRequest, ToolDefinition, ToolPermission
from app.tools.registry import ToolRegistry


def _make_tool(
    identity: str = "gmail.send_email",
    requires_approval: bool = True,
    org_id: str | None = None,
    ws_id: str | None = None,
    role: str | None = None,
) -> ToolDefinition:
    return ToolDefinition(
        identity=identity,
        description="Send an email via Gmail.",
        input_schema={"type": "object", "properties": {"to": {"type": "string"}}},
        permissions=ToolPermission(
            organization_id=org_id,
            workspace_id=ws_id,
            role=role,
        ),
        requires_approval=requires_approval,
        execution_owner="backend",
        failure_behavior="fail_closed",
    )


def _make_context(
    user_id: str | None = None,
    org_id: str | None = None,
    ws_id: str | None = None,
) -> GuardrailContext:
    return GuardrailContext(
        request_id=str(uuid4()),
        correlation_id=str(uuid4()),
        workflow="test",
        user_id=user_id,
        organization_id=org_id,
        workspace_id=ws_id,
    )


def _make_action_validator(allowlist: list[str] | None = None) -> ActionValidator:
    rules = []
    if allowlist is not None:
        rules.append(
            PolicyRule(
                id="action_allowlist",
                type="action_allowlist",
                config={"allowed_actions": allowlist},
            )
        )
    policy = Policy(
        id="test-action-policy",
        version=1,
        name="test",
        description="test policy",
        rules=tuple(rules),
    )
    return ActionValidator(policy)


class TestToolRegistryLookup:
    def test_lookup_registered_tool(self):
        registry = ToolRegistry()
        tool = _make_tool()
        registry.register(tool)
        result = registry.lookup("gmail.send_email")
        assert result.found is True
        assert result.tool is not None
        assert result.tool.identity == "gmail.send_email"
        assert result.error is None

    def test_lookup_unregistered_tool(self):
        registry = ToolRegistry()
        result = registry.lookup("gmail.send_email")
        assert result.found is False
        assert result.tool is None
        assert result.error is not None

    def test_register_many(self):
        registry = ToolRegistry()
        tools = [
            _make_tool(identity="gmail.send_email"),
            _make_tool(identity="calendar.create_event"),
        ]
        registry.register_many(tools)
        assert registry.is_registered("gmail.send_email") is True
        assert registry.is_registered("calendar.create_event") is True
        assert registry.is_registered("gmail.read_messages") is False

    def test_list_tools(self):
        registry = ToolRegistry()
        tools = [
            _make_tool(identity="gmail.send_email"),
            _make_tool(identity="calendar.create_event"),
        ]
        registry.register_many(tools)
        listed = registry.list_tools()
        assert len(listed) == 2
        identities = {t.identity for t in listed}
        assert identities == {"gmail.send_email", "calendar.create_event"}

    def test_re_register_replaces(self):
        registry = ToolRegistry()
        original = _make_tool(identity="gmail.send_email", requires_approval=True)
        updated = _make_tool(identity="gmail.send_email", requires_approval=False)
        registry.register(original)
        registry.register(updated)
        result = registry.lookup("gmail.send_email")
        assert result.tool is not None
        assert result.tool.requires_approval is False


class TestToolRegistryRequiresApproval:
    def test_tool_requires_approval_true(self):
        registry = ToolRegistry()
        registry.register(_make_tool(requires_approval=True))
        assert registry.requires_approval("gmail.send_email") is True

    def test_tool_requires_approval_false(self):
        registry = ToolRegistry()
        registry.register(_make_tool(requires_approval=False))
        assert registry.requires_approval("gmail.send_email") is False

    def test_unregistered_tool_requires_approval_false(self):
        registry = ToolRegistry()
        assert registry.requires_approval("gmail.send_email") is False


class TestToolRegistryValidateAction:
    def test_allowed_action_with_allowlist(self):
        registry = ToolRegistry()
        tool = _make_tool(
            identity="gmail.send_email",
            requires_approval=True,
            org_id="org-1",
            ws_id="ws-1",
        )
        registry.register(tool)
        validator = _make_action_validator(allowlist=["gmail.send_email"])
        context = _make_context(org_id="org-1", ws_id="ws-1")
        request = ToolActionRequest(
            tool_identity="gmail.send_email",
            action_parameters={"to": "user@example.com"},
            requires_approval=False,
        )
        result = registry.validate_action(
            request=request, context=context, action_validator=validator
        )
        assert result.allowed is True
        assert result.requires_approval is True
        assert result.tool is not None
        assert result.tool.identity == "gmail.send_email"

    def test_unregistered_tool_rejected(self):
        registry = ToolRegistry()
        validator = _make_action_validator(allowlist=["gmail.send_email"])
        context = _make_context(org_id="org-1", ws_id="ws-1")
        request = ToolActionRequest(tool_identity="gmail.send_email")
        result = registry.validate_action(
            request=request, context=context, action_validator=validator
        )
        assert result.allowed is False
        assert result.tool is None
        assert result.violation_category == ViolationCategory.UNAUTHORIZED_ACTION.value
        assert "not registered" in result.reason

    def test_cross_organization_rejected(self):
        registry = ToolRegistry()
        tool = _make_tool(
            identity="gmail.send_email",
            requires_approval=True,
            org_id="org-1",
            ws_id="ws-1",
        )
        registry.register(tool)
        validator = _make_action_validator(allowlist=["gmail.send_email"])
        context = _make_context(org_id="org-2", ws_id="ws-1")
        request = ToolActionRequest(tool_identity="gmail.send_email")
        result = registry.validate_action(
            request=request, context=context, action_validator=validator
        )
        assert result.allowed is False
        assert result.tool is not None
        assert result.tool.identity == "gmail.send_email"
        assert result.violation_category == ViolationCategory.UNAUTHORIZED_WORKSPACE.value
        assert "org-2" in result.reason

    def test_cross_workspace_rejected(self):
        registry = ToolRegistry()
        tool = _make_tool(
            identity="gmail.send_email",
            requires_approval=True,
            org_id="org-1",
            ws_id="ws-1",
        )
        registry.register(tool)
        validator = _make_action_validator(allowlist=["gmail.send_email"])
        context = _make_context(org_id="org-1", ws_id="ws-2")
        request = ToolActionRequest(tool_identity="gmail.send_email")
        result = registry.validate_action(
            request=request, context=context, action_validator=validator
        )
        assert result.allowed is False
        assert result.tool is not None
        assert result.violation_category == ViolationCategory.UNAUTHORIZED_WORKSPACE.value

    def test_not_in_allowlist_rejected(self):
        registry = ToolRegistry()
        tool = _make_tool(identity="gmail.send_email", requires_approval=False)
        registry.register(tool)
        validator = _make_action_validator(allowlist=["calendar.create_event"])
        context = _make_context(org_id="org-1", ws_id="ws-1")
        request = ToolActionRequest(tool_identity="gmail.send_email")
        result = registry.validate_action(
            request=request, context=context, action_validator=validator
        )
        assert result.allowed is False
        assert result.tool is not None

    def test_no_validator_allows_registered_tool(self):
        registry = ToolRegistry()
        tool = _make_tool(identity="gmail.send_email", requires_approval=False)
        registry.register(tool)
        context = _make_context(org_id="org-1", ws_id="ws-1")
        request = ToolActionRequest(tool_identity="gmail.send_email")
        result = registry.validate_action(request=request, context=context)
        assert result.allowed is True
        assert result.requires_approval is False

    def test_tool_approval_overrides_caller_false(self):
        registry = ToolRegistry()
        tool = _make_tool(identity="gmail.send_email", requires_approval=True)
        registry.register(tool)
        validator = _make_action_validator(allowlist=["gmail.send_email"])
        context = _make_context(org_id="org-1", ws_id="ws-1")
        request = ToolActionRequest(
            tool_identity="gmail.send_email",
            requires_approval=False,
        )
        result = registry.validate_action(
            request=request, context=context, action_validator=validator
        )
        # Tool-level approval requirement overrides caller's false.
        assert result.requires_approval is True

    def test_metadata_includes_policy_id(self):
        registry = ToolRegistry()
        tool = _make_tool(identity="gmail.send_email", requires_approval=True)
        registry.register(tool)
        validator = _make_action_validator(allowlist=["gmail.send_email"])
        context = _make_context(org_id="org-1", ws_id="ws-1")
        request = ToolActionRequest(tool_identity="gmail.send_email")
        result = registry.validate_action(
            request=request, context=context, action_validator=validator
        )
        assert result.metadata["policy_id"] == "test-action-policy"
        assert result.metadata["tool_identity"] == "gmail.send_email"
