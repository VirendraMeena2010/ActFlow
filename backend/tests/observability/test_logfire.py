"""Unit tests for Logfire backend observability integration.

Tests verify that Logfire observer is a no-op when credentials are not
configured, and that all instrumentation methods are safe to call.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from app.observability.logfire import (
    LogfireObserver,
    observer,
    safe_attributes,
)


class TestLogfireObserver:
    def test_observer_is_disabled_without_credentials(self) -> None:
        obs = LogfireObserver()
        assert obs.enabled is False

    def test_configure_from_settings_without_token_disables(self) -> None:
        obs = LogfireObserver()
        obs.configure_from_settings(
            service_name="test",
            environment="test",
            token=None,
            enabled=True,
        )
        assert obs.enabled is False

    def test_configure_from_settings_disabled_flag(self) -> None:
        obs = LogfireObserver()
        obs.configure_from_settings(
            service_name="test",
            environment="test",
            token="test-token",
            enabled=False,
        )
        assert obs.enabled is False

    def test_instrument_fastapi_when_disabled_is_noop(self) -> None:
        obs = LogfireObserver()
        app = MagicMock()
        obs.instrument_fastapi(app)  # Should not raise

    def test_instrument_sqlalchemy_when_disabled_is_noop(self) -> None:
        obs = LogfireObserver()
        engine = MagicMock()
        obs.instrument_sqlalchemy(engine)  # Should not raise

    def test_instrument_httpx_when_disabled_is_noop(self) -> None:
        obs = LogfireObserver()
        obs.instrument_httpx()  # Should not raise

    def test_log_exception_when_disabled_is_noop(self) -> None:
        obs = LogfireObserver()
        obs.log_exception(exc=ValueError("test"), attributes={"key": "value"})  # Should not raise

    def test_log_background_job_when_disabled_is_noop(self) -> None:
        obs = LogfireObserver()
        obs.log_background_job(job_name="test_job", status="completed")  # Should not raise

    def test_flush_when_disabled_is_noop(self) -> None:
        obs = LogfireObserver()
        obs.flush()  # Should not raise

    def test_shutdown_when_disabled_is_noop(self) -> None:
        obs = LogfireObserver()
        obs.shutdown()  # Should not raise

    def test_module_observer_exists(self) -> None:
        assert observer is not None


class TestSafeAttributes:
    def test_drops_non_allowlisted_keys(self) -> None:
        result = safe_attributes(
            {
                "http.method": "GET",
                "secret_key": "should-be-dropped",
                "http.status_code": 200,
                "password": "should-be-dropped",
            }
        )
        assert "http.method" in result
        assert "http.status_code" in result
        assert "secret_key" not in result
        assert "password" not in result

    def test_truncates_long_strings(self) -> None:
        long_str = "x" * 300
        result = safe_attributes({"http.route": long_str})
        assert len(result["http.route"]) <= 256
        assert result["http.route"].endswith("...")

    def test_preserves_allowlisted_types(self) -> None:
        result = safe_attributes(
            {
                "http.method": "GET",
                "http.status_code": 200,
                "job.duration_ms": 150.5,
                "error.type": "ValueError",
            }
        )
        assert result["http.method"] == "GET"
        assert result["http.status_code"] == 200
        assert result["job.duration_ms"] == 150.5
        assert result["error.type"] == "ValueError"

    def test_none_input_returns_empty_dict(self) -> None:
        result = safe_attributes(None)
        assert result == {}
