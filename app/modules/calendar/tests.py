"""Unit tests for calendar module."""

from datetime import datetime, time

import pytest

from app.models.workshop import Workshop, WorkshopSchedule
from app.modules.calendar.availability import AvailabilityService
from app.modules.calendar.client import SlotUnavailableError


class MockCalendarClient:
    """Mock Google Calendar client for testing."""

    def __init__(self) -> None:
        self.events: list[dict] = []

    async def get_events(
        self, calendar_id: str, time_min: datetime, time_max: datetime
    ) -> list[dict]:
        return [e for e in self.events if e.get("calendar_id") == calendar_id]

    async def count_events_in_slot(
        self, calendar_id: str, start_time: datetime, end_time: datetime
    ) -> int:
        return len([e for e in self.events if e.get("calendar_id") == calendar_id])

    async def create_event(
        self,
        calendar_id: str,
        summary: str,
        start_time: datetime,
        end_time: datetime,
        description: str = "",
        attendee_email: str | None = None,
    ) -> dict:
        event = {
            "id": f"event-{len(self.events) + 1}",
            "calendar_id": calendar_id,
            "summary": summary,
            "start": {"dateTime": start_time.isoformat()},
            "end": {"dateTime": end_time.isoformat()},
        }
        self.events.append(event)
        return event

    async def delete_event(self, calendar_id: str, event_id: str) -> None:
        self.events = [e for e in self.events if e.get("id") != event_id]

    async def create_event_with_check(
        self,
        calendar_id: str,
        max_concurrent: int,
        summary: str,
        start_time: datetime,
        end_time: datetime,
        description: str = "",
    ) -> dict:
        current_count = await self.count_events_in_slot(calendar_id, start_time, end_time)
        if current_count >= max_concurrent:
            msg = f"Slot is full ({current_count}/{max_concurrent})"
            raise SlotUnavailableError(msg)
        return await self.create_event(calendar_id, summary, start_time, end_time, description)


class MockAppointmentRepo:
    """Mock appointment repository for testing."""

    def __init__(self) -> None:
        self.appointments: list[dict] = []

    async def get_by_mechanic_and_time(
        self, mechanic_id: str, start_time: datetime, end_time: datetime
    ) -> list[dict]:
        return [a for a in self.appointments if a.get("mechanic_id") == mechanic_id]


@pytest.fixture
def mock_calendar() -> MockCalendarClient:
    return MockCalendarClient()


@pytest.fixture
def mock_appointments() -> MockAppointmentRepo:
    return MockAppointmentRepo()


@pytest.fixture
def sample_workshop() -> Workshop:
    return Workshop(
        id="test-workshop",
        name="Test Workshop",
        google_calendar_id="test-calendar@google.com",
        mechanics=2,
        schedule=[
            WorkshopSchedule(
                day="monday",
                open_time=time(8, 0),
                close_time=time(18, 0),
            ),
        ],
        max_concurrent_appointments=2,
    )


class TestGoogleCalendarClient:
    """Tests for Google Calendar client."""

    def test_slot_unavailable_error(self) -> None:
        """Test SlotUnavailableError exception."""
        error = SlotUnavailableError("Slot is full")
        assert str(error) == "Slot is full"


class TestAvailabilityService:
    """Tests for availability service."""

    @pytest.mark.asyncio
    async def test_book_with_check_success(
        self,
        mock_calendar: MockCalendarClient,
        mock_appointments: MockAppointmentRepo,
        sample_workshop: Workshop,
    ) -> None:
        """Test successful booking with check."""
        service = AvailabilityService(mock_calendar, mock_appointments)  # type: ignore

        start_time = datetime(2026, 2, 2, 10, 0)

        event = await service.book_with_check(
            workshop=sample_workshop,
            start_time=start_time,
            duration_minutes=30,
            user_id="+573001234567",
            service_names=["Revisión obligatoria"],
        )

        assert event is not None
        assert "id" in event

    @pytest.mark.asyncio
    async def test_book_with_check_slot_full(
        self,
        mock_calendar: MockCalendarClient,
        mock_appointments: MockAppointmentRepo,
        sample_workshop: Workshop,
    ) -> None:
        """Test booking fails when slot is full."""
        service = AvailabilityService(mock_calendar, mock_appointments)  # type: ignore

        # Fill up the calendar
        mock_calendar.events = [
            {"calendar_id": "test-calendar@google.com", "id": "e1"},
            {"calendar_id": "test-calendar@google.com", "id": "e2"},
        ]

        start_time = datetime(2026, 2, 2, 10, 0)

        with pytest.raises(SlotUnavailableError):
            await service.book_with_check(
                workshop=sample_workshop,
                start_time=start_time,
                duration_minutes=30,
                user_id="+573001234567",
                service_names=["Revisión obligatoria"],
            )

    @pytest.mark.asyncio
    async def test_find_next_available_slot(
        self,
        mock_calendar: MockCalendarClient,
        mock_appointments: MockAppointmentRepo,
        sample_workshop: Workshop,
    ) -> None:
        """Test finding next available slot."""
        from app.utils.timezone import BOGOTA_TZ

        service = AvailabilityService(mock_calendar, mock_appointments)  # type: ignore

        # Start from a Monday in the future (timezone-aware), before open time
        after_time = BOGOTA_TZ.localize(datetime(2026, 4, 6, 7, 0))

        slot = await service.find_next_available_slot(
            sample_workshop,
            min_duration_minutes=30,
            after_time=after_time,
        )

        assert slot is not None
        assert slot.start_time > after_time
