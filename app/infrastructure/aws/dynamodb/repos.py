"""DynamoDB single-table repositories."""

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from app.infrastructure.aws.dynamodb.client import DynamoDBClient
from app.infrastructure.ports.database import (
    AppointmentRepositoryPort,
    ConversationRepositoryPort,
    ServiceRepositoryPort,
    WorkshopRepositoryPort,
)
from app.models.appointment import Appointment, AppointmentCreate, AppointmentStatus
from app.models.conversation import Conversation, ConversationMessage, MessageRole
from app.models.service import Service
from app.models.workshop import Workshop
from app.utils.timezone import bogota_now, is_within_24h, today_bogota

logger = logging.getLogger(__name__)


class MessageIdempotencyRepository:
    """DynamoDB repository for tracking processed WhatsApp messages."""

    def __init__(self, client: DynamoDBClient) -> None:
        self.client = client

    def _pk(self, message_id: str) -> str:
        return f"WHATSAPP_MSG#{message_id}"

    def _sk(self) -> str:
        return "PROCESSED"

    def is_message_processed(self, message_id: str) -> bool:
        """Check if a message has already been processed."""
        item = self.client.get_item(self._pk(message_id), self._sk())
        return item is not None

    def mark_message_processed(self, message_id: str, user_id: str) -> None:
        """Mark a message as processed with TTL for automatic cleanup."""
        now = bogota_now()
        # TTL: messages expire after 7 days (WhatsApp typically retries within 24h)
        ttl = int((now + timedelta(days=7)).timestamp())

        item = {
            "PK": self._pk(message_id),
            "SK": self._sk(),
            "message_id": message_id,
            "user_id": user_id,
            "processed_at": now.isoformat(),
            "ttl": ttl,
        }
        self.client.put_item(item)
        logger.info("Marked message as processed: %s", message_id)


class WorkshopRepository(WorkshopRepositoryPort):
    """DynamoDB Workshop repository."""

    PK = "WORKSHOP"

    def __init__(self, client: DynamoDBClient) -> None:
        self.client = client

    def _pk(self) -> str:
        return self.PK

    def _sk(self, workshop_id: str) -> str:
        return workshop_id

    async def get_by_id(self, workshop_id: str) -> Workshop | None:
        item = self.client.get_item(self._pk(), self._sk(workshop_id))
        return Workshop.from_dict(item) if item else None

    async def get_all_active(self) -> list[Workshop]:
        items = self.client.query_by_pk(self._pk())
        return [Workshop.from_dict(item) for item in items]

    async def create(self, workshop: Workshop) -> Workshop:
        item = workshop.to_dict()
        item["PK"] = self._pk()
        item["SK"] = self._sk(workshop.id)
        self.client.put_item(item)
        return workshop

    async def update(self, workshop: Workshop) -> Workshop:
        return await self.create(workshop)  # Overwrite

    async def delete(self, workshop_id: str) -> None:
        self.client.delete_item(self._pk(), self._sk(workshop_id))


class ServiceRepository(ServiceRepositoryPort):
    """DynamoDB Service repository."""

    PK = "SERVICE"

    def __init__(self, client: DynamoDBClient) -> None:
        self.client = client

    def _pk(self) -> str:
        return self.PK

    def _sk(self, service_id: str) -> str:
        return service_id

    async def get_by_id(self, service_id: str) -> Service | None:
        item = self.client.get_item(self._pk(), self._sk(service_id))
        return Service.from_dict(item) if item else None

    async def get_all_active(self) -> list[Service]:
        items = self.client.query_by_pk(self._pk())
        return [Service.from_dict(item) for item in items]

    async def get_by_type(self, service_type: str) -> list[Service]:
        all_services = await self.get_all_active()
        return [s for s in all_services if s.type == service_type]

    async def get_duration_for_workshop(self, service_id: str, workshop_id: str) -> int | None:
        service = await self.get_by_id(service_id)
        return service.get_duration_for_workshop(workshop_id) if service else None

    async def is_available_at_workshop(self, service_id: str, workshop_id: str) -> bool:
        service = await self.get_by_id(service_id)
        return service.is_available_at_workshop(workshop_id) if service else False

    async def create(self, service: Service) -> Service:
        item = service.to_dict()
        item["PK"] = self._pk()
        item["SK"] = self._sk(service.id)
        self.client.put_item(item)
        return service

    async def update(self, service: Service) -> Service:
        return await self.create(service)

    async def delete(self, service_id: str) -> None:
        self.client.delete_item(self._pk(), self._sk(service_id))


