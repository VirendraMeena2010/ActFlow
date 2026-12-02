"""Explicit offline pytest bootstrap. Run with Python -I -S -B, never a live service.

Only reviewed database-free files are collected. Integration suites remain intact
and are excluded before import; blocked I/O cannot become a silently passing test.
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import os
import socket
import subprocess
import sys
import tempfile
import threading
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
SAFE_FILES = {
    "test_security.py",
    "test_phase1_authorization.py",
    "test_db_health_diagnostics.py",
    "test_database_safety.py",
    "test_ci_infrastructure.py",
    "test_workspace_membership_service.py",
    "test_organization_lifecycle.py",
    "test_access_security.py",
    "test_migration_static.py",
    "test_auth_service_unit.py",
    "test_work_assignment_unit.py",
    "test_runtime_security_unit.py",
    "test_source_safety_static.py",
    "test_tool_registry.py",
    "test_email_classification.py",
    "test_action_lifecycle.py",
    "test_action_reconciliation.py",
    "test_offline_bootstrap.py",
    "test_email_sync.py",
    "test_email_intelligence.py",
    "test_notifications.py",
    "test_email_action_extraction.py",
    "test_memory_evaluation.py",
    "test_scheduled_workflows.py",
    "test_checkpointer.py",
    "test_conversation_scope_unit.py",
    "memory/test_validation.py",
    "memory/test_embeddings.py",
    "memory/test_context.py",
    "memory/test_scope_authorization.py",
    "work/test_validation.py",
    "daily/test_dates.py",
    "daily/test_service.py",
    "context/test_relevance.py",
    "context/test_service.py",
    "context/test_conversation_integration.py",
    "context/test_generation.py",
    "extraction/test_extraction_unit.py",
    "evaluation/test_ragas.py",
    "llm/test_gateway.py",
    "llm/test_litellm_gateway.py",
    "llm/test_litellm_provider_integration.py",
    "llm/test_langchain_integration.py",
    "llm/test_langgraph_workflows.py",
    "guardrails/test_policy.py",
    "guardrails/test_guardrails_ai.py",
    "observability/test_langfuse.py",
    "security/test_security_observability.py",
    "security/test_google_oauth.py",
    "security/test_google_scope_unit.py",
    "security/test_integration_security.py",
}
MIXED_FILES = {
    "infrastructure/test_connections.py": {
        "test_dotenv_loading_is_explicitly_disabled",
        "test_real_async_pool_selection_and_limits_without_connecting",
        "test_redis_failed_startup_recovers_without_leaking_pools_or_credentials",
        "test_namespaces_are_canonical_and_cannot_expand_bulk_deletion",
        "test_cache_expiration_is_bounded",
        "test_json_queue_serialization_is_safe_and_does_not_export_exception_content",
        "test_queue_facade_reuses_the_same_redis_pool",
    },
    "infrastructure/test_postgres_integration.py": {"test_alembic_single_head"},
    "background/test_arq_integration.py": {"test_process_extraction_job_is_registered"},
    "security/test_google_integration_verification.py": None,
}
LIVE_GOOGLE_TESTS = {
    "test_oauth_state_storage_one_time_consumption_real_redis",
    "test_oauth_state_rejects_wrong_state_and_missing",
    "test_oauth_state_concurrent_callbacks_only_one_succeeds",
}
violations: list[str] = []
_internal_ipc = threading.local()


class OfflineViolation(AssertionError):
    pass


def _deny(category: str) -> Any:
    frame = sys._getframe(1)
    locations = []
    for _ in range(8):
        if frame is None:
            break
        locations.append(
            f"{Path(frame.f_code.co_filename).name}:{frame.f_lineno}:{frame.f_code.co_name}"
        )
        frame = frame.f_back
    violations.append(f"{category}: {' <- '.join(locations)}")
    raise OfflineViolation(f"Offline verification refused {category}; no connection was made")


def _blocked(*args: Any, **kwargs: Any) -> Any:
    return _deny("external I/O")


def _guard_socket(method: Any) -> Any:
    def guarded(*args: Any, **kwargs: Any) -> Any:
        if getattr(_internal_ipc, "allowed", False):
            return method(*args, **kwargs)
        return _deny("network I/O")

    return guarded


class _GuardrailsConfigLoader(importlib.abc.Loader):
    def __init__(self, original: Any) -> None:
        self.original = original

    def create_module(self, spec: Any) -> ModuleType | None:
        creator = getattr(self.original, "create_module", None)
        return creator(spec) if creator else None

    def exec_module(self, module: ModuleType) -> None:
        self.original.exec_module(module)
        rc = getattr(module, "RC")
        rc.load = classmethod(
            lambda cls, *args, **kwargs: cls(enable_metrics=False, use_remote_inferencing=False)
        )


class _GuardrailsConfigFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname: str, path: Any, target: Any = None) -> Any:
        if fullname != "guardrails.classes.rc":
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec and spec.loader:
            spec.loader = _GuardrailsConfigLoader(spec.loader)
        return spec


def offline_scratch_directory() -> Path:
    """A neutral scratch directory that never depends on a user profile."""
    directory = Path(tempfile.gettempdir()) / "actflow-offline"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def existing_home(environ: Mapping[str, str]) -> str | None:
    """Return the caller's home directory, or None when it is absent or empty."""
    for key in ("HOME", "USERPROFILE"):
        value = (environ.get(key) or "").strip()
        if value:
            return value
    return None


