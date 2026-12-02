from __future__ import annotations

import json
import subprocess
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from sqlalchemy.engine import make_url

from tests import ci_database, database, e2e_runner
from tests.database import UnsafeTestDatabaseError

_ID = "a" * 64
_VOLUME = "c" * 64
_SYSTEM_IDENTIFIER = "7705392031989266556"
_CI_URL = "postgresql+asyncpg://actflow:synthetic-ci-password@127.0.0.1:5432/actflow_test"


@pytest.fixture(autouse=True)
def clear_external_proof_and_browser_configuration(monkeypatch):
    for key in (
        database.EXPECTED_SERVER_ADDRESS_ENV,
        database.EXPECTED_SYSTEM_IDENTIFIER_ENV,
        "E2E_CONTROLLED_API",
        "E2E_API_BASE_URL",
        "E2E_WEB_BASE_URL",
        "VITE_API_BASE_URL",
        "FRONTEND_ORIGIN",
    ):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def fake_docker(monkeypatch):
    created = datetime.now(UTC).isoformat()
    documents = {
        "container": {
            "Id": _ID,
            "Created": created,
            "Image": "sha256:" + "b" * 64,
            "Config": {
                "Image": "postgres:16",
                "Entrypoint": ["docker-entrypoint.sh"],
                "Cmd": ["postgres"],
                "Env": [
                    "POSTGRES_USER=actflow",
                    "POSTGRES_PASSWORD=synthetic-ci-password",
                    "POSTGRES_DB=actflow_test",
                    "PGDATA=/var/lib/postgresql/data",
                ],
            },
            "State": {
                "Running": True,
                "Paused": False,
                "Restarting": False,
                "Health": {"Status": "healthy"},
            },
            "HostConfig": {
                "PortBindings": {"5432/tcp": [{"HostIp": "", "HostPort": "5432"}]},
                "Binds": None,
                "Mounts": None,
            },
            "NetworkSettings": {
                "Ports": {"5432/tcp": [{"HostIp": "0.0.0.0", "HostPort": "5432"}]},
                "Networks": {"job-network": {"IPAddress": "172.18.0.2"}},
            },
            "Mounts": [
                {
                    "Type": "volume",
                    "Name": _VOLUME,
                    "Destination": "/var/lib/postgresql/data",
                    "RW": True,
                }
            ],
        },
        "image": {"Id": "sha256:" + "b" * 64},
        "volume": {"Name": _VOLUME, "Driver": "local", "Options": None, "CreatedAt": created},
        "metadata": {
            "server_address": "172.18.0.2",
            "server_port": 5432,
            "database_name": "actflow_test",
            "user_name": "actflow",
            "server_version_num": 160006,
            "system_identifier": _SYSTEM_IDENTIFIER,
        },
    }
    calls = []

    def output(arguments, *, password=None):
        calls.append((arguments, password))
        if arguments[0] == "inspect":
            assert arguments == ["inspect", _ID]
            return json.dumps([documents["container"]])
        if arguments[0] in {"image", "volume"}:
            return json.dumps([documents[arguments[0]]])
        assert arguments[0] == "exec"
        return json.dumps(documents["metadata"])

    monkeypatch.setattr(ci_database, "_docker_output", output)
    return SimpleNamespace(documents=documents, calls=calls)


def test_verified_service_proof_uses_exact_metadata_and_read_only_query(fake_docker):
    binding = ci_database.verify_service(_ID, make_url(_CI_URL))
    assert binding == database.ServerBinding("172.18.0.2", _SYSTEM_IDENTIFIER)
    arguments, password = fake_docker.calls[-1]
    assert arguments[:6] == [
        "exec",
        "--env",
        "PGPASSWORD",
        "--env",
        "PGOPTIONS=-c default_transaction_read_only=on",
        _ID,
    ]
    assert password == "synthetic-ci-password"
    assert password not in " ".join(arguments)
    assert arguments[arguments.index("--host") + 1] == binding.address
    assert "pg_catalog.pg_control_system()" in arguments[-1]
    assert "SELECT" in arguments[-1] and "CREATE" not in arguments[-1]


