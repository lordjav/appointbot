"""Appointment repository for Firestore operations."""

import logging
import uuid
from datetime import datetime
from typing import Any

from app.infrastructure.gcp.firestore.client import FirestoreClient
from app.infrastructure.ports.database import AppointmentRepositoryPort
from app.models.appointment import Appointment, AppointmentCreate, AppointmentStatus
from app.utils.timezone import bogota_now

logger = logging.getLogger(__name__)

COLLECTION_NAME = "appointments"


class AppointmentRepository(AppointmentRepositoryPort):
    """Repository for appointment CRUD operations."""

    def __init__(self, client: FirestoreClient) -> None:
        """Initialize repository with Firestore client."""
        self.client = client

    async def get_by_id(self, appointment_id: str) -> Appointment | None:
        """
        Get appointment by ID.

        Args:
            appointment_id: Appointment ID

        Returns:
            Appointment or None if not found
        """
        data = await self.client.get_document(COLLECTION_NAME, appointment_id)
        if data:
            return Appointment.from_dict(data)
        return None

    async def get_by_user(
        self,
        user_id: str,
        status: AppointmentStatus | None = None,
    ) -> list[Appointment]:
        """
        Get appointments for a user.

        Args:
            user_id: User ID (phone number)
            status: Optional status filter

        Returns:
            List of user's appointments
        """
        filters: list[tuple[str, str, Any]] = [("user_id", "==", user_id)]
        if status:
            filters.append(("status", "==", status.value))

        results = await self.client.query_documents(
            COLLECTION_NAME,
            filters=filters,
            order_by="scheduled_time",
            order_direction="DESCENDING",
        )
        return [Appointment.from_dict(data) for data in results]

    async def get_by_workshop_and_time(
        self,
        workshop_id: str,
        start_time: datetime,
        end_time: datetime,
    ) -> list[Appointment]:
        """
        Get appointments for a workshop within a time range.

        Args:
            workshop_id: Workshop ID
            start_time: Start of time range
            end_time: End of time range

        Returns:
            List of appointments in the time range
        """
        # Convert to ISO strings for Firestore query
        start_iso = start_time.isoformat()
        end_iso = end_time.isoformat()

        results = await self.client.query_documents(
            COLLECTION_NAME,
            filters=[
                ("workshop_id", "==", workshop_id),
                ("scheduled_time", ">=", start_iso),
                ("scheduled_time", "<", end_iso),
                ("status", "==", AppointmentStatus.CONFIRMED.value),
            ],
        )
        return [Appointment.from_dict(data) for data in results]

    async def create(
        self,
        create_data: AppointmentCreate,
        google_event_id: str,
        duration_minutes: int,
    ) -> Appointment:
        """
        Create a new appointment.

        Args:
            create_data: Appointment creation data
            google_event_id: Google Calendar event ID
            duration_minutes: Appointment duration

        Returns:
            Created appointment
        """
        now = bogota_now()
        appointment = Appointment(
            id=str(uuid.uuid4()),
            user_id=create_data.user_id,
            user_name=create_data.user_name,
            user_phone=create_data.user_phone,
            user_email=create_data.user_email,
            workshop_id=create_data.workshop_id,
            service_ids=create_data.service_ids,
            google_event_id=google_event_id,
            scheduled_time=create_data.scheduled_time,
            duration_minutes=duration_minutes,
            motorcycle_brand=create_data.motorcycle_brand,
            motorcycle_model=create_data.motorcycle_model,
            motorcycle_mileage=create_data.motorcycle_mileage,
            status=AppointmentStatus.CONFIRMED,
            notes=create_data.notes,
            created_at=now,
            updated_at=now,
        )

        await self.client.set_document(
            COLLECTION_NAME,
            appointment.id,
            appointment.to_dict(),
        )
        logger.info("Created appointment: %s for user %s", appointment.id, appointment.user_id)
        return appointment

    async def update_status(
        self,
        appointment_id: str,
        status: AppointmentStatus,
    ) -> Appointment | None:
        """
        Update appointment status.

        Args:
            appointment_id: Appointment ID
            status: New status

        Returns:
            Updated appointment or None if not found
        """
        appointment = await self.get_by_id(appointment_id)
        if not appointment:
            return None

        appointment.status = status
        appointment.updated_at = bogota_now()

        await self.client.update_document(
            COLLECTION_NAME,
            appointment_id,
            {
                "status": status.value,
                "updated_at": appointment.updated_at.isoformat(),
            },
        )
        logger.info("Updated appointment %s status to %s", appointment_id, status.value)
        return appointment

    async def update(
        self,
        appointment_id: str,
        updates: dict[str, Any],
    ) -> Appointment | None:
        """
        Update appointment fields.

        Args:
            appointment_id: Appointment ID
            updates: Dictionary of fields to update

        Returns:
            Updated appointment or None if not found
        """
        appointment = await self.get_by_id(appointment_id)
        if not appointment:
            return None

        # Always update the updated_at timestamp
        now = bogota_now()
        updates["updated_at"] = now.isoformat()

        # Serialize datetime fields if present
        if "scheduled_time" in updates and isinstance(updates["scheduled_time"], datetime):
            updates["scheduled_time"] = updates["scheduled_time"].isoformat()

        await self.client.update_document(COLLECTION_NAME, appointment_id, updates)
        logger.info("Updated appointment %s: %s", appointment_id, list(updates.keys()))

        # Return refreshed appointment
        return await self.get_by_id(appointment_id)

    async def cancel(self, appointment_id: str) -> Appointment | None:
        """
        Cancel an appointment.

        Args:
            appointment_id: Appointment ID

        Returns:
            Cancelled appointment or None if not found
        """
        return await self.update_status(appointment_id, AppointmentStatus.CANCELLED)

    async def delete(self, appointment_id: str) -> None:
        """
        Delete an appointment.

        Args:
            appointment_id: Appointment ID to delete
        """
        await self.client.delete_document(COLLECTION_NAME, appointment_id)
        logger.info("Deleted appointment: %s", appointment_id)
