import re
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,64}$")


def normalize_username(value: str) -> str:
    cleaned = value.strip().lower()
    if not _USERNAME_RE.match(cleaned):
        raise ValueError(
            "Username must be 3-64 characters using lowercase letters, digits, "
            "'.', '_' or '-'"
        )
    return cleaned


def validate_bcrypt_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters")
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Password must not exceed 72 UTF-8 bytes")
    return value


class UserRole(str, Enum):
    ADMINISTRADOR_SISTEMA = "administrador_sistema"
    ADMINISTRADOR = "administrador"
    SUPERVISOR = "supervisor"
    AUDITOR = "auditor"


class AuthToken(BaseModel):
    access_token: str
    token_type: str


class LoginCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def _normalize_username(cls, value: str) -> str:
        return normalize_username(value)


class UserRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=3, max_length=64)
    password: str
    confirm_password: str

    @field_validator("username")
    @classmethod
    def _normalize_username(cls, value: str) -> str:
        return normalize_username(value)

    @field_validator("password")
    @classmethod
    def _validate_password(cls, value: str) -> str:
        return validate_bcrypt_password(value)

    @model_validator(mode="after")
    def _check_passwords_match(self) -> "UserRegisterRequest":
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class RegisterResponse(BaseModel):
    user_id: int
    username: str
    roles: List[UserRole]
    is_active: bool
    branch_id: Optional[int] = None
    message: str

    model_config = ConfigDict(from_attributes=True)


class UserBase(BaseModel):
    tenant_id: int
    username: str = ""
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    branch_id: Optional[int] = None
    is_active: bool = True
    roles: List[UserRole] = []


class UserCreate(UserBase):
    password: str


class UserUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    branch_id: Optional[int] = None
    is_active: Optional[bool] = None
    roles: Optional[List[UserRole]] = None
    password: Optional[str] = None


class User(UserBase):
    user_id: int

    model_config = ConfigDict(from_attributes=True)


class UserStatusUpdate(BaseModel):
    is_active: bool


class UserRoleAssignment(BaseModel):
    roles: List[UserRole]


class UserBranchUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: Optional[int] = Field(default=None, ge=1)


class UserCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=3, max_length=64)
    first_name: Optional[str] = Field(default=None, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    email: Optional[str] = Field(default=None, max_length=255)
    password: str
    branch_id: Optional[int] = Field(default=None, ge=1)
    role: UserRole

    @field_validator("username")
    @classmethod
    def _normalize_username(cls, value: str) -> str:
        return normalize_username(value)

    @field_validator("password")
    @classmethod
    def _validate_password(cls, value: str) -> str:
        return validate_bcrypt_password(value)

    @field_validator("first_name", "last_name")
    @classmethod
    def _strip_optional(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("email")
    @classmethod
    def _normalize_and_validate_email(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not normalized:
            return None
        if not _EMAIL_RE.match(normalized):
            raise ValueError("Invalid email address")
        return normalized


class UserResponse(BaseModel):
    user_id: int
    tenant_id: int
    username: str = ""
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    branch_id: Optional[int] = None
    is_active: bool
    roles: List[UserRole]

    model_config = ConfigDict(from_attributes=True)


class UserProfileResponse(UserResponse):
    pass


class ProfileCredentialsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(..., min_length=1, max_length=128)
    username: Optional[str] = Field(default=None, min_length=3, max_length=64)
    new_password: Optional[str] = Field(default=None)
    confirm_new_password: Optional[str] = Field(default=None)

    @field_validator("username")
    @classmethod
    def _normalize_optional_username(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_username(value)

    @field_validator("new_password")
    @classmethod
    def _validate_optional_password(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return validate_bcrypt_password(value)

    @model_validator(mode="after")
    def _validate_credential_fields(self) -> "ProfileCredentialsUpdateRequest":
        if self.username is None and self.new_password is None:
            raise ValueError("At least one of username or new_password is required")
        if self.new_password is not None:
            if self.confirm_new_password is None:
                raise ValueError(
                    "confirm_new_password is required when updating password"
                )
            if self.new_password != self.confirm_new_password:
                raise ValueError("New passwords do not match")
        elif self.confirm_new_password is not None:
            raise ValueError("confirm_new_password cannot be set without new_password")
        return self


class ProfileCredentialsUpdateResponse(BaseModel):
    profile: UserProfileResponse
    access_token: str
    token_type: str = "bearer"