class AppointmentRepository(AppointmentRepositoryPort):
    """DynamoDB Appointment repository."""

    def __init__(self, client: DynamoDBClient) -> None:
        self.client = client

    def _pk(self, user_id: str) -> str:
        return f"USER#{user_id}"

    def _sk(self, appointment_id: str) -> str:
        return f"APPOINTMENT#{appointment_id}"

    async def get_by_id(self, appointment_id: str) -> Appointment | None:
        # Since we use USER as PK, finding exactly by ID without user requires a GSI
        # Let's index APPOINTMENT as GSI2PK if we need global ID lookup
        # Or we can query GSI1 if we indexed it
        # Actually in Firestore it was global. We'll add GSI2 exactly for this lookup
        # PK=APPOINTMENT#{id}, SK=PROFILE or GSI1
        # Let's assume we maintain a global lookup item: PK=APPOINTMENT#{id}, SK=META
        item = self.client.get_item(f"APPOINTMENT#{appointment_id}", "META")
        return Appointment.from_dict(item) if item else None

    async def get_by_user(
        self, user_id: str, status: AppointmentStatus | None = None
    ) -> list[Appointment]:
        items = self.client.query_with_sk_begins_with(
            self._pk(user_id), "APPOINTMENT#", descending=True
        )
        appointments = [Appointment.from_dict(item) for item in items]
        if status:
            appointments = [a for a in appointments if a.status == status]
        return appointments

    async def get_by_workshop_and_time(
        self, workshop_id: str, start_time: datetime, end_time: datetime
    ) -> list[Appointment]:
        start_iso = start_time.isoformat()
        end_iso = end_time.isoformat()
        items = self.client.query_gsi1_between(f"WORKSHOP#{workshop_id}", start_iso, end_iso)
        return [
            Appointment.from_dict(item)
            for item in items
            if item.get("status") == AppointmentStatus.CONFIRMED.value
        ]

    async def create(
        self,
        create_data: AppointmentCreate,
        google_event_id: str,
        duration_minutes: int,
    ) -> Appointment:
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

        item = appointment.to_dict()

        # User index
        user_item = dict(item)
        user_item["PK"] = self._pk(appointment.user_id)
        user_item["SK"] = self._sk(appointment.id)
        self.client.put_item(user_item)

        # Global lookup index
        meta_item = dict(item)
        meta_item["PK"] = f"APPOINTMENT#{appointment.id}"
        meta_item["SK"] = "META"
        self.client.put_item(meta_item)

        # Workshop schedule GSI1 target
        ws_item = dict(item)
        ws_item["PK"] = f"APPOINTMENT_WS#{appointment.id}"
        ws_item["SK"] = "SCHEDULE"
        ws_item["GSI1PK"] = f"WORKSHOP#{appointment.workshop_id}"
        ws_item["GSI1SK"] = appointment.scheduled_time.isoformat()
        self.client.put_item(ws_item)

        logger.info("Created appointment in DynamoDB: %s", appointment.id)
        return appointment

    async def update_status(
        self, appointment_id: str, status: AppointmentStatus
    ) -> Appointment | None:
        appointment = await self.get_by_id(appointment_id)
        if not appointment:
            return None
        return await self.update(appointment_id, {"status": status})

    async def update(self, appointment_id: str, updates: dict[str, Any]) -> Appointment | None:
        appointment = await self.get_by_id(appointment_id)
        if not appointment:
            return None

        # Just re-saving everything to all indexes to keep it simple in DynamoDB instead of partial updates everywhere
        # Updating the object:
        for k, v in updates.items():
            if k == "scheduled_time" and isinstance(v, str):
                v = datetime.fromisoformat(v)
            setattr(appointment, k, v)

        appointment.updated_at = bogota_now()

        # We need to recreate the index entries completely since time might have changed
        # We delete the old ones
        self.client.delete_item(self._pk(appointment.user_id), self._sk(appointment.id))
        self.client.delete_item(f"APPOINTMENT#{appointment.id}", "META")
        self.client.delete_item(f"APPOINTMENT_WS#{appointment.id}", "SCHEDULE")

        # Then create again with new values basically reusing create logic without recreating ID
        # For simplicity, we just inject directly
        item = appointment.to_dict()

        user_item = dict(item)
        user_item["PK"] = self._pk(appointment.user_id)
        user_item["SK"] = self._sk(appointment.id)
        self.client.put_item(user_item)

        meta_item = dict(item)
        meta_item["PK"] = f"APPOINTMENT#{appointment.id}"
        meta_item["SK"] = "META"
        self.client.put_item(meta_item)

        ws_item = dict(item)
        ws_item["PK"] = f"APPOINTMENT_WS#{appointment.id}"
        ws_item["SK"] = "SCHEDULE"
        ws_item["GSI1PK"] = f"WORKSHOP#{appointment.workshop_id}"
        ws_item["GSI1SK"] = appointment.scheduled_time.isoformat()
        self.client.put_item(ws_item)

        return appointment

    async def cancel(self, appointment_id: str) -> Appointment | None:
        return await self.update_status(appointment_id, AppointmentStatus.CANCELLED)

    async def delete(self, appointment_id: str) -> None:
        appointment = await self.get_by_id(appointment_id)
        if appointment:
            self.client.delete_item(self._pk(appointment.user_id), self._sk(appointment.id))
            self.client.delete_item(f"APPOINTMENT#{appointment.id}", "META")
            self.client.delete_item(f"APPOINTMENT_WS#{appointment.id}", "SCHEDULE")