def test_fresh_container_proof_does_not_depend_on_test_name_substring(fake_docker):
    environment = fake_docker.documents["container"]["Config"]["Env"]
    environment[2] = "POSTGRES_DB=fresh_ci"
    fake_docker.documents["metadata"]["database_name"] = "fresh_ci"
    assert (
        ci_database.verify_service(_ID, make_url(_CI_URL).set(database="fresh_ci")).address
        == "172.18.0.2"
    )


@pytest.mark.parametrize(
    "container_id", ["postgres", "a" * 12, "A" * 64, _ID + ";docker rm postgres"]
)
def test_container_name_partial_or_injected_id_is_rejected_before_inspection(
    monkeypatch, container_id
):
    docker = Mock(side_effect=AssertionError("No Docker call should be made."))
    monkeypatch.setattr(ci_database, "_docker_output", docker)
    with pytest.raises(UnsafeTestDatabaseError, match="exact full"):
        ci_database.verify_service(container_id, make_url(_CI_URL))
    docker.assert_not_called()


@pytest.mark.parametrize(
    ("document", "path", "value"),
    [
        ("container", ("Id",), "d" * 64),
        ("container", ("Image",), "sha256:" + "d" * 64),
        ("container", ("Config", "Image"), "postgres:18"),
        ("container", ("Config", "Cmd"), ["a-proxy"]),
        ("container", ("Config", "Env"), ["POSTGRES_USER=wrong-user"]),
        ("container", ("State", "Running"), False),
        ("container", ("State", "Health", "Status"), "unhealthy"),
        ("container", ("HostConfig", "Binds"), ["/production:/var/lib/postgresql/data"]),
        ("container", ("HostConfig", "PortBindings", "5432/tcp", 0, "HostPort"), "5555"),
        ("container", ("NetworkSettings", "Ports", "5432/tcp", 0, "HostPort"), "5555"),
        ("container", ("NetworkSettings", "Ports", "5432/tcp", 0, "HostIp"), "192.0.2.1"),
        ("container", ("NetworkSettings", "Networks"), {"first": {}, "second": {}}),
        ("container", ("NetworkSettings", "Networks", "job-network", "IPAddress"), "172.18.0.2/32"),
        ("container", ("Mounts", 0, "Name"), "persistent-production-volume"),
        ("container", ("Mounts", 0, "Type"), "bind"),
        ("volume", ("Driver",), "remote-storage"),
        ("volume", ("CreatedAt",), "2000-01-01T00:00:00+00:00"),
        ("metadata", ("server_address",), "172.18.0.3"),
        ("metadata", ("server_port",), 5555),
        ("metadata", ("database_name",), "another_database"),
        ("metadata", ("user_name",), "another_user"),
        ("metadata", ("server_version_num",), 180001),
        ("metadata", ("system_identifier",), "0"),
    ],
)
def test_wrong_container_storage_or_actual_metadata_fails_closed(
    fake_docker, document, path, value
):
    target = fake_docker.documents[document]
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(UnsafeTestDatabaseError) as error:
        ci_database.verify_service(_ID, make_url(_CI_URL))
    assert "synthetic-ci-password" not in str(error.value)


def test_stale_service_and_duplicate_environment_keys_are_rejected(fake_docker):
    fake_docker.documents["container"]["Created"] = (
        datetime.now(UTC) - timedelta(days=1)
    ).isoformat()
    with pytest.raises(UnsafeTestDatabaseError, match="fresh"):
        ci_database.verify_service(_ID, make_url(_CI_URL))
    fake_docker.documents["container"]["Created"] = datetime.now(UTC).isoformat()
    fake_docker.documents["container"]["Config"]["Env"].append("POSTGRES_DB=actflow_test")
    with pytest.raises(UnsafeTestDatabaseError, match="duplicate"):
        ci_database.verify_service(_ID, make_url(_CI_URL))


