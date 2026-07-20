"""Database port interfaces for multi-cloud abstraction."""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from app.models.appointment import Appointment, AppointmentCreate, AppointmentStatus
from app.models.conversation import Conversation, ConversationMessage, MessageRole
from app.models.service import Service
from app.models.workshop import Workshop


class AppointmentRepositoryPort(ABC):
    """Abstract port for appointment CRUD operations."""

    @abstractmethod
    async def get_by_id(self, appointment_id: str) -> Appointment | None:
        pass

    @abstractmethod
    async def get_by_user(
        self,
        user_id: str,
        status: AppointmentStatus | None = None,
    ) -> list[Appointment]:
        pass

    @abstractmethod
    async def get_by_workshop_and_time(
        self,
        workshop_id: str,
        start_time: datetime,
        end_time: datetime,
    ) -> list[Appointment]:
        pass

    @abstractmethod
    async def create(
        self,
        create_data: AppointmentCreate,
        google_event_id: str,
        duration_minutes: int,
    ) -> Appointment:
        pass

    @abstractmethod
    async def update_status(
        self,
        appointment_id: str,
        status: AppointmentStatus,
    ) -> Appointment | None:
        pass

    @abstractmethod
    async def update(
        self,
        appointment_id: str,
        updates: dict[str, Any],
    ) -> Appointment | None:
        pass

    @abstractmethod
    async def cancel(self, appointment_id: str) -> Appointment | None:
        pass

    @abstractmethod
    async def delete(self, appointment_id: str) -> None:
        pass


class ConversationRepositoryPort(ABC):
    """Abstract port for conversation management."""

    @abstractmethod
    async def get_today_conversation(self, user_id: str) -> Conversation | None:
        pass

    @abstractmethod
    async def get_or_create_today_conversation(self, user_id: str) -> Conversation:
        pass

    @abstractmethod
    async def get_context_messages(
        self,
        user_id: str,
        max_messages: int = 10,
    ) -> list[ConversationMessage]:
        pass

    @abstractmethod
    async def add_message(
        self,
        user_id: str,
        role: MessageRole,
        content: str,
    ) -> ConversationMessage:
        pass

    @abstractmethod
    async def add_user_message(self, user_id: str, content: str) -> ConversationMessage:
        pass

    @abstractmethod
    async def add_assistant_message(self, user_id: str, content: str) -> ConversationMessage:
        pass

    @abstractmethod
    async def clear_user_history(self, user_id: str) -> None:
        pass


class WorkshopRepositoryPort(ABC):
    """Abstract port for workshop CRUD operations."""

    @abstractmethod
    async def get_by_id(self, workshop_id: str) -> Workshop | None:
        pass

    @abstractmethod
    async def get_all_active(self) -> list[Workshop]:
        pass

    @abstractmethod
    async def create(self, workshop: Workshop) -> Workshop:
        pass

    @abstractmethod
    async def update(self, workshop: Workshop) -> Workshop:
        pass

    @abstractmethod
    async def delete(self, workshop_id: str) -> None:
        pass


class ServiceRepositoryPort(ABC):
    """Abstract port for service CRUD operations."""

    @abstractmethod
    async def get_by_id(self, service_id: str) -> Service | None:
        pass

    @abstractmethod
    async def get_all_active(self) -> list[Service]:
        pass

    @abstractmethod
    async def get_by_type(self, service_type: str) -> list[Service]:
        pass

    @abstractmethod
    async def get_duration_for_workshop(
        self,
        service_id: str,
        workshop_id: str,
    ) -> int | None:
        pass

    @abstractmethod
    async def is_available_at_workshop(
        self,
        service_id: str,
        workshop_id: str,
    ) -> bool:
        """Check if service is available at a specific workshop."""
        pass

    @abstractmethod
    async def create(self, service: Service) -> Service:
        pass

    @abstractmethod
    async def update(self, service: Service) -> Service:
        pass

    @abstractmethod
    async def delete(self, service_id: str) -> None:
        pass
