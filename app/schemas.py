from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .constants import STATES

SocialCategory = Literal["General", "OBC", "SC", "ST", "EWS"]
Gender = Literal["Male", "Female", "Other"]
Education = Literal["Under 12th", "12th Pass", "Diploma", "Graduated", "Post Graduated", "PhD"]


class SignupIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    username: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.]{3,30}$")
    phone: str | None = Field(default=None, max_length=20)
    country: str = "India"
    state: str = Field(min_length=2, max_length=80)
    annual_income: float = Field(ge=0)
    category: SocialCategory
    gender: Gender
    age: int = Field(ge=0, le=120)
    education: Education

    @model_validator(mode="after")
    def _state_check(self):
        if self.country.strip().lower() == "india":
            match = {s.lower(): s for s in STATES}.get(self.state.strip().lower())
            if not match:
                raise ValueError("Unknown Indian state/UT; use /meta/options for valid values")
            self.state = match
        return self


class LoginIn(BaseModel):
    identifier: str  # username or email
    password: str
    captcha_id: str | None = None
    captcha_answer: str | None = None


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    phone: str | None = None
    state: str | None = None
    annual_income: float | None = Field(default=None, ge=0)
    category: SocialCategory | None = None
    gender: Gender | None = None
    age: int | None = Field(default=None, ge=0, le=120)
    education: Education | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    username: str
    phone: str | None
    country: str
    state: str
    annual_income: float
    category: str
    gender: str
    age: int
    education: str
    extra_profile: dict
    created_at: datetime


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=128)


class DeleteAccountIn(BaseModel):
    password: str


class ForgotIn(BaseModel):
    identifier: str


class VerifyOtpIn(BaseModel):
    identifier: str
    otp: str = Field(min_length=6, max_length=6)


class ResetPasswordIn(BaseModel):
    reset_token: str
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str

    @model_validator(mode="after")
    def _match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class DiscoverIn(BaseModel):
    category_slug: str | None = None
    query: str | None = Field(default=None, min_length=2, max_length=100)
    force_refresh: bool = False

    @model_validator(mode="after")
    def _one_of(self):
        if bool(self.category_slug) == bool(self.query):
            raise ValueError("Provide exactly one of category_slug or query")
        return self


class AnswersIn(BaseModel):
    answers: dict[str, Any]


class PushKeys(BaseModel):
    p256dh: str
    auth: str


class PushSubIn(BaseModel):
    endpoint: str
    keys: PushKeys


class CartIn(BaseModel):
    scheme_id: int


class SimulateIn(BaseModel):
    category_key: str
    region_key: str | None = None
    scheme: dict[str, Any]