def test_preflight_exports_only_verified_pair_not_credentials(
    fake_docker, monkeypatch, tmp_path, capsys
):
    environment_file = tmp_path / "ci_env"
    environment_file.write_text("", encoding="utf-8")
    monkeypatch.setenv("GITHUB_ENV", str(environment_file))
    monkeypatch.setenv(ci_database.CONTAINER_ID_ENV, _ID)
    monkeypatch.setenv(database.DATABASE_URL_ENV, _CI_URL)
    ci_database.main()
    assert environment_file.read_text(encoding="utf-8") == (
        f"{database.EXPECTED_SERVER_ADDRESS_ENV}=172.18.0.2\n"
        f"{database.EXPECTED_SYSTEM_IDENTIFIER_ENV}={_SYSTEM_IDENTIFIER}\n"
    )
    assert "synthetic-ci-password" not in capsys.readouterr().out


def test_failed_preflight_does_not_export_a_partial_proof(fake_docker, monkeypatch, tmp_path):
    environment_file = tmp_path / "ci_env"
    environment_file.write_text("", encoding="utf-8")
    monkeypatch.setenv("GITHUB_ENV", str(environment_file))
    monkeypatch.setenv(ci_database.CONTAINER_ID_ENV, _ID)
    monkeypatch.setenv(database.DATABASE_URL_ENV, _CI_URL)
    fake_docker.documents["metadata"]["server_address"] = "172.18.0.3"
    with pytest.raises(UnsafeTestDatabaseError):
        ci_database.main()
    assert environment_file.read_text(encoding="utf-8") == ""


def test_docker_command_uses_local_daemon_and_does_not_expose_password(monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "ssh://production")
    monkeypatch.setenv("DOCKER_CONTEXT", "production")
    run = Mock(return_value=SimpleNamespace(stdout="metadata"))
    monkeypatch.setattr(ci_database.subprocess, "run", run)
    assert (
        ci_database._docker_output(["inspect", _ID], password="synthetic-ci-password") == "metadata"
    )
    (arguments,) = run.call_args.args
    assert arguments[0:2] == ["docker", "--host"]
    assert arguments[2].startswith(("unix://", "npipe:"))
    assert "synthetic-ci-password" not in " ".join(arguments)
    assert "DOCKER_HOST" not in run.call_args.kwargs["env"]
    assert "DOCKER_CONTEXT" not in run.call_args.kwargs["env"]


def test_docker_failure_diagnostics_do_not_dump_captured_credentials(monkeypatch):
    run = Mock(
        side_effect=subprocess.CalledProcessError(1, "docker", output="synthetic-ci-password")
    )
    monkeypatch.setattr(ci_database.subprocess, "run", run)
    with pytest.raises(UnsafeTestDatabaseError) as error:
        ci_database._docker_output(["inspect", _ID])
    assert "synthetic-ci-password" not in str(error.value)


@pytest.fixture
def fake_e2e(monkeypatch, tmp_path):
    monkeypatch.setattr(e2e_runner, "_ROOT", tmp_path)
    monkeypatch.setenv(database.DATABASE_URL_ENV, _CI_URL)
    monkeypatch.setenv("E2E_CONTROLLED_API", "1")
    frontend = tmp_path / "frontend"
    for relative in ("node_modules/vite/bin/vite.js", "node_modules/@playwright/test/cli.js"):
        file = frontend / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("", encoding="utf-8")
    monkeypatch.setattr(e2e_runner.shutil, "which", lambda executable: "/fake/node")
    state = SimpleNamespace(
        started=[], stopped=[], ports=[], readiness=[], result=0, fail_ready=False, timeout=False
    )
    monkeypatch.setattr(e2e_runner, "_require_free_port", state.ports.append)

    @contextmanager
    def child(command, *, cwd, environment, output=None):
        if "tests.e2e_server" in command:
            label = "backend"
        elif command[1].endswith("vite.js"):
            label = "frontend"
        elif "e2e/memory-api.spec.ts" in command:
            label = "real"
        else:
            label = "mocked"
        process = Mock()
        process.poll.return_value = None
        process.wait.return_value = state.result if label == "real" else 0
        if state.timeout and label == "real":
            process.wait.side_effect = subprocess.TimeoutExpired(command, 1)
        state.started.append((label, command, environment.copy()))
        try:
            yield process
        finally:
            state.stopped.append(label)

    def ready(process, url, *, deadline, owned_api):
        state.readiness.append((url, owned_api))
        if state.fail_ready:
            raise e2e_runner.E2ERunnerError("Readiness failed.")

    monkeypatch.setattr(e2e_runner, "_child", child)
    monkeypatch.setattr(e2e_runner, "_wait_ready", ready)
    return state


