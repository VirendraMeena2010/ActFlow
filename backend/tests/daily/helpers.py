from datetime import datetime, tzinfo
from typing import Any

import pytest
from httpx import Response

from app.services import daily, work
from tests.work.scenario import Scenario


def freeze_clock(monkeypatch: pytest.MonkeyPatch, now: datetime) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            assert tz is not None
            return now.astimezone(tz)

    monkeypatch.setattr(daily, "datetime", Clock)
    monkeypatch.setattr(work, "datetime", Clock)


async def daily_request(
    context: Scenario,
    date_value: str,
    *,
    method: str = "GET",
    suffix: str = "",
    actor: str = "creator",
    workspace: str = "daily",
    **query: str | int,
) -> Response:
    return await context.client.request(
        method,
        f"/api/v1/daily-workspaces/{date_value}{suffix}",
        params={"workspace_id": str(context.workspaces[workspace].id), **query},
        headers=context.headers(actor),
    )


async def initialize(
    context: Scenario, date_value: str, *, actor: str = "creator", workspace: str = "daily"
) -> dict[str, Any]:
    response = await daily_request(
        context, date_value, method="POST", suffix="/initialize", actor=actor, workspace=workspace
    )
    assert response.status_code == 200, response.text
    return response.json()


async def cockpit(
    context: Scenario, date_value: str, *, actor: str = "creator", **query: str | int
) -> dict[str, Any]:
    response = await daily_request(context, date_value, suffix="/cockpit", actor=actor, **query)
    assert response.status_code == 200, response.text
    return response.json()
