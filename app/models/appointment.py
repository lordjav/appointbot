"""Appointment models."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class AppointmentStatus(StrEnum):
    """Appointment status enumeration."""

    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class AppointmentCreate(BaseModel):
    """Model for creating a new appointment."""

    user_id: str = Field(..., description="WhatsApp user ID (phone number)")
    user_name: str = Field(..., description="Client's full name")
    user_phone: str = Field(..., description="Client's contact phone number")
    user_email: str = Field(..., description="Client's email address")
    workshop_id: str = Field(..., description="Workshop ID")
    service_ids: list[str] = Field(..., description="List of service IDs for the appointment")
    scheduled_time: datetime = Field(..., description="Scheduled appointment time")
    motorcycle_brand: str = Field(..., description="Motorcycle brand")
    motorcycle_model: str = Field(..., description="Motorcycle model")
    motorcycle_mileage: int = Field(..., description="Current motorcycle mileage in km")
    notes: str = Field(default="", description="User notes or special requests")


class Appointment(BaseModel):
    """Appointment entity."""

    id: str = Field(..., description="Unique appointment ID")
    user_id: str = Field(..., description="WhatsApp user ID (phone number)")
    user_name: str = Field(..., description="Client's full name")
    user_phone: str = Field(..., description="Client's contact phone number")
    user_email: str = Field(..., description="Client's email address")
    workshop_id: str = Field(..., description="Workshop ID")
    service_ids: list[str] = Field(..., description="List of service IDs for the appointment")
    google_event_id: str = Field(..., description="Google Calendar event ID")
    scheduled_time: datetime = Field(..., description="Scheduled appointment time")
    duration_minutes: int = Field(..., description="Total appointment duration in minutes")
    motorcycle_brand: str = Field(..., description="Motorcycle brand")
    motorcycle_model: str = Field(..., description="Motorcycle model")
    motorcycle_mileage: int = Field(..., description="Current motorcycle mileage in km")
    status: AppointmentStatus = Field(
        default=AppointmentStatus.CONFIRMED, description="Appointment status"
    )
    notes: str = Field(default="", description="User notes or special requests")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC), description="Creation timestamp"
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC), description="Last update timestamp"
    )

    def to_dict(self) -> dict[str, Any]:
        """Convert to Firestore-compatible dictionary."""
        data = self.model_dump()
        if "status" in data and hasattr(data["status"], "value"):
            data["status"] = data["status"].value
        data["scheduled_time"] = data["scheduled_time"].isoformat()
        data["created_at"] = data["created_at"].isoformat()
        data["updated_at"] = data["updated_at"].isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Appointment":
        """Create from Firestore dictionary."""
        if isinstance(data.get("scheduled_time"), str):
            data["scheduled_time"] = datetime.fromisoformat(data["scheduled_time"])
        if isinstance(data.get("created_at"), str):
            data["created_at"] = datetime.fromisoformat(data["created_at"])
        if isinstance(data.get("updated_at"), str):
            data["updated_at"] = datetime.fromisoformat(data["updated_at"])
        if isinstance(data.get("status"), str):
            data["status"] = AppointmentStatus(data["status"])
        return cls.model_validate(data)
