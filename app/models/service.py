"""Service models with fallback logic for workshop-specific exceptions."""

from typing import Any

from pydantic import BaseModel, Field


class ServiceException(BaseModel):
    """Workshop-specific availability exception."""

    workshop_id: str = Field(..., description="Workshop ID this exception applies to")
    available: bool = Field(..., description="Whether service is available at this workshop")


class Service(BaseModel):
    """Service offered by workshops."""

    id: str = Field(..., description="Unique service ID")
    name: str = Field(..., description="Service name")
    description: str = Field(default="", description="Service description")
    type: str = Field(..., description="Service type (maintenance, repair, inspection, etc.)")
    duration_default: int = Field(..., description="Default duration in minutes")
    exceptions: list[ServiceException] = Field(
        default_factory=list, description="Workshop-specific availability overrides"
    )
    active: bool = Field(default=True, description="Whether service is currently offered")

    def get_duration_for_workshop(self, workshop_id: str) -> int:
        """
        Get duration for a specific workshop.

        Returns default duration (no per-workshop overrides).
        """
        return self.duration_default

    def is_available_at_workshop(self, workshop_id: str) -> bool:
        """
        Check if service is available at a specific workshop.

        If no exception exists for the workshop, service is available by default.
        """
        for exception in self.exceptions:
            if exception.workshop_id == workshop_id:
                return exception.available
        return True  # Default: available everywhere

    def to_dict(self) -> dict[str, Any]:
        """Convert to Firestore-compatible dictionary."""
        return self.model_dump()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Service":
        """Create from Firestore dictionary."""
        return cls.model_validate(data)
