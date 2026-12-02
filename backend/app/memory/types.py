from enum import StrEnum


class MemoryType(StrEnum):
    FOUNDER_PROFILE = "founder_profile"
    BUSINESS_KNOWLEDGE = "business_knowledge"
    RECENT_OPERATIONS = "recent_operations"


class MemoryScope(StrEnum):
    PRIVATE = "private"
    ADMIN_PRIVATE = "admin_private"
    WORKSPACE = "workspace"
    ORGANIZATION = "organization"


class MemoryStatus(StrEnum):
    ACTIVE = "active"
    EXCLUDED = "excluded"
    SUPERSEDED = "superseded"


class MemoryError(Exception):
    def __init__(self, message: str, *, status_code: int = 400, code: str = "invalid_memory"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
