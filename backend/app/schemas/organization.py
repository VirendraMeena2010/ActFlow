from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)


def validate_timezone_name(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("a valid IANA timezone identifier is required") from exc
    return value


WorkspaceTimezone = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64),
    AfterValidator(validate_timezone_name),
]
OrganizationName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]


class OrganizationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrganizationCreateRequest(OrganizationInput):
    name: OrganizationName
    slug: str = Field(min_length=1, max_length=100, pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$")
    timezone: WorkspaceTimezone = "UTC"


class OrganizationUpdateRequest(OrganizationInput):
    name: OrganizationName | None = None
    timezone: WorkspaceTimezone | None = None

    @model_validator(mode="after")
    def validate_update(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, key) is None for key in self.model_fields_set
        ):
            raise ValueError("at least one non-null organization setting is required")
        return self


class OrganizationResponse(BaseModel):
    id: str
    name: str
    slug: str
    status: str
    timezone: str


class MembershipResponse(BaseModel):
    id: str
    organization_id: str
    user_id: str
    role: str
    status: str
    position: str | None = None
    can_create_workspaces: bool = False


class OrganizationAccessResponse(BaseModel):
    organization_id: str
    role: Literal["admin", "member"]
    environment: Literal["admin", "employee"]
    workspace_id: str | None
    can_create_workspaces: bool


class AuditEventResponse(BaseModel):
    id: str
    organization_id: str | None
    actor_user_id: str | None
    event_type: str
    target_type: str | None
    target_id: str | None
    details: dict[str, Any] | None
    created_at: datetime


class AuditEventsResponse(BaseModel):
    items: list[AuditEventResponse]
    total: int
    limit: int
    offset: int


class AddMemberRequest(OrganizationInput):
    user_id: UUID
    role: Literal["member"] = "member"


class UpdateMemberRoleRequest(OrganizationInput):
    role: Literal["admin", "member"] | None = None
    can_create_workspaces: StrictBool | None = None
    status: Literal["active", "inactive"] | None = None

    @model_validator(mode="after")
    def validate_update(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, key) is None for key in self.model_fields_set
        ):
            raise ValueError("at least one non-null membership field is required")
        return self


class TransferAdminRequest(OrganizationInput):
    target_user_id: UUID | None = None


TransferOwnershipRequest = TransferAdminRequest


class InvitationCreateRequest(OrganizationInput):
    email: EmailStr
    role: Literal["member"] = "member"
    expires_in_days: int = Field(default=7, ge=1, le=30)


class InvitationResponse(BaseModel):
    id: str
    organization_id: str
    invited_email: str
    invited_user_id: str | None
    invited_role: str
    status: str
    expires_at: datetime
    invited_by_user_id: str
    accepted_by_user_id: str | None = None
    accepted_at: datetime | None = None
    canceled_at: datetime | None = None
    # Returned only on creation in controlled environments; never stored raw or returned in lists.
    invitation_token: str | None = None


class InvitationAcceptRequest(OrganizationInput):
    token: str = Field(min_length=20, max_length=512)


class WorkspaceCreateRequest(OrganizationInput):
    workspace_type: Literal["daily", "general"] = "general"
    name: OrganizationName | None = None
    timezone: WorkspaceTimezone = "UTC"


class WorkspaceUpdateRequest(OrganizationInput):
    name: OrganizationName | None = None
    status: Literal["active", "archived"] | None = None
    timezone: WorkspaceTimezone | None = None

    @model_validator(mode="after")
    def validate_timezone_change(self) -> Self:
        if "timezone" in self.model_fields_set and self.timezone is None:
            raise ValueError("timezone cannot be null")
        return self


class WorkspaceResponse(BaseModel):
    id: str
    organization_id: str
    workspace_type: str
    name: str | None
    status: str
    timezone: str
    created_by: str | None


class WorkspaceMembershipResponse(BaseModel):
    id: str
    organization_id: str
    workspace_id: str
    user_id: str
    role: str
    status: str
    assigned_at: datetime
    assigned_by: str | None


class WorkspaceMembershipAssignRequest(OrganizationInput):
    user_id: UUID
    role: Literal["member"] = "member"


class WorkspaceMembershipReassignRequest(OrganizationInput):
    workspace_id: UUID


class EmployeeCreateRequest(OrganizationInput):
    email: EmailStr
    display_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
    ]
    position: str | None = Field(default=None, max_length=255)
    temporary_password: str = Field(min_length=12, max_length=72, repr=False)
    workspace_id: UUID


class EmployeeResponse(BaseModel):
    id: str
    email: str
    display_name: str
    position: str | None = None
    organization_id: str
    role: str = "member"
    status: str = "active"
    workspace_id: str
    must_change_password: bool = True