def offline_environment(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return the guarded runner's environment without requiring a home directory.

    Importing the application pulls in SDKs (logfire, guardrails) that resolve
    ``Path.home()`` while importing. A stripped-down shell exports neither HOME
    nor USERPROFILE, which aborts the whole guarded run before collection. A
    neutral directory under the system temp directory is used only in that case;
    a caller-provided home is preserved untouched.

    This function is pure with respect to the process environment: it reports the
    values to apply and never mutates ``os.environ`` itself.
    """
    source = os.environ if environ is None else environ
    scratch = offline_scratch_directory()
    home = existing_home(source) or str(scratch)
    return {
        "HOME": home,
        "USERPROFILE": home,
        "TEMP": str(scratch),
        "TMP": str(scratch),
        "ACTFLOW_ENV_FILE_DISABLED": "1",
        "ACTFLOW_OFFLINE_TESTS": "1",
        "TESTING": "1",
        "JWT_SECRET_KEY": "offline-test-signing-key-not-for-production",
        "DATABASE_URL": "postgresql+asyncpg://offline@127.0.0.1:1/disabled",
        "REDIS_URL": "redis://127.0.0.1:1/0",
        "REDIS_ENABLED": "false",
        "LLM_OPENAI_API_KEY": "",
        "LITELLM_MODE": "PRODUCTION",
        "LITELLM_LOCAL_MODEL_COST_MAP": "true",
        "LANGFUSE_TRACING_ENABLED": "false",
        "LANGSMITH_TRACING": "false",
        "LANGCHAIN_TRACING_V2": "false",
        "OTEL_SDK_DISABLED": "true",
        "OTEL_TRACES_EXPORTER": "none",
        "OTEL_METRICS_EXPORTER": "none",
        "RAGAS_DO_NOT_TRACK": "true",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    }


def prepare() -> None:
    # The environment is stripped below, so an existing home must be captured first.
    environment = offline_environment(os.environ)
    # Retain only OS-required values; inherited database/provider credentials never reach tests.
    system = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    os.environ.clear()
    os.environ.update(system)
    os.environ.update(environment)
    sys.path[:0] = [str(ROOT), str(ROOT.parent / ".venv" / "Lib" / "site-packages")]

    # urllib3 otherwise binds an IPv6 socket at import to probe host capabilities.
    socket.has_ipv6 = False
    original_pair = socket.socketpair

    def internal_pair(*args: Any, **kwargs: Any) -> Any:
        previous = getattr(_internal_ipc, "allowed", False)
        _internal_ipc.allowed = True
        try:
            return original_pair(*args, **kwargs)
        finally:
            _internal_ipc.allowed = previous

    socket.socketpair = internal_pair
    for name in ("connect", "connect_ex", "sendto", "bind", "listen", "accept"):
        setattr(socket.socket, name, _guard_socket(getattr(socket.socket, name)))
    socket.create_connection = _blocked
    socket.getaddrinfo = _guard_socket(socket.getaddrinfo)
    socket.gethostbyname = _blocked

    import _sqlite3
    import asyncio
    import sqlite3

    import dotenv
    import dotenv.main
    from sqlalchemy.engine import Engine

    class BlockedPopen(subprocess.Popen):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            _deny("process launch")

    subprocess.Popen = BlockedPopen

    async def async_blocked(*args: Any, **kwargs: Any) -> Any:
        return _blocked()

    asyncio.BaseEventLoop.create_connection = async_blocked
    asyncio.BaseEventLoop.create_datagram_endpoint = async_blocked
    Engine.connect = _blocked
    Engine.raw_connection = _blocked
    sqlite3.connect = _blocked
    _sqlite3.connect = _blocked
    for module in (dotenv, dotenv.main):
        module.load_dotenv = lambda *args, **kwargs: False
        module.find_dotenv = lambda *args, **kwargs: ""
        module.dotenv_values = lambda *args, **kwargs: {}
    sys.meta_path.insert(0, _GuardrailsConfigFinder())

    # Socket guards already block network/DB connections at the transport layer.

    # Register the audit hook only after imports complete, so that SQLAlchemy
    # and other stdlib imports can legitimately launch processes on startup.
    def audit(event: str, arguments: tuple[Any, ...]) -> None:
        if event == "open" and arguments and isinstance(arguments[0], (str, bytes, os.PathLike)):
            name = Path(os.fsdecode(arguments[0])).name.lower()
            if name.startswith(".env") or name.endswith(".env"):
                _deny("protected dotenv-file access")
        if event in {"subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.startfile"}:
            _deny("process launch")

    sys.addaudithook(audit)


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(TESTS).as_posix()
    except ValueError:
        return ""


class OfflinePlugin:
    def __init__(self) -> None:
        self.excluded: set[str] = set()

    def pytest_addoption(self, parser: Any) -> None:
        parser.addoption("--no-database", action="store_true", help="Reviewed offline tests only")

    def pytest_ignore_collect(self, collection_path: Path, config: Any) -> bool | None:
        name = _relative(collection_path)
        if collection_path.name.startswith("test_") and collection_path.suffix == ".py":
            if name not in SAFE_FILES and name not in MIXED_FILES:
                self.excluded.add(name)
                return True
        return None

    def pytest_collection_modifyitems(self, config: Any, items: list[Any]) -> None:
        keep, excluded = [], []
        for item in items:
            name, function = _relative(item.path), item.originalname or item.name.split("[")[0]
            allowed = name in SAFE_FILES
            if name in MIXED_FILES:
                functions = MIXED_FILES[name]
                allowed = (
                    function in functions
                    if functions is not None
                    else function not in LIVE_GOOGLE_TESTS
                )
            if "database_engine" in item.fixturenames:
                allowed = False
            (keep if allowed else excluded).append(item)
        items[:] = keep
        config.hook.pytest_deselected(items=excluded)

    def pytest_sessionfinish(self, session: Any, exitstatus: int) -> None:
        if violations:
            session.exitstatus = 1

    def pytest_terminal_summary(self, terminalreporter: Any) -> None:
        terminalreporter.write_line(
            f"Offline boundaries: {len(self.excluded)} unreviewed/live-service files "
            "excluded before import; "
            f"{len(violations)} blocked I/O violations."
        )
        for violation in violations:
            terminalreporter.write_line(
                f"Blocked offline operation (no arguments/values logged): {violation}"
            )


def main() -> int:
    prepare()
    if "--typecheck" in sys.argv[1:]:
        from mypy import api

        result, errors, status = api.run(
            [
                "--config-file",
                str(ROOT / "pyproject.toml"),
                "--python-executable",
                sys.executable,
                "--cache-dir",
                str(offline_scratch_directory() / "actflow-mypy"),
                str(ROOT / "app"),
            ]
        )
        print(result, end="")
        print(errors, end="", file=sys.stderr)
        for violation in violations:
            print(f"Blocked offline operation (no arguments/values logged): {violation}")
        return 1 if violations else status
    import pytest

    arguments = sys.argv[1:]
    for argument in arguments:
        if argument.endswith(".py") or ".py::" in argument:
            candidate = Path(argument.split("::")[0])
            if not candidate.is_absolute():
                candidate = ROOT / candidate
            if _relative(candidate) not in SAFE_FILES | MIXED_FILES.keys():
                print("Refused an unreviewed test file; no test module was imported.")
                return 2
    if not arguments:
        arguments = ["tests"]
    return int(
        pytest.main(
            [
                "-c",
                str(ROOT / "pyproject.toml"),
                "--confcutdir",
                str(ROOT),
                "--disable-plugin-autoload",
                "--no-database",
                "-p",
                "no:cacheprovider",
                "-o",
                "addopts=",
                "--assert=plain",
                "--tb=short",
                "--show-capture=no",
                *arguments,
            ],
            plugins=[OfflinePlugin()],
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
