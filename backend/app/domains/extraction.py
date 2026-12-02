from datetime import datetime
from enum import StrEnum


class ExtractionKind(StrEnum):
    TASK = "task"
    COMMITMENT = "commitment"


class ExtractionStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    DISMISSED = "dismissed"


RESOLVED_STATUSES = {
    ExtractionStatus.APPROVED,
    ExtractionStatus.REJECTED,
    ExtractionStatus.DISMISSED,
}


class ExtractionError(Exception):
    def __init__(self, message: str, *, status_code: int = 400, code: str = "invalid_extraction"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def validate_extraction_due(due_at: datetime | None) -> None:
    if due_at is not None and (due_at.tzinfo is None or due_at.utcoffset() is None):
        raise ExtractionError(
            "Extraction dates must include a timezone.", code="invalid_extraction_dates"
        )
