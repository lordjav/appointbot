"""Unit tests for database module."""

import sys
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from app.models.appointment import AppointmentCreate, AppointmentStatus
from app.models.conversation import MessageRole
from app.models.service import Service, ServiceException
from app.models.workshop import Workshop

sys.modules["google.cloud"] = MagicMock()
sys.modules["google.cloud.firestore"] = MagicMock()

from app.infrastructure.gcp.firestore.appointments import AppointmentRepository  # noqa: E402
from app.infrastructure.gcp.firestore.conversations import ConversationRepository  # noqa: E402
from app.infrastructure.gcp.firestore.services import ServiceRepository  # noqa: E402
from app.infrastructure.gcp.firestore.workshops import WorkshopRepository  # noqa: E402


class MockFirestoreClient:
    """Mock Firestore client for testing."""

    def __init__(self) -> None:
        self.documents: dict[str, dict] = {}

    async def get_document(self, collection: str, doc_id: str) -> dict | None:
        key = f"{collection}/{doc_id}"
        return self.documents.get(key)

    async def set_document(
        self, collection: str, doc_id: str, data: dict, merge: bool = False
    ) -> None:
        key = f"{collection}/{doc_id}"
        if merge and key in self.documents:
            self.documents[key].update(data)
        else:
            self.documents[key] = data.copy()
            self.documents[key]["id"] = doc_id

    async def update_document(self, collection: str, doc_id: str, data: dict) -> None:
        key = f"{collection}/{doc_id}"
        if key in self.documents:
            self.documents[key].update(data)

    async def delete_document(self, collection: str, doc_id: str) -> None:
        key = f"{collection}/{doc_id}"
        self.documents.pop(key, None)

    async def query_documents(
        self,
        collection: str,
        filters: list | None = None,
        order_by: str | None = None,
        order_direction: str = "ASCENDING",
        limit: int | None = None,
    ) -> list[dict]:
        # Simple mock - return all documents in collection
        results = []
        for key, doc in self.documents.items():
            if key.startswith(f"{collection}/"):
                results.append(doc)
        return results


@pytest.fixture
def mock_client() -> MockFirestoreClient:
    return MockFirestoreClient()


class TestWorkshopRepository:
    """Tests for WorkshopRepository."""

    @pytest.mark.asyncio
    async def test_create_and_get_workshop(self, mock_client: MockFirestoreClient) -> None:
        """Test creating and retrieving a workshop."""
        repo = WorkshopRepository(mock_client)  # type: ignore

        workshop = Workshop(
            id="test-workshop",
            name="Test Workshop",
            google_calendar_id="calendar@google.com",
            mechanics=1,
        )

        await repo.create(workshop)
        retrieved = await repo.get_by_id("test-workshop")

        assert retrieved is not None
        assert retrieved.id == "test-workshop"
        assert retrieved.name == "Test Workshop"
        assert retrieved.mechanics == 1


class TestServiceRepository:
    """Tests for ServiceRepository."""

    @pytest.mark.asyncio
    async def test_get_duration_with_fallback(self, mock_client: MockFirestoreClient) -> None:
        """Test service duration fallback logic."""
        repo = ServiceRepository(mock_client)  # type: ignore

        service = Service(
            id="mandatory-inspection",
            name="Revisión obligatoria",
            type="maintenance",
            duration_default=30,
            exceptions=[
                ServiceException(
                    workshop_id="premium-workshop",
                    available=False,
                )
            ],
        )

        await repo.create(service)

        available = await repo.is_available_at_workshop("mandatory-inspection", "premium-workshop")
        assert available is False

        available = await repo.is_available_at_workshop("mandatory-inspection", "other-workshop")
        assert available is True


class TestConversationRepository:
    """Tests for ConversationRepository."""

    @pytest.mark.asyncio
    async def test_add_and_retrieve_messages(self, mock_client: MockFirestoreClient) -> None:
        """Test adding and retrieving conversation messages."""
        repo = ConversationRepository(mock_client)  # type: ignore

        user_id = "+573001234567"

        # Add messages
        await repo.add_user_message(user_id, "Hello")
        await repo.add_assistant_message(user_id, "Hi! How can I help?")

        # Retrieve conversation
        conversation = await repo.get_today_conversation(user_id)

        assert conversation is not None
        assert len(conversation.messages) == 2
        assert conversation.messages[0].role == MessageRole.USER
        assert conversation.messages[1].role == MessageRole.ASSISTANT

    @pytest.mark.asyncio
    async def test_get_context_messages_limit(self, mock_client: MockFirestoreClient) -> None:
        """Test context message limit."""
        repo = ConversationRepository(mock_client)  # type: ignore

        user_id = "+573001234567"

        # Add many messages
        for i in range(15):
            await repo.add_user_message(user_id, f"Message {i}")

        # Get limited context
        messages = await repo.get_context_messages(user_id, max_messages=5)

        assert len(messages) == 5
        assert messages[0].content == "Message 10"
        assert messages[4].content == "Message 14"


class TestAppointmentRepository:
    """Tests for AppointmentRepository."""

    @pytest.mark.asyncio
    async def test_create_appointment(self, mock_client: MockFirestoreClient) -> None:
        """Test creating an appointment."""
        repo = AppointmentRepository(mock_client)  # type: ignore

        create_data = AppointmentCreate(
            user_id="+573001234567",
            user_name="John Doe",
            user_phone="+573001234567",
            user_email="john@example.com",
            motorcycle_brand="Yamaha",
            motorcycle_model="MT-09",
            motorcycle_mileage=15000,
            workshop_id="test-workshop",
            service_ids=["mandatory-inspection"],
            scheduled_time=datetime(2026, 2, 15, 10, 0),
        )

        appointment = await repo.create(
            create_data,
            google_event_id="event-123",
            duration_minutes=30,
        )

        assert appointment.id is not None
        assert appointment.user_id == "+573001234567"
        assert appointment.status == AppointmentStatus.CONFIRMED

    @pytest.mark.asyncio
    async def test_cancel_appointment(self, mock_client: MockFirestoreClient) -> None:
        """Test cancelling an appointment."""
        repo = AppointmentRepository(mock_client)  # type: ignore

        # Create appointment
        create_data = AppointmentCreate(
            user_id="+573001234567",
            user_name="John Doe",
            user_phone="+573001234567",
            user_email="john@example.com",
            motorcycle_brand="Yamaha",
            motorcycle_model="MT-09",
            motorcycle_mileage=15000,
            workshop_id="test-workshop",
            service_ids=["mandatory-inspection"],
            scheduled_time=datetime(2026, 2, 15, 10, 0),
        )

        appointment = await repo.create(
            create_data,
            google_event_id="event-123",
            duration_minutes=30,
        )

        # Cancel appointment
        cancelled = await repo.cancel(appointment.id)

        assert cancelled is not None
        assert cancelled.status == AppointmentStatus.CANCELLED
