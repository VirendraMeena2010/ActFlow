"""Bind database tests to the exact fresh PostgreSQL service supplied by CI."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.engine import URL

from tests.database import (
    EXPECTED_SERVER_ADDRESS_ENV,
    EXPECTED_SYSTEM_IDENTIFIER_ENV,
    ServerBinding,
    UnsafeTestDatabaseError,
    _expected_server_binding,
    _loopback_address,
    _parse_server_binding,
    _test_database_url,
)

CONTAINER_ID_ENV = "ACTFLOW_TEST_POSTGRES_CONTAINER_ID"
_DOCKER_ID = re.compile(r"[0-9a-f]{64}\Z")
_SERVICE_QUERY = """
SELECT pg_catalog.json_build_object(
    'server_address', pg_catalog.host(pg_catalog.inet_server_addr()),
    'server_port', pg_catalog.inet_server_port(),
    'system_identifier', (SELECT system_identifier::text FROM pg_catalog.pg_control_system()),
    'database_name', current_database(),
    'user_name', current_user,
    'server_version_num', current_setting('server_version_num')::integer
)::text
"""


def _docker_output(arguments: list[str], *, password: str | None = None) -> str:
    # Ignore Docker contexts/remote-daemon credentials; inspect only the local job daemon.
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"}
    }
    if password is not None:
        environment["PGPASSWORD"] = password
    endpoint = (
        "npipe:////./pipe/docker_engine" if os.name == "nt" else "unix:///var/run/docker.sock"
    )
    try:
        result = subprocess.run(
            ["docker", "--host", endpoint, *arguments],
            env=environment,
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        raise UnsafeTestDatabaseError("Read-only local Docker verification failed.") from None
    return result.stdout


def _docker_object(arguments: list[str]) -> dict[str, Any]:
    try:
        objects = json.loads(_docker_output(arguments))
    except (ValueError, TypeError):
        raise UnsafeTestDatabaseError("Docker did not return valid inspection metadata.") from None
    if not isinstance(objects, list) or len(objects) != 1 or not isinstance(objects[0], dict):
        raise UnsafeTestDatabaseError("Docker inspection must identify exactly one object.")
    return objects[0]


def _matches_host_port(bindings: object, url: URL) -> bool:
    if not isinstance(bindings, list):
        return False
    addresses = {"", "::", "::1"} if ":" in (url.host or "") else {"", "0.0.0.0", "127.0.0.1"}
    return any(
        isinstance(binding, dict)
        and binding.get("HostIp") in addresses
        and binding.get("HostPort") == str(url.port)
        for binding in bindings
    )


def verify_service(container_id: str, url: URL) -> ServerBinding:
    if not _DOCKER_ID.fullmatch(container_id):
        raise UnsafeTestDatabaseError(
            "CI must supply the exact full PostgreSQL service container ID."
        )
    if url.host is None or (
        url.host.lower() != "localhost" and _loopback_address(url.host) is None
    ):
        raise UnsafeTestDatabaseError(
            "The service URL must connect through a local published port."
        )
    if not url.password or not url.username or not url.database or url.query:
        raise UnsafeTestDatabaseError(
            "The service URL must explicitly match its configured credentials."
        )
    container = _docker_object(["inspect", container_id])
    image = _docker_object(["image", "inspect", "postgres:16"])
    try:
        config = container["Config"]
        state = container["State"]
        if (
            container["Id"] != container_id
            or config["Image"] != "postgres:16"
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", image["Id"])
            or container["Image"] != image["Id"]
            or config["Entrypoint"] != ["docker-entrypoint.sh"]
            or config["Cmd"] != ["postgres"]
            or state["Running"] is not True
            or state.get("Paused")
            or state.get("Restarting")
            or state["Health"]["Status"] != "healthy"
        ):
            raise UnsafeTestDatabaseError(
                "The supplied container is not the expected running service."
            )
        environment: dict[str, str] = {}
        for entry in config["Env"]:
            key, value = entry.split("=", 1)
            if key in environment:
                raise UnsafeTestDatabaseError(
                    "Container environment has duplicate configuration keys."
                )
            environment[key] = value
        if (
            environment.get("POSTGRES_USER") != url.username
            or environment.get("POSTGRES_DB") != url.database
            or environment.get("POSTGRES_PASSWORD") != url.password
            or environment.get("PGDATA") != "/var/lib/postgresql/data"
            or environment.get("POSTGRES_HOST_AUTH_METHOD") == "trust"
        ):
            raise UnsafeTestDatabaseError(
                "The URL does not match the configured PostgreSQL service."
            )
        host_config = container["HostConfig"]
        network = container["NetworkSettings"]
        if (
            not _matches_host_port(host_config["PortBindings"].get("5432/tcp"), url)
            or not _matches_host_port(network["Ports"].get("5432/tcp"), url)
            or host_config.get("Binds")
            or host_config.get("Mounts")
        ):
            raise UnsafeTestDatabaseError(
                "The service port or storage configuration is not isolated."
            )
        networks = network["Networks"]
        if not isinstance(networks, dict) or len(networks) != 1:
            raise UnsafeTestDatabaseError("The service must have one unambiguous Docker network.")
        address = str(ipaddress.ip_address(next(iter(networks.values()))["IPAddress"]))
        mounts = container["Mounts"]
        if (
            len(mounts) != 1
            or mounts[0]["Type"] != "volume"
            or mounts[0]["Destination"] != "/var/lib/postgresql/data"
            or mounts[0]["RW"] is not True
            or not _DOCKER_ID.fullmatch(mounts[0]["Name"])
        ):
            raise UnsafeTestDatabaseError(
                "The service must use a fresh anonymous PostgreSQL volume."
            )
        volume = _docker_object(["volume", "inspect", mounts[0]["Name"]])
        created = datetime.fromisoformat(container["Created"])
        volume_created = datetime.fromisoformat(volume["CreatedAt"])
        age = datetime.now(UTC) - created
        if (
            volume["Name"] != mounts[0]["Name"]
            or volume["Driver"] != "local"
            or volume.get("Options")
            or not -timedelta(seconds=30) <= age <= timedelta(hours=2)
            or abs(created - volume_created) > timedelta(seconds=60)
        ):
            raise UnsafeTestDatabaseError(
                "PostgreSQL storage cannot be proven fresh for this service."
            )
        metadata = json.loads(
            _docker_output(
                [
                    "exec",
                    "--env",
                    "PGPASSWORD",
                    "--env",
                    "PGOPTIONS=-c default_transaction_read_only=on",
                    container_id,
                    "psql",
                    "--no-psqlrc",
                    "--no-password",
                    "--tuples-only",
                    "--no-align",
                    "--set",
                    "ON_ERROR_STOP=1",
                    "--host",
                    address,
                    "--port",
                    "5432",
                    "--username",
                    url.username,
                    "--dbname",
                    url.database,
                    "--command",
                    _SERVICE_QUERY,
                ],
                password=url.password,
            )
        )
        if (
            metadata["server_address"] != address
            or metadata["server_port"] != url.port
            or metadata["database_name"] != url.database
            or metadata["user_name"] != url.username
            or metadata["server_version_num"] // 10000 != 16
        ):
            raise UnsafeTestDatabaseError(
                "Actual PostgreSQL metadata differs from the inspected service."
            )
        return _parse_server_binding(address, metadata["system_identifier"])
    except (KeyError, ValueError, TypeError, AttributeError):
        raise UnsafeTestDatabaseError(
            "PostgreSQL service inspection metadata is incomplete or invalid."
        ) from None


def main() -> None:
    existing_binding = _expected_server_binding()
    binding = verify_service(os.environ.get(CONTAINER_ID_ENV, ""), _test_database_url())
    if existing_binding is not None and binding != existing_binding:
        raise UnsafeTestDatabaseError("Existing binding differs from the freshly verified service.")
    environment_file = os.environ.get("GITHUB_ENV")
    if not environment_file or not Path(environment_file).is_file():
        raise UnsafeTestDatabaseError("CI must supply its existing GITHUB_ENV file.")
    with Path(environment_file).open("a", encoding="utf-8") as output:
        output.write(f"{EXPECTED_SERVER_ADDRESS_ENV}={binding.address}\n")
        output.write(f"{EXPECTED_SYSTEM_IDENTIFIER_ENV}={binding.system_identifier}\n")
    print("Verified the exact fresh local PostgreSQL service for isolated-schema tests.")


if __name__ == "__main__":
    try:
        main()
    except UnsafeTestDatabaseError as error:
        raise SystemExit(str(error)) from None
