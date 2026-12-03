"""Pydantic request and response schemas with strict server-side validation."""

import re
from typing import Literal
from pydantic import BaseModel, EmailStr, Field, field_validator


class ChatRequest(BaseModel):
    """Incoming payload for the chatbot endpoint."""

    session_id: str = Field(..., min_length=1, max_length=100)
    message: str = Field(..., min_length=1, max_length=1000)

    @field_validator("session_id", "message")
    @classmethod
    def strip_and_require_non_empty(cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank strings."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty.")
        return cleaned


class ChatResponse(BaseModel):
    """Structured response returned by POST /api/chat."""

    session_id: str
    reply: str
    source: Literal["gemini", "knowledge_base"]


class LeadCreate(BaseModel):
    """Validated lead capture submission from the landing page form."""

    name: str = Field(..., min_length=2, max_length=80)
    email: EmailStr
    phone: str = Field(..., min_length=10, max_length=20)
    interest: str = Field(..., min_length=2, max_length=120)
    message: str = Field(default="", max_length=1000)
    website: str = Field(default="", max_length=200)
    source: str = Field(default="web_form", max_length=50)

    @field_validator("name", "interest", "message", "source")
    @classmethod
    def clean_text(cls, value: str) -> str:
        """Normalize leading and trailing whitespace."""
        return value.strip()

    @field_validator("name")
    @classmethod
    def validate_name_length(cls, value: str) -> str:
        """Ensure stripped name meets the 2-80 character rule."""
        if len(value) < 2 or len(value) > 80:
            raise ValueError("Name must be between 2 and 80 characters.")
        return value

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        """Accept common formatting characters while enforcing 10-15 digits."""
        cleaned = value.strip()
        if not re.fullmatch(r"[+\d\s().-]+", cleaned):
            raise ValueError("Phone number contains invalid characters.")
        digits = re.sub(r"\D", "", cleaned)
        if len(digits) < 10 or len(digits) > 15:
            raise ValueError("Phone number must contain between 10 and 15 digits.")
        return cleaned


class LeadStatusUpdate(BaseModel):
    """Payload for updating a lead's workflow status in the admin dashboard."""

    status: Literal["new", "contacted", "closed"]
