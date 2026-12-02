"""Regression tests for the offline runner's home-directory independence (NX-04-02).

The guarded runner is the project's primary verification instrument. Importing
the application pulls in SDKs that resolve ``Path.home()`` at import time, so a
shell without HOME/USERPROFILE used to abort the entire offline run before a
single test was collected. These tests pin the neutral-fallback behaviour while
asserting that the runner's environment guards are unchanged.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from tests.offline import existing_home, offline_environment, offline_scratch_directory


def test_existing_home_detects_missing_and_empty_values():
    assert existing_home({}) is None
    assert existing_home({"HOME": "", "USERPROFILE": ""}) is None
    assert existing_home({"HOME": "   ", "USERPROFILE": "\t"}) is None


def test_existing_home_prefers_a_user_provided_value():
    assert existing_home({"HOME": "/home/person"}) == "/home/person"
    assert existing_home({"USERPROFILE": "C:/Users/person"}) == "C:/Users/person"
    assert existing_home({"HOME": "", "USERPROFILE": "C:/Users/person"}) == "C:/Users/person"


def test_scratch_directory_lives_under_the_system_temp_directory():
    directory = offline_scratch_directory()
    assert directory.is_dir()
    assert Path(tempfile.gettempdir()).resolve() in directory.resolve().parents


def test_environment_supplies_a_home_when_both_variables_are_missing():
    environment = offline_environment({})
    assert environment["HOME"] == environment["USERPROFILE"]
    assert environment["HOME"].strip()
    assert Path(environment["HOME"]) == offline_scratch_directory()
    assert environment["TEMP"] == str(offline_scratch_directory())
    assert environment["TMP"] == environment["TEMP"]


def test_environment_preserves_a_user_provided_home():
    assert offline_environment({"HOME": "/home/person"})["HOME"] == "/home/person"
    assert (
        offline_environment({"USERPROFILE": "C:/Users/person"})["USERPROFILE"]
        == "C:/Users/person"
    )


def test_environment_is_independent_of_the_current_process_environment():
    before = dict(__import__("os").environ)
    offline_environment({})
    assert dict(__import__("os").environ) == before


def test_environment_never_inherits_credentials():
    environment = offline_environment(
        {
            "DATABASE_URL": "postgresql://user:password@host/db",
            "REDIS_URL": "redis://user:password@host:6379/0",
            "JWT_SECRET_KEY": "a-real-secret",
            "LLM_OPENAI_API_KEY": "sk-live-value",
        }
    )
    assert environment["DATABASE_URL"] == "postgresql+asyncpg://offline@127.0.0.1:1/disabled"
    assert environment["REDIS_URL"] == "redis://127.0.0.1:1/0"
    assert environment["JWT_SECRET_KEY"] == "offline-test-signing-key-not-for-production"
    assert environment["LLM_OPENAI_API_KEY"] == ""
    assert "sk-live-value" not in str(environment)
    assert "a-real-secret" not in str(environment)


def test_environment_keeps_every_existing_guard():
    environment = offline_environment({})
    assert environment["TESTING"] == "1"
    assert environment["ACTFLOW_OFFLINE_TESTS"] == "1"
    assert environment["ACTFLOW_ENV_FILE_DISABLED"] == "1"
    assert environment["REDIS_ENABLED"] == "false"
    assert environment["LANGFUSE_TRACING_ENABLED"] == "false"
    assert environment["OTEL_SDK_DISABLED"] == "true"
    assert environment["RAGAS_DO_NOT_TRACK"] == "true"
    assert environment["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"
