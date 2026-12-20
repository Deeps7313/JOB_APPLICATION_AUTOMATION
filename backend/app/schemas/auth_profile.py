from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class AuthSessionResponse(BaseModel):
    user_id: UUID
    email: EmailStr
    role: str
    csrf_token: str


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    candidate_id: UUID
    full_name: str
    headline: str | None = None
    phone: str | None = None
    location: str | None = None
    education_summary: str | None = None
    graduation_year: int | None = Field(default=None, ge=1970, le=2035)
    years_of_experience: float = Field(default=0.0, ge=0.0, le=50.0)


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    headline: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=32)
    location: str | None = Field(default=None, max_length=120)
    education_summary: str | None = Field(default=None, max_length=1000)
    graduation_year: int | None = Field(default=None, ge=1970, le=2035)
    years_of_experience: float = Field(default=0.0, ge=0.0, le=50.0)


class PreferencesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    candidate_id: UUID
    target_roles: list[str]
    preferred_locations: list[str]
    work_modes: list[Literal["remote", "hybrid", "onsite"]]
    min_expected_salary: int | None = Field(default=None, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    skills: list[str]


class PreferencesUpdateRequest(BaseModel):
    target_roles: list[str] = Field(default_factory=list, max_length=20)
    preferred_locations: list[str] = Field(default_factory=list, max_length=20)
    work_modes: list[Literal["remote", "hybrid", "onsite"]] = Field(default_factory=list)
    min_expected_salary: int | None = Field(default=None, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    skills: list[str] = Field(default_factory=list, max_length=100)
