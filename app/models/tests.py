"""Unit tests for Pydantic models."""

from datetime import time

from app.models.appointment import AppointmentCreate, AppointmentStatus
from app.models.conversation import Conversation, MessageRole
from app.models.service import Service, ServiceException
from app.models.workshop import Workshop, WorkshopSchedule


class TestWorkshopModels:
    """Tests for workshop-related models."""

    def test_workshop_schedule_within_hours(self) -> None:
        """Test schedule hour checking."""
        schedule = WorkshopSchedule(
            day="monday",
            open_time=time(8, 0),
            close_time=time(18, 0),
        )

        # Valid times
        assert schedule.is_within_hours(time(8, 0)) is True
        assert schedule.is_within_hours(time(10, 30)) is True
        assert schedule.is_within_hours(time(17, 59)) is True
        assert schedule.is_within_hours(time(12, 0)) is True
        assert schedule.is_within_hours(time(12, 30)) is True
        assert schedule.is_within_hours(time(13, 0)) is True

        # Outside hours
        assert schedule.is_within_hours(time(7, 59)) is False
        assert schedule.is_within_hours(time(18, 0)) is False

    def test_workshop_schedule_closed_day(self) -> None:
        """Test closed day schedule."""
        schedule = WorkshopSchedule(
            day="sunday",
            open_time=time(8, 0),
            close_time=time(18, 0),
            is_closed=True,
        )
        assert schedule.is_within_hours(time(10, 0)) is False

    def test_workshop_capacity(self) -> None:
        """Test workshop capacity calculation."""
        workshop = Workshop(
            id="ws-1",
            name="Taller Central",
            google_calendar_id="calendar@group.calendar.google.com",
            mechanics=3,
            max_concurrent_appointments=2,
        )
        assert workshop.capacity == 2

    def test_workshop_serialization(self) -> None:
        """Test workshop to/from dict conversion."""
        workshop = Workshop(
            id="ws-1",
            name="Taller Central",
            google_calendar_id="calendar@group.calendar.google.com",
            schedule=[
                WorkshopSchedule(
                    day="monday",
                    open_time=time(8, 0),
                    close_time=time(18, 0),
                )
            ],
        )
        data = workshop.to_dict()
        restored = Workshop.from_dict(data)
        assert restored.id == workshop.id
        assert restored.schedule[0].open_time == time(8, 0)


class TestServiceModels:
    """Tests for service models."""

    def test_service_fallback_to_default(self) -> None:
        """Test service uses default when no exception exists."""
        service = Service(
            id="svc-1",
            name="Revisión obligatoria",
            type="maintenance",
            duration_default=30,
        )
        assert service.get_duration_for_workshop("unknown-workshop") == 30

    def test_service_uses_exception(self) -> None:
        """Test service uses workshop-specific exception."""
        service = Service(
            id="svc-1",
            name="Revisión obligatoria",
            type="maintenance",
            duration_default=30,
            exceptions=[
                ServiceException(
                    workshop_id="ws-premium",
                    available=False,
                )
            ],
        )
        assert service.is_available_at_workshop("ws-premium") is False
        # Other workshops use default
        assert service.get_duration_for_workshop("ws-other") == 30

    def test_service_serialization(self) -> None:
        """Test service to/from dict conversion."""
        service = Service(
            id="svc-1",
            name="Revisión obligatoria",
            type="maintenance",
            duration_default=30,
        )
        data = service.to_dict()
        assert data["duration_default"] == 30
        restored = Service.from_dict(data)
        assert restored.duration_default == 30


class TestAppointmentModels:
    """Tests for appointment models."""

    def test_appointment_create(self) -> None:
        """Test appointment creation model."""
        from datetime import datetime

        create = AppointmentCreate(
            user_id="+573001234567",
            user_name="John Doe",
            user_phone="+573001234567",
            user_email="john@example.com",
            motorcycle_brand="Yamaha",
            motorcycle_model="MT-09",
            motorcycle_mileage=15000,
            workshop_id="ws-1",
            service_ids=["svc-1", "svc-2"],
            scheduled_time=datetime(2026, 2, 15, 10, 0),
        )
        assert create.workshop_id == "ws-1"
        assert len(create.service_ids) == 2

    def test_appointment_status_values(self) -> None:
        """Test appointment status enum."""
        assert AppointmentStatus.CONFIRMED.value == "confirmed"
        assert AppointmentStatus.CANCELLED.value == "cancelled"


class TestConversationModels:
    """Tests for conversation models."""

    def test_conversation_add_message(self) -> None:
        """Test adding messages to conversation."""
        conversation = Conversation(user_id="+573001234567", date="2026-02-01")
        conversation.add_message(MessageRole.USER, "Hola")
        conversation.add_message(MessageRole.ASSISTANT, "¡Hola! ¿En qué puedo ayudarte?")

        assert len(conversation.messages) == 2
        assert conversation.messages[0].role == MessageRole.USER
        assert conversation.messages[1].role == MessageRole.ASSISTANT

    def test_conversation_recent_messages(self) -> None:
        """Test getting recent messages."""
        conversation = Conversation(user_id="+573001234567", date="2026-02-01")
        for i in range(15):
            conversation.add_message(MessageRole.USER, f"Message {i}")

        recent = conversation.get_recent_messages(5)
        assert len(recent) == 5
        assert recent[0].content == "Message 10"
        assert recent[4].content == "Message 14"

    def test_conversation_serialization(self) -> None:
        """Test conversation to/from dict conversion."""
        conversation = Conversation(user_id="+573001234567", date="2026-02-01")
        conversation.add_message(MessageRole.USER, "Test")

        data = conversation.to_dict()
        restored = Conversation.from_dict(data)
        assert restored.user_id == conversation.user_id
        assert len(restored.messages) == 1
        assert restored.messages[0].content == "Test"
