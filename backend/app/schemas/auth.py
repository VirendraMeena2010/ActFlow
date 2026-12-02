from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator


class _CredentialsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    email: EmailStr = Field(max_length=320)
    password: str = Field(min_length=1, max_length=72, repr=False)

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        try:
            encoded = value.encode("utf-8")
        except UnicodeError:
            raise ValueError("Password must be valid UTF-8.") from None
        if len(encoded) > 72:
            raise ValueError("Password must not exceed 72 UTF-8 bytes.")
        return value


class RegisterRequest(_CredentialsRequest):
    password: str = Field(min_length=12, max_length=72, repr=False)
    display_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
    ]

    @field_validator("password")
    @classmethod
    def validate_nonblank_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Password must not be blank.")
        return value


class LoginRequest(_CredentialsRequest):
    pass


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=72, repr=False)
    new_password: str = Field(min_length=12, max_length=72, repr=False)

    @field_validator("current_password")
    @classmethod
    def validate_current_password_bytes(cls, value: str) -> str:
        try:
            value.encode("utf-8")
        except UnicodeError:
            raise ValueError("Current password must be valid UTF-8.") from None
        if not value.strip():
            raise ValueError("Current password must not be blank.")
        return value

    @field_validator("new_password")
    @classmethod
    def validate_new_password_bytes(cls, value: str) -> str:
        try:
            encoded = value.encode("utf-8")
        except UnicodeError:
            raise ValueError("New password must be valid UTF-8.") from None
        if len(encoded) > 72:
            raise ValueError("New password must not exceed 72 UTF-8 bytes.")
        if not value.strip():
            raise ValueError("New password must not be blank.")
        return value


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    must_change_password: bool = False

    @field_validator("must_change_password", mode="before")
    @classmethod
    def _normalize_must_change_password(cls, value: object) -> bool:
        # Legacy accounts predate the flag and store NULL; they do not need to
        # change their password, so the response is a concrete boolean.
        return False if value is None else bool(value)


class UserResponse(BaseModel):
    id: str
    email: str
    display_name: str
