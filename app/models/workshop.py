"""Workshop models."""

from datetime import time
from typing import Any

from pydantic import BaseModel, Field


class WorkshopSchedule(BaseModel):
    """Workshop operating schedule for a single day."""

    day: str = Field(..., description="Day of week (monday, tuesday, etc.)")
    open_time: time = Field(..., description="Opening time")
    close_time: time = Field(..., description="Closing time")

    is_closed: bool = Field(default=False, description="Whether workshop is closed this day")
    work_start: time | None = Field(
        default=None, description="Time when mechanic work starts (if different from open_time)"
    )
    reception_start: time | None = Field(
        default=None, description="Motorcycle reception start time"
    )
    reception_end: time | None = Field(default=None, description="Motorcycle reception end time")

    def is_within_hours(self, check_time: time) -> bool:
        """Check if a given time is within operating hours (excluding lunch)."""
        if self.is_closed:
            return False

        # Check if outside operating hours
        if check_time < self.open_time or check_time >= self.close_time:
            return False

        return True


class Workshop(BaseModel):
    """Workshop entity."""

    id: str = Field(..., description="Unique workshop ID")
    name: str = Field(..., description="Workshop name")
    google_calendar_id: str = Field(..., description="Google Calendar ID for this workshop")
    address: str = Field(default="", description="Physical address")
    phone: str = Field(default="", description="Contact phone number")
    mechanics: int = Field(default=1, description="Number of mechanics at workshop")
    multibrand_allowed: bool = Field(
        default=False,
        description="True=accepts all motorcycle brands, False=Royal Enfield only",
    )
    schedule: list[WorkshopSchedule] = Field(
        default_factory=list, description="Weekly operating schedule"
    )
    max_concurrent_appointments: int = Field(
        default=1, description="Maximum concurrent appointments"
    )
    active: bool = Field(default=True, description="Whether workshop is currently active")

    @property
    def capacity(self) -> int:
        """Get current capacity (number of mechanics)."""
        return min(self.mechanics, self.max_concurrent_appointments) if self.mechanics > 0 else 0

    def get_schedule_for_day(self, day: str) -> WorkshopSchedule | None:
        """Get schedule for a specific day of the week."""
        day_lower = day.lower()
        for schedule in self.schedule:
            if schedule.day.lower() == day_lower:
                return schedule
        return None

    def to_dict(self) -> dict[str, Any]:
        """Convert to Firestore-compatible dictionary."""
        data = self.model_dump()
        # Convert time objects to strings for Firestore
        for schedule in data.get("schedule", []):
            schedule["open_time"] = schedule["open_time"].isoformat()
            schedule["close_time"] = schedule["close_time"].isoformat()

            if schedule.get("work_start"):
                schedule["work_start"] = schedule["work_start"].isoformat()
            if schedule.get("reception_start"):
                schedule["reception_start"] = schedule["reception_start"].isoformat()
            if schedule.get("reception_end"):
                schedule["reception_end"] = schedule["reception_end"].isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Workshop":
        """Create from Firestore dictionary."""
        for schedule in data.get("schedule", []):
            if isinstance(schedule.get("open_time"), str):
                schedule["open_time"] = time.fromisoformat(schedule["open_time"])
            if isinstance(schedule.get("close_time"), str):
                schedule["close_time"] = time.fromisoformat(schedule["close_time"])

            if isinstance(schedule.get("work_start"), str):
                schedule["work_start"] = time.fromisoformat(schedule["work_start"])
            if isinstance(schedule.get("reception_start"), str):
                schedule["reception_start"] = time.fromisoformat(schedule["reception_start"])
            if isinstance(schedule.get("reception_end"), str):
                schedule["reception_end"] = time.fromisoformat(schedule["reception_end"])
        return cls.model_validate(data)
