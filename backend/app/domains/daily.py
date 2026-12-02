import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class DailyError(Exception):
    def __init__(
        self, message: str, *, status_code: int = 400, code: str = "invalid_daily_workspace"
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def operational_date_for(now: datetime, timezone: str) -> date:
    if now.tzinfo is None:
        raise DailyError("Operational time must be timezone-aware.")
    try:
        return now.astimezone(ZoneInfo(timezone)).date()
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise DailyError(
            "Configure a valid IANA timezone on this Daily workspace.",
            status_code=409,
            code="invalid_workspace_timezone",
        ) from exc


def parse_operational_date(value: str, now: datetime, timezone: str) -> date:
    if value == "today":
        return operational_date_for(now, timezone)
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("invalid calendar-date format")
        return date.fromisoformat(value)
    except ValueError as exc:
        raise DailyError(
            "Use today or a valid YYYY-MM-DD calendar date.",
            status_code=422,
            code="invalid_operational_date",
        ) from exc


def daily_boundaries(operational_date: date, timezone: str) -> tuple[datetime, datetime]:
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise DailyError(
            "Configure a valid IANA timezone on this Daily workspace.",
            status_code=409,
            code="invalid_workspace_timezone",
        ) from exc
    try:
        start = datetime.combine(operational_date, time.min, zone).astimezone(UTC)
        end = datetime.combine(operational_date + timedelta(days=1), time.min, zone).astimezone(UTC)
        # A local date can be skipped entirely by a timezone transition.
        if start >= end or start.astimezone(zone).date() != operational_date:
            raise ValueError("local calendar date does not exist")
        return start, end
    except (OverflowError, ValueError) as exc:
        raise DailyError(
            "This calendar date cannot be represented in the workspace timezone.",
            status_code=422,
            code="invalid_operational_date",
        ) from exc