class ConversationRepository(ConversationRepositoryPort):
    """DynamoDB Conversation repository."""

    def __init__(self, client: DynamoDBClient) -> None:
        self.client = client

    def _pk(self, user_id: str) -> str:
        return f"USER#{user_id}"

    def _sk(self, date: str) -> str:
        return f"CONVERSATION#{date}"

    async def get_today_conversation(self, user_id: str) -> Conversation | None:
        date = today_bogota()
        item = self.client.get_item(self._pk(user_id), self._sk(date))
        return Conversation.from_dict(item) if item else None

    async def get_or_create_today_conversation(self, user_id: str) -> Conversation:
        conversation = await self.get_today_conversation(user_id)
        if conversation:
            return conversation

        conversation = Conversation(user_id=user_id, date=today_bogota(), messages=[])
        await self._save_conversation(conversation)
        return conversation

    async def get_context_messages(
        self, user_id: str, max_messages: int = 10
    ) -> list[ConversationMessage]:
        conversation = await self.get_today_conversation(user_id)
        if not conversation or not conversation.messages:
            yesterday = await self._get_yesterday_conversation(user_id)
            if yesterday and yesterday.messages:
                last_msg_time = yesterday.last_message_timestamp
                if last_msg_time and is_within_24h(last_msg_time):
                    all_messages = yesterday.messages + (
                        conversation.messages if conversation else []
                    )
                    return all_messages[-max_messages:]
            return []

        last_msg_time = conversation.last_message_timestamp
        if last_msg_time and not is_within_24h(last_msg_time):
            return []

        return conversation.get_recent_messages(max_messages)

    async def add_message(
        self, user_id: str, role: MessageRole, content: str
    ) -> ConversationMessage:
        conversation = await self.get_or_create_today_conversation(user_id)
        message = conversation.add_message(role, content)
        await self._save_conversation(conversation)
        return message

    async def add_user_message(self, user_id: str, content: str) -> ConversationMessage:
        return await self.add_message(user_id, MessageRole.USER, content)

    async def add_assistant_message(self, user_id: str, content: str) -> ConversationMessage:
        return await self.add_message(user_id, MessageRole.ASSISTANT, content)

    async def _save_conversation(self, conversation: Conversation) -> None:
        item = conversation.to_dict()
        item["PK"] = self._pk(conversation.user_id)
        item["SK"] = self._sk(conversation.date)
        self.client.put_item(item)

    async def _get_yesterday_conversation(self, user_id: str) -> Conversation | None:
        now = bogota_now()
        yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        item = self.client.get_item(self._pk(user_id), self._sk(yesterday))
        return Conversation.from_dict(item) if item else None

    async def clear_user_history(self, user_id: str) -> None:
        date = today_bogota()
        self.client.delete_item(self._pk(user_id), self._sk(date))
