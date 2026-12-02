from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import update

from app.db.models import ActionProposal, Commitment, Task, Workspace
from tests.daily.helpers import cockpit, freeze_clock, initialize
from tests.work.scenario import Scenario, create, scenario

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)
NOW = datetime(2026, 11, 7, 12, tzinfo=UTC)


async def seed_work(
    context: Scenario,
    model: type[Task] | type[Commitment],
    specs: dict[str, dict[str, Any]],
    created_at: datetime,
) -> dict[str, Task | Commitment]:
    workspace = context.workspaces["daily"]
    records = {}
    async with context.factory() as session:
        for name, changes in specs.items():
            values = {
                "organization_id": workspace.organization_id,
                "workspace_id": workspace.id,
                "created_by": context.users["creator"].id,
                "title": name,
                "source_type": "user_input",
                "source_reference": str(context.users["creator"].id),
                "created_at": created_at,
                "updated_at": created_at,
            }
            if model is Commitment:
                values["owner_id"] = context.users["creator"].id
            record = model(**{**values, **changes})
            session.add(record)
            records[name] = record
        await session.commit()
    return records


@pytest.mark.parametrize(
    "model,resource,terminal,time_field",
    [
        (Task, "tasks", "completed", "completed_at"),
        (Commitment, "commitments", "fulfilled", "fulfilled_at"),
    ],
)
def test_half_open_saved_day_selection_excludes_future_archived_terminal_and_foreign_work(
    model: type[Task] | type[Commitment],
    resource: str,
    terminal: str,
    time_field: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    freeze_clock(monkeypatch, NOW)

    async def run() -> None:
        async with scenario() as context:
            async with context.factory() as session:
                await session.execute(
                    update(Workspace)
                    .where(Workspace.id == context.workspaces["daily"].id)
                    .values(timezone="America/New_York")
                )
                await session.commit()
            day = await initialize(context, "2026-11-01")
            start = datetime(2026, 11, 1, 4, tzinfo=UTC)
            end = datetime(2026, 11, 2, 5, tzinfo=UTC)
            assert datetime.fromisoformat(day["day_start_at"]) == start
            assert datetime.fromisoformat(day["day_end_at"]) == end
            last = end - timedelta(microseconds=1)
            selected = {
                "catch_up": {"due_at": start - timedelta(days=1)},
                "due_start": {"due_at": start, "status": "in_progress"},
                "due_last": {"due_at": last},
                "undated": {},
                "created_last": {"created_at": last},
                "terminal_start": {"status": terminal, time_field: start},
                "terminal_last": {"status": terminal, time_field: last},
            }
            excluded = {
                "due_end": {"due_at": end},
                "future_due_only": {"due_at": NOW + timedelta(days=1)},
                "terminal_before": {
                    "status": terminal,
                    time_field: start - timedelta(microseconds=1),
                },
                "terminal_end": {"status": terminal, time_field: end},
                "terminal_later": {"status": terminal, time_field: NOW},
                "cancelled": {"status": "cancelled", "due_at": start},
                "archived_active": {"deleted_at": NOW, "due_at": start},
                "archived_terminal": {"deleted_at": NOW, "status": terminal, time_field: start},
                "created_end": {"created_at": end, "due_at": start},
                "created_later": {"created_at": end + timedelta(microseconds=1)},
                "other_workspace": {"workspace_id": context.workspaces["general"].id},
                "other_organization": {
                    "workspace_id": context.workspaces["foreign"].id,
                    "organization_id": context.workspaces["foreign"].organization_id,
                    "created_by": context.users["outsider"].id,
                },
            }
            if model is Commitment:
                excluded["other_organization"]["owner_id"] = context.users["outsider"].id
            else:
                selected["catch_up"]["scheduled_at"] = end + timedelta(days=30)
                selected.update(
                    {
                        "scheduled_start": {"scheduled_at": start},
                        "scheduled_last": {"scheduled_at": last, "status": "in_progress"},
                        "scheduled_with_future_due": {
                            "scheduled_at": start,
                            "due_at": NOW + timedelta(days=1),
                        },
                    }
                )
                excluded.update(
                    {
                        "scheduled_before": {"scheduled_at": start - timedelta(microseconds=1)},
                        "scheduled_end": {"scheduled_at": end},
                        "future_scheduled_only": {"scheduled_at": end + timedelta(days=1)},
                    }
                )
            records = await seed_work(
                context, model, {**excluded, **selected}, start - timedelta(hours=1)
            )
            overview = await cockpit(context, "2026-11-01", limit=50)
            section = overview[resource]
            assert datetime.fromisoformat(overview["as_of"]) == NOW
            assert (
                section["total"] == len(selected)
                and section["limit"] == 50
                and section["offset"] == 0
            )
            assert {item["id"] for item in section["items"]} == {
                str(records[name].id) for name in selected
            }
            active = {name for name in selected if not name.startswith("terminal_")}
            overdue = {
                name
                for name in active
                if records[name].due_at is not None and records[name].due_at < NOW
            }
            assert section["active_total"] == len(active) and section["overdue_total"] == len(
                overdue
            )
            assert section[f"{terminal}_total"] == 2
            for item in section["items"]:
                record = records[item["title"]]
                assert item["status"] == record.status
                assert item["is_overdue"] is (item["title"] in overdue)
                assert item["due_at"] == (
                    record.due_at.isoformat().replace("+00:00", "Z") if record.due_at else None
                )
                if model is Task:
                    scheduled = record.scheduled_at
                    assert item["scheduled_at"] == (
                        scheduled.isoformat().replace("+00:00", "Z") if scheduled else None
                    )

    asyncio.run(run())


@pytest.mark.parametrize(
    "model,resource,terminal,time_field",
    [
        (Task, "tasks", "completed", "completed_at"),
        (Commitment, "commitments", "fulfilled", "fulfilled_at"),
    ],
)
def test_window_totals_remain_exact_beyond_limits_with_stable_priority_planning_and_id_order(
    model: type[Task] | type[Commitment],
    resource: str,
    terminal: str,
    time_field: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    freeze_clock(monkeypatch, NOW)

    async def run() -> None:
        async with scenario() as context:
            await initialize(context, "2026-11-07")
            planning = "scheduled_at" if model is Task else "due_at"
            specs: dict[str, dict[str, Any]] = {
                "terminal_urgent": {"priority": "urgent", "status": terminal, time_field: NOW},
                "terminal_low": {"priority": "low", "status": terminal, time_field: NOW},
                "active_high": {"priority": "high", "due_at": NOW},
                "active_late": {"priority": "urgent", planning: NOW + timedelta(hours=3)},
                "tie_high_id": {
                    "id": UUID(int=2),
                    "priority": "urgent",
                    planning: NOW + timedelta(hours=2),
                },
                "tie_low_id": {
                    "id": UUID(int=1),
                    "priority": "urgent",
                    planning: NOW + timedelta(hours=2),
                },
                "active_early": {"priority": "urgent", planning: NOW + timedelta(hours=1)},
            }
            for priority in ("low", "medium", "high", "urgent"):
                specs[f"overdue_{priority}"] = {
                    "priority": priority,
                    "due_at": NOW - timedelta(days=1),
                }
            for index in reversed(range(24)):
                specs[f"undated_{index}"] = {"id": UUID(int=100 + index), "priority": "low"}
            records = await seed_work(
                context, model, specs, NOW.replace(hour=0) - timedelta(hours=1)
            )
            expected = [
                "overdue_urgent",
                "overdue_high",
                "overdue_medium",
                "overdue_low",
                "active_early",
                "tie_low_id",
                "tie_high_id",
                "active_late",
                "active_high",
                *(f"undated_{index}" for index in range(24)),
                "terminal_urgent",
                "terminal_low",
            ]
            for query, limit in (({}, 20), ({"limit": 1}, 1), ({"limit": 50}, 50), ({}, 20)):
                section = (await cockpit(context, "2026-11-07", **query))[resource]
                assert {
                    key: section[key]
                    for key in ("total", "active_total", "overdue_total", f"{terminal}_total")
                } == {
                    "total": 35,
                    "active_total": 33,
                    "overdue_total": 4,
                    f"{terminal}_total": 2,
                }
                assert section["limit"] == limit and section["offset"] == 0
                assert [item["id"] for item in section["items"]] == [
                    str(records[name].id) for name in expected[:limit]
                ]
                for item in section["items"]:
                    assert item["is_overdue"] is item["title"].startswith("overdue_")

    asyncio.run(run())


def test_cockpit_approvals_summary_counts_only_live_pending_proposals_in_authorized_organization(
) -> None:
    async def run() -> None:
        async with scenario() as context:
            await initialize(context, "2026-11-07")
            created_at = datetime(2026, 11, 7, 8, tzinfo=UTC)
            other_pending_at = created_at + timedelta(hours=1)
            async with context.factory() as session:
                organization_id = context.workspaces["daily"].organization_id
                other_organization_id = context.workspaces["foreign"].organization_id
                proposals = [
                    ActionProposal(
                        organization_id=organization_id,
                        workspace_id=context.workspaces["daily"].id,
                        user_id=context.users["creator"].id,
                        action_type="gmail.send_email",
                        status="pending",
                        created_at=created_at,
                    ),
                    ActionProposal(
                        organization_id=organization_id,
                        workspace_id=None,
                        user_id=context.users["creator"].id,
                        action_type="calendar.create_event",
                        status="pending",
                        created_at=other_pending_at,
                    ),
                    ActionProposal(
                        organization_id=organization_id,
                        workspace_id=None,
                        user_id=context.users["creator"].id,
                        action_type="gmail.send_email",
                        status="approved",
                        approved_by=context.users["creator"].id,
                        approved_at=created_at,
                        approval_parameters={},
                    ),
                    ActionProposal(
                        organization_id=organization_id,
                        workspace_id=None,
                        user_id=context.users["creator"].id,
                        action_type="gmail.send_email",
                        status="rejected",
                    ),
                    *(
                        ActionProposal(
                            organization_id=organization_id,
                            workspace_id=None,
                            user_id=context.users["creator"].id,
                            action_type="gmail.send_email",
                            status=proposal_status,
                            approved_by=(
                                None
                                if proposal_status == "expired"
                                else context.users["creator"].id
                            ),
                            approved_at=(
                                None if proposal_status == "expired" else created_at
                            ),
                            executed_at=(
                                created_at
                                if proposal_status in {"completed", "failed", "uncertain"}
                                else None
                            ),
                            created_at=created_at - timedelta(minutes=index + 1),
                        )
                        for index, proposal_status in enumerate(
                            ("executing", "completed", "failed", "uncertain", "expired")
                        )
                    ),
                    ActionProposal(
                        organization_id=other_organization_id,
                        workspace_id=context.workspaces["foreign"].id,
                        user_id=context.users["outsider"].id,
                        action_type="gmail.send_email",
                        status="pending",
                        created_at=created_at - timedelta(hours=1),
                    ),
                    ActionProposal(
                        organization_id=organization_id,
                        workspace_id=None,
                        user_id=context.users["creator"].id,
                        action_type="gmail.send_email",
                        status="pending",
                        deleted_at=created_at,
                        created_at=created_at - timedelta(hours=2),
                    ),
                ]
                session.add_all(proposals)
                await session.commit()

            response = await cockpit(context, "2026-11-07")
            summary = response["approvals_summary"]
            assert summary == {
                "pending_count": 2,
                "oldest_pending_created_at": created_at.isoformat(),
            }
            assert all(
                section["key"] != "approvals" for section in response["unavailable_sections"]
            )

    asyncio.run(run())


def test_cockpit_approvals_summary_is_valid_when_no_pending_proposals_exist() -> None:
    async def run() -> None:
        async with scenario() as context:
            await initialize(context, "2026-11-07")
            summary = (await cockpit(context, "2026-11-07"))["approvals_summary"]
            assert summary == {"pending_count": 0, "oldest_pending_created_at": None}

    asyncio.run(run())


def test_live_cockpit_preserves_work_links_role_flags_and_independent_lifecycles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    freeze_clock(monkeypatch, NOW - timedelta(days=1))

    async def run() -> None:
        async with scenario() as context:
            params = {"workspace_id": str(context.workspaces["daily"].id)}
            task = await create(
                context,
                "tasks",
                **params,
                assigned_to=str(context.users["assignee"].id),
                due_at="2026-11-05T09:00:00Z",
                scheduled_at="2026-12-01T10:00:00Z",
            )
            commitment = await create(
                context,
                "commitments",
                **params,
                owner_id=str(context.users["assignee"].id),
                due_at="2026-11-05T09:00:00Z",
                committed_to="Partner",
            )
            linked = await context.client.post(
                f"/api/v1/commitments/{commitment['id']}/tasks",
                params=params,
                headers=context.headers(),
                json={"task_id": task["id"], "expected_version": 1, "expected_task_version": 1},
            )
            assert linked.status_code == 200, linked.text
            task = linked.json()
            await initialize(context, "2026-11-06")
            freeze_clock(monkeypatch, NOW)
            for actor, can_edit, can_change in (
                ("creator", True, True),
                ("owner", True, True),
                ("admin", True, True),
                ("assignee", False, True),
                ("member", False, False),
            ):
                await initialize(context, "2026-11-07", actor=actor)
                result = await cockpit(context, "2026-11-07", actor=actor)
                for resource, original in (("tasks", task), ("commitments", commitment)):
                    item = result[resource]["items"][0]
                    detail = await context.client.get(
                        f"/api/v1/{resource}/{original['id']}",
                        params=params,
                        headers=context.headers(actor),
                    )
                    assert detail.status_code == 200 and item == detail.json()
                    assert item["can_edit"] is can_edit and item["can_change_status"] is can_change
                assert result["tasks"]["items"][0]["commitment_id"] == commitment["id"]
                assert (
                    result["tasks"]["overdue_total"] == result["commitments"]["overdue_total"] == 1
                )
            historical = await cockpit(context, "2026-11-06")
            assert (
                historical["tasks"]["active_total"] == 1
                and datetime.fromisoformat(historical["as_of"]) == NOW
            )
            completed = await context.client.patch(
                f"/api/v1/tasks/{task['id']}",
                params=params,
                headers=context.headers("assignee"),
                json={"expected_version": task["version_number"], "status": "completed"},
            )
            assert completed.status_code == 200, completed.text
            current = await cockpit(context, "2026-11-07")
            item = current["tasks"]["items"][0]
            assert item["status"] == "completed" and item["completed_at"] is not None
            assert item["commitment_id"] == commitment["id"] and item["is_overdue"] is False
            assert item["due_at"] == task["due_at"] and item["scheduled_at"] == task["scheduled_at"]
            assert (
                current["tasks"]["completed_total"] == 1 and current["tasks"]["active_total"] == 0
            )
            assert current["commitments"]["items"][0]["status"] == "pending"
            assert current["commitments"]["items"][0]["fulfilled_at"] is None
            assert (
                current["commitments"]["active_total"]
                == current["commitments"]["overdue_total"]
                == 1
            )
            historical = await cockpit(context, "2026-11-06")
            assert historical["tasks"]["items"] == [] and historical["tasks"]["total"] == 0
            assert historical["tasks"]["completed_total"] == 0
            assert historical["commitments"]["active_total"] == 1

    asyncio.run(run())
