import re
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class UserRole(str, Enum):
    ADMINISTRADOR = "administrador"
    SUPERVISOR = "supervisor"
    AUDITOR = "auditor"


class AuthToken(BaseModel):
    access_token: str
    token_type: str


class LoginCredentials(BaseModel):
    email: str
    password: str


class UserBase(BaseModel):
    tenant_id: int
    first_name: str
    last_name: str
    email: str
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


class UserCreateRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    branch_id: Optional[int] = Field(default=None, ge=1)
    role: UserRole

    @field_validator("first_name", "last_name")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty")
        return cleaned

    @field_validator("email")
    @classmethod
    def _normalize_and_validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not _EMAIL_RE.match(normalized):
            raise ValueError("Invalid email address")
        return normalized


class UserResponse(BaseModel):
    user_id: int
    tenant_id: int
    first_name: str
    last_name: str
    email: str
    branch_id: Optional[int] = None
    is_active: bool
    roles: List[UserRole]

    model_config = ConfigDict(from_attributes=True)