def test_e2e_runs_controlled_server_and_separate_browser_phases_and_closes_all_children(fake_e2e):
    assert e2e_runner.run_e2e() == 0
    assert fake_e2e.ports == [8001, 5174]
    assert [label for label, _, _ in fake_e2e.started] == ["backend", "frontend", "real", "mocked"]
    assert fake_e2e.stopped == ["real", "mocked", "frontend", "backend"]
    assert fake_e2e.readiness == [
        ("http://127.0.0.1:8001/api/v1/health", True),
        ("http://127.0.0.1:5174", False),
    ]
    for _, _, environment in fake_e2e.started:
        assert environment["E2E_CONTROLLED_API"] == "1"
        assert environment["DATABASE_URL"].endswith(":1/test_disabled")
        assert environment["VITE_API_BASE_URL"] == "http://127.0.0.1:8001/api/v1"


def test_e2e_preserves_prior_logs_and_uses_distinct_run_artifacts(fake_e2e):
    root = e2e_runner._ROOT
    for name in ("_e2e_backend.log", "_e2e_frontend.log"):
        (root / name).write_bytes(b"prior diagnostic evidence")
    prior = root / "frontend" / "test-results" / "prior-run"
    prior.mkdir(parents=True)
    (prior / "evidence.txt").write_bytes(b"prior browser evidence")

    for _ in range(2):
        assert e2e_runner.run_e2e() == 0
    for name in ("_e2e_backend.log", "_e2e_frontend.log"):
        assert (root / name).read_bytes() == b"prior diagnostic evidence"
    assert (prior / "evidence.txt").read_bytes() == b"prior browser evidence"
    runs = list((root / "frontend" / "test-results").glob("controlled-*"))
    assert len(runs) == 2
    for run in runs:
        assert (run / "_e2e_backend.log").is_file()
        assert (run / "_e2e_frontend.log").is_file()
    outputs = []
    for label, arguments, _ in fake_e2e.started:
        if label in {"real", "mocked"}:
            assert "--output" in arguments
            outputs.append(arguments[arguments.index("--output") + 1])
        if label == "real":
            assert "e2e/daily-api.spec.ts" in arguments
    assert len(set(outputs)) == 4


@pytest.mark.parametrize("failure", ["readiness", "browser", "timeout"])
def test_e2e_failure_paths_still_close_owned_servers(fake_e2e, failure):
    if failure == "readiness":
        fake_e2e.fail_ready = True
    elif failure == "browser":
        fake_e2e.result = 1
    else:
        fake_e2e.timeout = True
    if failure == "browser":
        assert e2e_runner.run_e2e() == 1
    else:
        with pytest.raises(e2e_runner.E2ERunnerError):
            e2e_runner.run_e2e()
    assert fake_e2e.stopped[-2:] == ["frontend", "backend"]
    assert not any(label == "mocked" for label, _, _ in fake_e2e.started)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("E2E_CONTROLLED_API", "0"),
        ("E2E_API_BASE_URL", "https://production.example/api/v1"),
        ("VITE_API_BASE_URL", "http://127.0.0.1:8001"),
    ],
)
def test_e2e_requires_explicit_controlled_flag_and_consistent_local_urls(
    fake_e2e, monkeypatch, key, value
):
    monkeypatch.setenv(key, value)
    with pytest.raises(e2e_runner.E2ERunnerError):
        e2e_runner.run_e2e()
    assert fake_e2e.started == []


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"x-actflow-test-schema": "public", "x-actflow-external-models": "disabled"},
        {
            "x-actflow-test-schema": "actflow_test_" + "a" * 32,
            "x-actflow-external-models": "enabled",
        },
    ],
)
def test_e2e_readiness_rejects_unowned_or_live_model_api_before_mutations(monkeypatch, headers):
    client = Mock()
    client.get.return_value = httpx.Response(200, headers=headers)
    manager = Mock()
    manager.__enter__ = Mock(return_value=client)
    manager.__exit__ = Mock(return_value=False)
    create_client = Mock(return_value=manager)
    monkeypatch.setattr(e2e_runner.httpx, "Client", create_client)
    monkeypatch.setattr(e2e_runner.time, "monotonic", lambda: 0)
    process = Mock()
    process.poll.return_value = None
    with pytest.raises(e2e_runner.E2ERunnerError, match="did not prove"):
        e2e_runner._wait_ready(
            process, "http://127.0.0.1:8001/api/v1/health", deadline=1, owned_api=True
        )
    assert create_client.call_args.kwargs["trust_env"] is False
    assert create_client.call_args.kwargs["follow_redirects"] is False


