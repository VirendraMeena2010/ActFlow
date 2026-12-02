"""Unit tests for Langfuse observability integration.

Tests verify that Langfuse observer is a no-op when credentials are not
configured, and that all methods are safe to call without a Langfuse account.
"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.observability.langfuse import (
    LangfuseLangGraphHandler,
    LangfuseObserver,
    normalize_trace_id,
    observer,
)


class TestLangfuseObserver:
    def test_observer_is_noop_without_credentials(self) -> None:
        obs = LangfuseObserver()
        # Without LANGFUSE_PUBLIC_KEY, the observer should be disabled
        assert obs.enabled is False

    def test_create_trace_id_returns_string(self) -> None:
        obs = LangfuseObserver()
        trace_id = obs.create_trace_id()
        assert isinstance(trace_id, str)
        assert len(trace_id) > 0

    def test_trace_llm_call_is_noop(self) -> None:
        obs = LangfuseObserver()
        with obs.trace_llm_call(
            trace_id="test-trace",
            request_id="test-request",
            model="gpt-4o-mini",
            task_type="general",
        ) as span:
            span.update(foo="bar")
            span.end()
        # Should not raise even without credentials

    def test_record_llm_generation_is_noop(self) -> None:
        obs = LangfuseObserver()
        obs.record_llm_generation(
            trace_id="test-trace",
            request_id="test-request",
            model="gpt-4o-mini",
            input_tokens=10,
            output_tokens=5,
            total_tokens=15,
            latency_ms=100.0,
            provider="gpt-4o-mini",
        )
        # Should not raise

    def test_generation_content_requires_explicit_opt_in(self) -> None:
        client = MagicMock()
        obs = LangfuseObserver(client_factory=lambda: client)
        obs.record_llm_generation(
            trace_id=str(uuid4()),
            request_id="test-request",
            model="gpt-4o-mini",
            input_tokens=10,
            output_tokens=5,
            total_tokens=15,
            latency_ms=100.0,
            provider="openai",
            input_data=[{"role": "user", "content": "private prompt"}],
            output_data="private response",
        )
        call = client.start_observation.call_args.kwargs
        assert call["input"] is None
        assert call["output"] is None

        client.reset_mock()
        obs = LangfuseObserver(client_factory=lambda: client, capture_content=True)
        prompt = [{"role": "user", "content": "private prompt"}]
        obs.record_llm_generation(
            trace_id=str(uuid4()),
            request_id="test-request",
            model="gpt-4o-mini",
            input_tokens=10,
            output_tokens=5,
            total_tokens=15,
            latency_ms=100.0,
            provider="openai",
            input_data=prompt,
            output_data="private response",
        )
        call = client.start_observation.call_args.kwargs
        assert call["input"] == prompt
        assert call["output"] == "private response"

    def test_record_guardrail_decision_is_noop(self) -> None:
        obs = LangfuseObserver()
        obs.record_guardrail_decision(
            trace_id="test-trace",
            workflow="extraction",
            stage="input",
            policy_id="input_validation_policy",
            policy_version=1,
            decision="allow",
            violation_category=None,
        )
        # Should not raise

    def test_record_workflow_step_is_noop(self) -> None:
        obs = LangfuseObserver()
        obs.record_workflow_step(
            trace_id="test-trace",
            workflow="extraction",
            step="validate_input",
        )
        # Should not raise

    def test_flush_is_noop(self) -> None:
        obs = LangfuseObserver()
        obs.flush()
        # Should not raise

    def test_module_observer_exists(self) -> None:
        assert observer is not None
        assert hasattr(observer, "enabled")

    def test_sdk_is_lazy_and_never_authenticates_on_construction(self):
        factory = MagicMock()
        obs = LangfuseObserver(client_factory=factory)
        factory.assert_not_called()
        trace_id = obs.create_trace_id()
        assert len(trace_id) == 32
        factory.assert_not_called()
        obs.record_workflow_step(trace_id=trace_id, workflow="extraction", step="validate_input")
        factory.assert_called_once_with()
        factory.return_value.auth_check.assert_not_called()

    def test_workflow_metadata_drops_content_and_validation_inputs(self):
        client = MagicMock()
        obs = LangfuseObserver(client_factory=lambda: client)
        obs.record_workflow_step(
            trace_id=str(uuid4()),
            workflow="extraction",
            step="validate_output",
            input_metadata={
                "prompt": "confidential-marker",
                "validation_errors": [{"input": "confidential-marker"}],
                "request_id": str(uuid4()),
            },
            output_metadata={"item_count": 3, "response": "confidential-marker"},
        )
        call = client.start_observation.call_args.kwargs
        assert "confidential-marker" not in str(call)
        assert call["metadata"]["item_count"] == 3
        assert len(call["trace_context"]["trace_id"]) == 32
        asyncio.run(obs.shutdown())
        client.shutdown.assert_called_once_with()

    def test_configure_from_settings_without_credentials_disables(self) -> None:
        obs = LangfuseObserver()
        obs.configure_from_settings(
            public_key=None,
            secret_key=None,
            host="https://cloud.langfuse.com",
            enabled=True,
        )
        assert obs.enabled is False

    def test_configure_from_settings_with_credentials_is_lazy(self) -> None:
        obs = LangfuseObserver()
        obs.configure_from_settings(
            public_key="pk-test",
            secret_key="sk-test",
            host="https://cloud.langfuse.com",
            enabled=True,
        )
        assert obs.enabled is True
        assert obs._client is None  # lazy initialization

    def test_configure_from_settings_disabled_flag(self) -> None:
        obs = LangfuseObserver()
        obs.configure_from_settings(
            public_key="pk-test",
            secret_key="sk-test",
            host="https://cloud.langfuse.com",
            enabled=False,
        )
        assert obs.enabled is False


class TestLangfuseLangGraphHandler:
    def test_handler_is_noop_when_disabled(self) -> None:
        obs = LangfuseObserver()
        handler = LangfuseLangGraphHandler(obs)
        with patch.object(obs, "record_workflow_step") as record:
            handler.on_chain_start(serialized={}, inputs={})
            handler.on_tool_start(serialized={}, input_str="test")
        record.assert_not_called()
        assert obs.enabled is False

    def test_handler_methods_do_not_raise_when_disabled(self) -> None:
        obs = LangfuseObserver()
        handler = LangfuseLangGraphHandler(obs)
        # LangChain callback handlers are synchronous by contract; every method
        # must be a safe no-op while telemetry is disabled.
        handler.on_chain_start(serialized={}, inputs={})
        handler.on_chain_end(outputs={})
        handler.on_chain_error(error=ValueError("test"))
        handler.on_llm_start(serialized={}, prompts=["test"])
        handler.on_llm_end(response={})
        handler.on_llm_error(error=ValueError("test"))
        handler.on_tool_start(serialized={}, input_str="test")
        handler.on_tool_end(output="test")
        handler.on_tool_error(error=ValueError("test"))
        handler.on_agent_action(action=MagicMock())
        handler.on_agent_finish(finish=MagicMock())

    def test_handler_traces_metadata_only_when_enabled(self) -> None:
        client = MagicMock()
        obs = LangfuseObserver(client_factory=lambda: client)
        handler = LangfuseLangGraphHandler(obs)
        assert obs.enabled is True

        handler.on_chain_start(
            serialized={}, inputs={"secret": "confidential-marker"}, run_id="test-run-123"
        )
        handler.on_llm_start(
            serialized={}, prompts=["confidential-marker"], run_id="test-run-123"
        )
        handler.on_llm_end(response={}, run_id="test-run-123")
        handler.on_tool_start(
            serialized={},
            input_str="confidential-marker",
            run_id="test-run-123",
            name="test_tool",
        )
        handler.on_tool_end(output="confidential-marker", run_id="test-run-123")

        calls = [call.kwargs for call in client.start_observation.call_args_list]
        assert len(calls) == 5
        assert all(call["name"] == "workflow.step" for call in calls)
        assert all(len(call["trace_context"]["trace_id"]) == 32 for call in calls)
        assert [call["metadata"]["step"] for call in calls] == [
            "chain_start",
            "llm_start",
            "llm_end",
            "tool_start",
            "tool_end",
        ]
        assert calls[1]["metadata"]["prompt_count"] == 1
        # Identifier-valued metadata is hashed, never forwarded verbatim.
        assert calls[3]["metadata"]["tool_id"] == normalize_trace_id("test_tool")
        assert "confidential-marker" not in str(calls)
