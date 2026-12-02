"""Run owned-schema real-API and mocked browser tests with bounded child lifetimes."""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import BinaryIO

import httpx

from tests.database import (
    _SCHEMA_NAME,
    UnsafeTestDatabaseError,
    _expected_server_binding,
    _test_database_url,
)

_ROOT = Path(__file__).resolve().parents[2]
_WINDOWS = sys.platform == "win32"
_REAL_SPECS = (
    "e2e/member-management.spec.ts",
    "e2e/memory-api.spec.ts",
    "e2e/work-api.spec.ts",
    "e2e/daily-api.spec.ts",
)
_MOCKED_SPECS = (
    "e2e/memory-controls.spec.ts",
    "e2e/work-controls.spec.ts",
    "e2e/approvals-controls.spec.ts",
)


class E2ERunnerError(RuntimeError):
    pass


def _require_free_port(port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            raise E2ERunnerError(
                "An E2E loopback port is already occupied; refusing to reuse it."
            ) from None


def _stop_child(process: subprocess.Popen[bytes]) -> None:
    if _WINDOWS:
        if process.poll() is None:
            try:
                process.send_signal(getattr(signal, "CTRL_BREAK_EVENT", 1))
            except OSError:
                process.terminate()
    else:
        try:
            getattr(os, "killpg")(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        if _WINDOWS:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=10,
            )
        else:
            try:
                getattr(os, "killpg")(process.pid, getattr(signal, "SIGKILL", 9))
            except ProcessLookupError:
                pass
        process.wait(timeout=5)
    finally:
        if not _WINDOWS:
            # A CLI can exit before its browser/worker descendants; its group is still owned.
            try:
                getattr(os, "killpg")(process.pid, getattr(signal, "SIGKILL", 9))
            except ProcessLookupError:
                pass


@contextmanager
def _child(
    command: list[str], *, cwd: Path, environment: dict[str, str], output: BinaryIO | None = None
) -> Iterator[subprocess.Popen[bytes]]:
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=environment,
        stdout=output,
        stderr=subprocess.STDOUT if output is not None else None,
        shell=False,
        start_new_session=not _WINDOWS,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if _WINDOWS else 0,
    )
    try:
        yield process
    finally:
        _stop_child(process)


def _wait_ready(
    process: subprocess.Popen[bytes], url: str, *, deadline: float, owned_api: bool
) -> None:
    with httpx.Client(timeout=1, trust_env=False, follow_redirects=False) as client:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise E2ERunnerError(
                    "An owned E2E server exited before readiness; inspect its artifact log."
                )
            try:
                response = client.get(url)
            except httpx.TransportError:
                response = None
            if response is not None and response.status_code == 200:
                if owned_api and (
                    not _SCHEMA_NAME.fullmatch(response.headers.get("x-actflow-test-schema", ""))
                    or response.headers.get("x-actflow-external-models") != "disabled"
                ):
                    raise E2ERunnerError(
                        "The API did not prove owned-schema, disabled-model execution."
                    )
                if process.poll() is not None:
                    raise E2ERunnerError(
                        "An owned E2E server exited during readiness verification."
                    )
                return
            time.sleep(0.25)
    raise E2ERunnerError("An owned E2E server exceeded its bounded readiness deadline.")