def test_e2e_child_context_uses_no_shell_and_disposes_on_exception(monkeypatch):
    process = Mock()
    create_process = Mock(return_value=process)
    stop = Mock()
    monkeypatch.setattr(e2e_runner.subprocess, "Popen", create_process)
    monkeypatch.setattr(e2e_runner, "_stop_child", stop)
    with pytest.raises(RuntimeError):
        with e2e_runner._child(["python", "controlled-child"], cwd=Path("."), environment={}):
            raise RuntimeError("Test failed.")
    assert create_process.call_args.kwargs["shell"] is False
    assert create_process.call_args.kwargs["start_new_session"] is not e2e_runner._WINDOWS
    stop.assert_called_once_with(process)


def test_posix_cleanup_kills_only_owned_process_group_after_bounded_grace(monkeypatch):
    monkeypatch.setattr(e2e_runner, "_WINDOWS", False)
    monkeypatch.setattr(e2e_runner.signal, "SIGKILL", 9, raising=False)
    kill_group = Mock()
    monkeypatch.setattr(e2e_runner.os, "killpg", kill_group, raising=False)
    process = Mock(pid=12345)
    process.wait.side_effect = [subprocess.TimeoutExpired("child", 10), 0]
    e2e_runner._stop_child(process)
    assert kill_group.call_args_list[0].args == (12345, e2e_runner.signal.SIGTERM)
    assert all(call.args[0] == 12345 for call in kill_group.call_args_list)
    assert process.wait.call_args_list[0].kwargs == {"timeout": 10}
    assert process.wait.call_args_list[1].kwargs == {"timeout": 5}


def test_windows_cleanup_uses_owned_pid_tree_after_bounded_grace(monkeypatch):
    monkeypatch.setattr(e2e_runner, "_WINDOWS", True)
    run = Mock()
    monkeypatch.setattr(e2e_runner.subprocess, "run", run)
    process = Mock(pid=12345)
    process.poll.return_value = None
    process.wait.side_effect = [subprocess.TimeoutExpired("child", 10), 0]
    e2e_runner._stop_child(process)
    assert run.call_args.args[0] == ["taskkill", "/PID", "12345", "/T", "/F"]
    assert run.call_args.kwargs["timeout"] == 10
    assert process.wait.call_args.kwargs["timeout"] == 5


def test_ci_workflow_requires_verified_service_and_blocking_checks_without_public_ddl():
    workflow = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
    assert workflow.count("image: postgres:16") == 2
    assert (
        workflow.count("ACTFLOW_TEST_POSTGRES_CONTAINER_ID: ${{ job.services.postgres.id }}") == 2
    )
    assert workflow.count("ACTFLOW_TEST_DATABASE_URL:") == 2
    assert 'E2E_CONTROLLED_API: "1"' in workflow
    assert "continue-on-error" not in workflow
    assert "alembic upgrade" not in workflow and "alembic check" not in workflow
    assert "uvicorn app.main" not in workflow
    assert "<<'PY'" not in workflow and "cd frontend" not in workflow
    assert "python -m tests.e2e_runner" in workflow
    assert "frontend/test-results/" in workflow and "_e2e_backend.log" in workflow
