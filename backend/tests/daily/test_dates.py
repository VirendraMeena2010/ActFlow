from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.domains.daily import (
    DailyError,
    daily_boundaries,
    operational_date_for,
    parse_operational_date,
)
from app.schemas.organization import WorkspaceCreateRequest, WorkspaceUpdateRequest


@pytest.mark.parametrize(
    "instant,timezone,expected",
    [
        ("2026-11-07T00:30:00Z", "UTC", "2026-11-07"),
        ("2026-11-07T00:30:00Z", "America/Los_Angeles", "2026-11-06"),
        ("2026-11-07T23:30:00Z", "Pacific/Kiritimati", "2026-11-08"),
        ("2027-01-01T00:00:00Z", "America/New_York", "2026-12-31"),
        ("2026-11-07T01:30:00+05:30", "UTC", "2026-11-06"),
        ("2026-11-01T05:30:00Z", "America/New_York", "2026-11-01"),
        ("2026-11-01T06:30:00Z", "America/New_York", "2026-11-01"),
    ],
)
def test_today_resolves_the_configured_zone_across_utc_and_year_boundaries(
    instant: str, timezone: str, expected: str
) -> None:
    now = datetime.fromisoformat(instant)
    assert operational_date_for(now, timezone) == date.fromisoformat(expected)
    assert parse_operational_date("today", now, timezone).isoformat() == expected


@pytest.mark.parametrize("value", ["0001-01-01", "2024-02-29", "2026-11-07", "9999-12-31"])
def test_explicit_dates_are_calendar_dates_without_timezone_shifting(value: str) -> None:
    now = datetime(2026, 11, 7, tzinfo=UTC)
    for timezone in ("America/Los_Angeles", "Pacific/Kiritimati"):
        assert parse_operational_date(value, now, timezone) == date.fromisoformat(value)


@pytest.mark.parametrize(
    "value",
    [
        "",
        "Today",
        "TODAY",
        " today",
        "today ",
        "20261107",
        "2026-W45-6",
        "2026-1-07",
        "2026-11-7",
        " 2026-11-07",
        "2026-11-07\n",
        "2026-11-07T00:00:00Z",
        "2026-02-29",
        "2024-02-30",
        "0000-01-01",
        "2026-00-01",
        "2026-13-01",
        "2026-11-00",
        "10000-01-01",
    ],
)
def test_invalid_date_formats_and_impossible_calendar_dates_are_normalized(value: str) -> None:
    with pytest.raises(DailyError) as error:
        parse_operational_date(value, datetime(2026, 11, 7, tzinfo=UTC), "UTC")
    assert error.value.status_code == 422
    assert error.value.code == "invalid_operational_date"


@pytest.mark.parametrize("timezone", ["", "Mars/Olympus", "../UTC", "/UTC"])
def test_invalid_iana_zones_are_conflicts_not_internal_exceptions(timezone: str) -> None:
    now = datetime(2026, 11, 7, tzinfo=UTC)
    for operation in (
        lambda: operational_date_for(now, timezone),
        lambda: parse_operational_date("today", now, timezone),
        lambda: daily_boundaries(now.date(), timezone),
    ):
        with pytest.raises(DailyError) as error:
            operation()
        assert error.value.status_code == 409
        assert error.value.code == "invalid_workspace_timezone"


def test_today_rejects_naive_now_instead_of_using_the_machine_timezone() -> None:
    now = datetime(2026, 11, 7, 12)
    for operation in (
        lambda: operational_date_for(now, "UTC"),
        lambda: parse_operational_date("today", now, "UTC"),
    ):
        with pytest.raises(DailyError):
            operation()


@pytest.mark.parametrize(
    "value,timezone,start,end,hours",
    [
        ("2026-11-07", "UTC", "2026-11-07T00:00:00Z", "2026-11-08T00:00:00Z", 24),
        (
            "2026-03-08",
            "America/New_York",
            "2026-03-08T05:00:00Z",
            "2026-03-09T04:00:00Z",
            23,
        ),
        (
            "2026-11-01",
            "America/New_York",
            "2026-11-01T04:00:00Z",
            "2026-11-02T05:00:00Z",
            25,
        ),
        (
            "2026-04-05",
            "Australia/Lord_Howe",
            "2026-04-04T13:00:00Z",
            "2026-04-05T13:30:00Z",
            24.5,
        ),
        (
            "2026-10-04",
            "Australia/Lord_Howe",
            "2026-10-03T13:30:00Z",
            "2026-10-04T13:00:00Z",
            23.5,
        ),
        (
            "2011-12-29",
            "Pacific/Apia",
            "2011-12-29T10:00:00Z",
            "2011-12-30T10:00:00Z",
            24,
        ),
        (
            "2011-12-31",
            "Pacific/Apia",
            "2011-12-30T10:00:00Z",
            "2011-12-31T10:00:00Z",
            24,
        ),
    ],
)
def test_boundaries_are_real_utc_midnights_including_non_hour_dst_transitions(
    value: str, timezone: str, start: str, end: str, hours: float
) -> None:
    bounds = daily_boundaries(date.fromisoformat(value), timezone)
    assert bounds == (datetime.fromisoformat(start), datetime.fromisoformat(end))
    assert all(bound.tzinfo == UTC for bound in bounds)
    assert bounds[1] - bounds[0] == timedelta(hours=hours)
    assert bounds[0].astimezone(ZoneInfo(timezone)).date().isoformat() == value


@pytest.mark.parametrize(
    "value,timezone",
    [(date(2011, 12, 30), "Pacific/Apia"), (date.max, "UTC"), (date.min, "Asia/Tokyo")],
)
def test_skipped_and_unrepresentable_dates_fail_without_overflow_leaking(
    value: date, timezone: str
) -> None:
    with pytest.raises(DailyError) as error:
        daily_boundaries(value, timezone)
    assert error.value.status_code == 422
    assert error.value.code == "invalid_operational_date"


@pytest.mark.parametrize("schema", [WorkspaceCreateRequest, WorkspaceUpdateRequest])
@pytest.mark.parametrize("value", ["", " \t ", None, "Not/A_Real_Zone", "../UTC", "x" * 65])
def test_workspace_timezone_inputs_reject_invalid_empty_and_explicit_null_values(
    schema: type[WorkspaceCreateRequest] | type[WorkspaceUpdateRequest], value: str | None
) -> None:
    with pytest.raises(ValidationError):
        schema.model_validate({"workspace_type": "daily", "timezone": value})


@pytest.mark.parametrize(
    "value", ["UTC", "America/New_York", "Australia/Lord_Howe", "Pacific/Apia"]
)
def test_workspace_timezone_inputs_accept_iana_names_without_losing_patch_omission(
    value: str,
) -> None:
    assert WorkspaceCreateRequest(workspace_type="daily", timezone=value).timezone == value
    assert WorkspaceUpdateRequest(timezone=value).timezone == value
    assert WorkspaceCreateRequest(workspace_type="daily").timezone == "UTC"
    assert "timezone" not in WorkspaceUpdateRequest(name="Renamed").model_fields_set