def run_e2e(*, api_port: int = 8001, web_port: int = 5174, timeout_seconds: int = 900) -> int:
    if not (1024 <= api_port <= 65535 and 1024 <= web_port <= 65535) or api_port == web_port:
        raise E2ERunnerError("Use distinct unprivileged loopback API and frontend ports.")
    if not 1 <= timeout_seconds <= 1800:
        raise E2ERunnerError("The E2E time budget must be between 1 and 1800 seconds.")
    if os.environ.get("E2E_CONTROLLED_API") != "1":
        raise E2ERunnerError("Explicit E2E_CONTROLLED_API=1 is required.")
    _test_database_url()
    _expected_server_binding()
    api_base = f"http://127.0.0.1:{api_port}/api/v1"
    web_base = f"http://127.0.0.1:{web_port}"
    expected_urls = {
        "E2E_API_BASE_URL": api_base,
        "VITE_API_BASE_URL": api_base,
        "E2E_WEB_BASE_URL": web_base,
        "FRONTEND_ORIGIN": web_base,
    }
    if any(os.environ.get(key, value) != value for key, value in expected_urls.items()):
        raise E2ERunnerError("Configured E2E URLs must match the owned loopback server ports.")
    node = shutil.which("node")
    frontend = _ROOT / "frontend"
    vite = frontend / "node_modules" / "vite" / "bin" / "vite.js"
    playwright = frontend / "node_modules" / "@playwright" / "test" / "cli.js"
    if node is None or not vite.is_file() or not playwright.is_file():
        raise E2ERunnerError("Install the existing frontend dependencies and Node before E2E.")
    _require_free_port(api_port)
    _require_free_port(web_port)
    environment = dict(os.environ)
    environment.update(expected_urls)
    environment["DATABASE_URL"] = "postgresql+asyncpg://test_disabled@127.0.0.1:1/test_disabled"
    environment["TESTING"] = "1"
    deadline = time.monotonic() + timeout_seconds
    artifacts = frontend / "test-results" / f"controlled-{uuid.uuid4().hex}"
    artifacts.mkdir(parents=True, exist_ok=False)
    print(f"Controlled E2E artifacts: {artifacts}", flush=True)
    with ExitStack() as stack:
        backend_log = stack.enter_context((artifacts / "_e2e_backend.log").open("xb"))
        frontend_log = stack.enter_context((artifacts / "_e2e_frontend.log").open("xb"))
        backend = stack.enter_context(
            _child(
                [sys.executable, "-m", "tests.e2e_server", "--port", str(api_port)],
                cwd=_ROOT / "backend",
                environment=environment,
                output=backend_log,
            )
        )
        # Direct Node CLIs avoid npm/batch-shell wrappers on both Windows and Linux.
        web = stack.enter_context(
            _child(
                [node, str(vite), "--host", "127.0.0.1", "--port", str(web_port), "--strictPort"],
                cwd=frontend,
                environment=environment,
                output=frontend_log,
            )
        )
        _wait_ready(
            backend,
            f"{api_base}/health",
            deadline=min(deadline, time.monotonic() + 90),
            owned_api=True,
        )
        _wait_ready(
            web,
            web_base,
            deadline=min(deadline, time.monotonic() + 60),
            owned_api=False,
        )
        for label, specs in (("real controlled API", _REAL_SPECS), ("mocked API", _MOCKED_SPECS)):
            if backend.poll() is not None or web.poll() is not None:
                raise E2ERunnerError("An owned E2E server stopped before the browser test phase.")
            print(f"Running Playwright cases against {label}.", flush=True)
            browser_output = artifacts / ("real" if specs is _REAL_SPECS else "mocked")
            with _child(
                [node, str(playwright), "test", *specs, "--output", str(browser_output)],
                cwd=frontend,
                environment=environment,
            ) as browser:
                try:
                    result = browser.wait(timeout=max(0, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    raise E2ERunnerError(
                        "Playwright exceeded the bounded E2E time budget."
                    ) from None
                if result != 0:
                    return result if result > 0 else 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-port", type=int, default=8001)
    parser.add_argument("--web-port", type=int, default=5174)
    parser.add_argument("--timeout-seconds", type=int, default=900)
    arguments = parser.parse_args()
    return run_e2e(
        api_port=arguments.api_port,
        web_port=arguments.web_port,
        timeout_seconds=arguments.timeout_seconds,
    )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (E2ERunnerError, UnsafeTestDatabaseError) as error:
        raise SystemExit(str(error)) from None
    except (OSError, subprocess.SubprocessError):
        raise SystemExit("Controlled E2E child operation failed; inspect artifact logs.") from None
