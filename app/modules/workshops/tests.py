"""Unit tests for workshops module."""

from datetime import UTC, datetime, time
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models.appointment import Appointment
from app.models.service import Service
from app.models.workshop import Workshop, WorkshopSchedule
from app.modules.calendar.availability import TimeSlot
from app.modules.workshops.service import BookingError, WorkshopService


@pytest.fixture
def mock_workshop() -> Workshop:
    return Workshop(
        id="ws-1",
        name="Taller Central",
        address="Calle 1",
        phone="123",
        multibrand_allowed=True,
        mechanics=2,
        max_concurrent_appointments=2,
        schedule=[
            WorkshopSchedule(
                day="monday",
                is_closed=False,
                open_time=time(8, 0),
                close_time=time(18, 0),
                reception_start=time(8, 0),
                reception_end=time(10, 0),
            )
        ],
        google_calendar_id="cal-1",
    )


@pytest.fixture
def mock_service() -> Service:
    return Service(
        id="svc-1",
        name="Mantenimiento",
        type="general",
        description="Mantenimiento general",
        duration_default=60,
        exceptions=[],
    )


@pytest.fixture
def workshop_service(mock_workshop: Workshop, mock_service: Service) -> WorkshopService:
    workshop_repo = AsyncMock()
    workshop_repo.get_all_active.return_value = [mock_workshop]
    workshop_repo.get_by_id.return_value = mock_workshop

    service_repo = AsyncMock()
    service_repo.get_all_active.return_value = [mock_service]
    service_repo.get_by_id.return_value = mock_service
    service_repo.get_duration_for_workshop.return_value = 60

    appointment_repo = AsyncMock()

    calendar_client = AsyncMock()

    scheduler_client = AsyncMock()

    ws = WorkshopService(
        workshop_repo=workshop_repo,
        service_repo=service_repo,
        appointment_repo=appointment_repo,
        calendar_client=calendar_client,
        scheduler_client=scheduler_client,
    )
    # Mock AvailabilityService inside to isolate unit tests
    ws.availability = AsyncMock()
    return ws


@pytest.mark.asyncio
async def test_get_workshop_list(workshop_service: WorkshopService) -> None:
    workshops = await workshop_service.get_workshop_list()
    assert len(workshops) == 1
    assert workshops[0]["id"] == "ws-1"
    assert workshops[0]["name"] == "Taller Central"


@pytest.mark.asyncio
async def test_get_service_list(workshop_service: WorkshopService) -> None:
    services = await workshop_service.get_service_list()
    assert len(services) == 1
    assert services[0]["id"] == "svc-1"
    assert services[0]["name"] == "Mantenimiento"


@pytest.mark.asyncio
async def test_calculate_total_duration(workshop_service: WorkshopService) -> None:
    duration = await workshop_service.calculate_total_duration(["svc-1", "svc-2"], "ws-1")
    # Our mock service_repo.get_duration_for_workshop returns 60 for any call
    assert duration == 120


@pytest.mark.asyncio
async def test_get_available_days(workshop_service: WorkshopService) -> None:
    workshop_service.availability.get_available_days.return_value = ["2026-03-30", "2026-03-31"]

    days = await workshop_service.get_available_days("ws-1", ["svc-1"])
    assert days == ["2026-03-30", "2026-03-31"]
    workshop_service.availability.get_available_days.assert_called_once()


@pytest.mark.asyncio
async def test_get_available_slots(workshop_service: WorkshopService) -> None:
    check_date = datetime.now(UTC)
    workshop_service.availability.get_available_slots.return_value = [
        TimeSlot(start_time=check_date, available_minutes=120)
    ]

    slots = await workshop_service.get_available_slots("ws-1", check_date)
    assert len(slots) == 1
    assert slots[0].available_minutes == 120


@pytest.mark.asyncio
async def test_book_appointment_success(
    workshop_service: WorkshopService, mock_workshop: Workshop
) -> None:
    future_date = datetime(2030, 1, 1, 10, 0, tzinfo=UTC)

    workshop_service.calculate_total_duration = AsyncMock(return_value=60)  # type: ignore
    workshop_service._get_reception_time = MagicMock(return_value=future_date)  # type: ignore

    booking_slot = TimeSlot(future_date, 60)
    workshop_service.availability.find_next_available_slot.return_value = booking_slot
    workshop_service.availability.book_with_check.return_value = {"id": "google-event-id"}

    mock_appt = Appointment(
        id="apt-1",
        user_id="user1",
        user_name="John",
        user_phone="123",
        user_email="e@e.com",
        workshop_id="ws-1",
        service_ids=["svc-1"],
        google_event_id="google-event-id",
        scheduled_time=future_date,
        duration_minutes=60,
        motorcycle_brand="Royal Enfield",
        motorcycle_model="Himalayan",
        motorcycle_mileage=1000,
    )
    workshop_service.appointments.create.return_value = mock_appt  # type: ignore

    appointment = await workshop_service.book_appointment(
        user_id="user1",
        workshop_id="ws-1",
        service_ids=["svc-1"],
        requested_date="2030-01-01",
        user_name="John",
        user_phone="123",
        user_email="e@e.com",
        motorcycle_brand="Royal Enfield",
        motorcycle_model="Himalayan",
        motorcycle_mileage=1000,
    )

    assert appointment is not None
    assert appointment.id == "apt-1"
    workshop_service.availability.book_with_check.assert_called_once()
    workshop_service.appointments.create.assert_called_once()


@pytest.mark.asyncio
async def test_book_appointment_not_multibrand(
    workshop_service: WorkshopService, mock_workshop: Workshop
) -> None:
    mock_workshop.multibrand_allowed = False

    with pytest.raises(BookingError, match="solo atiende motocicletas Royal Enfield"):
        await workshop_service.book_appointment(
            user_id="user1",
            workshop_id="ws-1",
            service_ids=["svc-1"],
            requested_date="2030-01-01",
            user_name="John",
            user_phone="123",
            user_email="e@e.com",
            motorcycle_brand="Honda",
            motorcycle_model="CBR",
            motorcycle_mileage=1000,
        )


@pytest.mark.asyncio
async def test_book_appointment_past_date(workshop_service: WorkshopService) -> None:
    past_date = datetime(2020, 1, 1, 10, 0, tzinfo=UTC)
    workshop_service._get_reception_time = MagicMock(return_value=past_date)  # type: ignore
    workshop_service.calculate_total_duration = AsyncMock(return_value=60)  # type: ignore

    with pytest.raises(BookingError, match="pasado"):
        await workshop_service.book_appointment(
            user_id="user1",
            workshop_id="ws-1",
            service_ids=["svc-1"],
            requested_date="2020-01-01",
            user_name="John",
            user_phone="123",
            user_email="e@e.com",
            motorcycle_brand="Royal Enfield",
            motorcycle_model="Himalayan",
            motorcycle_mileage=1000,
        )


@pytest.mark.asyncio
async def test_cancel_appointment_success(workshop_service: WorkshopService) -> None:
    future_date = datetime(2030, 1, 1, 10, 0, tzinfo=UTC)
    mock_appt = Appointment(
        id="apt-1",
        user_id="user1",
        user_name="John",
        user_phone="123",
        user_email="e@e.com",
        workshop_id="ws-1",
        service_ids=["svc-1"],
        google_event_id="google-event-id",
        scheduled_time=future_date,
        duration_minutes=60,
        motorcycle_brand="Royal Enfield",
        motorcycle_model="Himalayan",
        motorcycle_mileage=1000,
    )
    workshop_service.appointments.get_by_id.return_value = mock_appt  # type: ignore

    result = await workshop_service.cancel_appointment("apt-1", "user1")
    assert result is True
    workshop_service.calendar.delete_event.assert_called_once()
    workshop_service.appointments.cancel.assert_called_once_with("apt-1")


@pytest.mark.asyncio
async def test_cancel_appointment_too_late(workshop_service: WorkshopService) -> None:
    from app.utils.timezone import bogota_now

    now = bogota_now()

    mock_appt = Appointment(
        id="apt-1",
        user_id="user1",
        user_name="John",
        user_phone="123",
        user_email="e@e.com",
        workshop_id="ws-1",
        service_ids=["svc-1"],
        google_event_id="google-event-id",
        scheduled_time=now,
        duration_minutes=60,
        motorcycle_brand="Royal Enfield",
        motorcycle_model="Himalayan",
        motorcycle_mileage=1000,
    )
    workshop_service.appointments.get_by_id.return_value = mock_appt  # type: ignore

    with pytest.raises(BookingError, match="hasta el día anterior"):
        await workshop_service.cancel_appointment("apt-1", "user1")


@pytest.mark.asyncio
async def test_update_appointment_success(
    workshop_service: WorkshopService, mock_workshop: Workshop, mock_service: Service
) -> None:
    future_date = datetime(2030, 1, 1, 10, 0, tzinfo=UTC)
    mock_appt = Appointment(
        id="apt-1",
        user_id="user1",
        user_name="John",
        user_phone="123",
        user_email="e@e.com",
        workshop_id="ws-1",
        service_ids=["svc-1"],
        google_event_id="google-event-id",
        scheduled_time=future_date,
        duration_minutes=60,
        motorcycle_brand="Royal Enfield",
        motorcycle_model="Himalayan",
        motorcycle_mileage=1000,
    )
    workshop_service.appointments.get_by_id.return_value = mock_appt  # type: ignore

    new_future_date = datetime(2031, 1, 1, 10, 0, tzinfo=UTC)
    workshop_service._get_reception_time = MagicMock(return_value=new_future_date)  # type: ignore
    workshop_service.calculate_total_duration = AsyncMock(return_value=60)  # type: ignore

    workshop_service.availability.book_with_check.return_value = {"id": "new-event"}
    workshop_service.appointments.update.return_value = mock_appt  # type: ignore

    res = await workshop_service.update_appointment("apt-1", "user1", new_date="2031-01-01")
    assert res is not None
    workshop_service.appointments.update.assert_called_once()
    workshop_service.availability.book_with_check.assert_called_once()
    workshop_service.calendar.delete_event.assert_called_once()


@pytest.mark.asyncio
async def test_update_appointment_too_late(workshop_service: WorkshopService) -> None:
    from app.utils.timezone import bogota_now

    now = bogota_now()

    mock_appt = Appointment(
        id="apt-1",
        user_id="user1",
        user_name="John",
        user_phone="123",
        user_email="e@e.com",
        workshop_id="ws-1",
        service_ids=["svc-1"],
        google_event_id="google-event-id",
        scheduled_time=now,
        duration_minutes=60,
        motorcycle_brand="Royal Enfield",
        motorcycle_model="Himalayan",
        motorcycle_mileage=1000,
    )
    workshop_service.appointments.get_by_id.return_value = mock_appt  # type: ignore

    with pytest.raises(BookingError, match="hasta el día anterior"):
        await workshop_service.update_appointment("apt-1", "user1", new_date="2031-01-01")


@pytest.mark.asyncio
async def test_get_user_appointments(workshop_service: WorkshopService) -> None:
    future_date = datetime(2030, 1, 1, 10, 0, tzinfo=UTC)
    mock_appt = Appointment(
        id="apt-1",
        user_id="user1",
        user_name="John",
        user_phone="123",
        user_email="e@e.com",
        workshop_id="ws-1",
        service_ids=["svc-1"],
        google_event_id="google-event-id",
        scheduled_time=future_date,
        duration_minutes=60,
        motorcycle_brand="Royal Enfield",
        motorcycle_model="Himalayan",
        motorcycle_mileage=1000,
    )
    workshop_service.appointments.get_by_user.return_value = [mock_appt]  # type: ignore

    appts = await workshop_service.get_user_appointments("user1")
    assert len(appts) == 1
    assert appts[0]["id"] == "apt-1"


@pytest.mark.asyncio
async def test_get_workshop_list_error(workshop_service: WorkshopService) -> None:
    workshop_service.workshops.get_all_active.side_effect = Exception("DB Error")  # type: ignore
    with pytest.raises(Exception, match="DB Error"):
        await workshop_service.get_workshop_list()


@pytest.mark.asyncio
async def test_get_service_list_error(workshop_service: WorkshopService) -> None:
    workshop_service.services.get_all_active.side_effect = Exception("DB Error")  # type: ignore
    with pytest.raises(Exception, match="DB Error"):
        await workshop_service.get_service_list()


@pytest.mark.asyncio
async def test_get_available_days_workshop_not_found(workshop_service: WorkshopService) -> None:
    workshop_service.workshops.get_by_id.return_value = None  # type: ignore
    res = await workshop_service.get_available_days("w1", ["s1"])
    assert res == []


@pytest.mark.asyncio
async def test_get_available_days_service_not_found(
    workshop_service: WorkshopService, mock_workshop: Workshop
) -> None:
    workshop_service.workshops.get_by_id.return_value = mock_workshop  # type: ignore
    workshop_service.services.get_by_id.return_value = None  # type: ignore
    res = await workshop_service.get_available_days("w1", ["s1"])
    assert res == []


@pytest.mark.asyncio
async def test_get_available_days_service_not_available(
    workshop_service: WorkshopService, mock_workshop: Workshop, mock_service: Service
) -> None:
    workshop_service.workshops.get_by_id.return_value = mock_workshop  # type: ignore

    mock_service_spy = MagicMock(wraps=mock_service)
    mock_service_spy.is_available_at_workshop.return_value = False
    workshop_service.services.get_by_id.return_value = mock_service_spy  # type: ignore

    res = await workshop_service.get_available_days("w1", ["s1"])
    assert res == []


@pytest.mark.asyncio
async def test_get_available_days_error(workshop_service: WorkshopService) -> None:
    workshop_service.workshops.get_by_id.side_effect = Exception("DB Error")  # type: ignore
    with pytest.raises(Exception, match="DB Error"):
        await workshop_service.get_available_days("w1", ["s1"])


@pytest.mark.asyncio
async def test_get_available_slots_workshop_not_found(workshop_service: WorkshopService) -> None:
    workshop_service.workshops.get_by_id.return_value = None  # type: ignore
    res = await workshop_service.get_available_slots("w1", datetime(2030, 1, 1, tzinfo=UTC))
    assert res == []


@pytest.mark.asyncio
async def test_get_available_slots_error(workshop_service: WorkshopService) -> None:
    workshop_service.workshops.get_by_id.side_effect = Exception("DB Error")  # type: ignore
    with pytest.raises(Exception, match="DB Error"):
        await workshop_service.get_available_slots("w1", datetime(2030, 1, 1, tzinfo=UTC))


@pytest.mark.asyncio
async def test_get_reception_time_valid(
    workshop_service: WorkshopService, mock_workshop: Workshop
) -> None:
    # 2030-01-01 is a Tuesday
    from datetime import time

    schedule = MagicMock()
    schedule.work_start = time(8, 0)
    mock_workshop_spy = MagicMock(wraps=mock_workshop)
    mock_workshop_spy.get_schedule_for_day.return_value = schedule

    res = workshop_service._get_reception_time(mock_workshop_spy, "2030-01-01")
    assert res.hour == 8
    assert res.minute == 0


@pytest.mark.asyncio
async def test_get_reception_time_fallback(workshop_service: WorkshopService) -> None:
    mock_workshop = MagicMock()
    mock_workshop.get_schedule_for_day.return_value = None
    res = workshop_service._get_reception_time(mock_workshop, "2030-01-01")
    assert res.hour == 8
    assert res.minute == 0


@pytest.mark.asyncio
async def test_get_reception_window_valid(
    workshop_service: WorkshopService, mock_workshop: Workshop
) -> None:
    from datetime import time

    schedule = MagicMock()
    schedule.reception_start = time(8, 0)
    schedule.reception_end = time(9, 0)
    mock_workshop_spy = MagicMock(wraps=mock_workshop)
    mock_workshop_spy.get_schedule_for_day.return_value = schedule

    res = workshop_service._get_reception_window(mock_workshop_spy, "2030-01-01")
    assert "8:00 AM" in res or "08:00 AM" in res


@pytest.mark.asyncio
async def test_get_reception_window_fallback(workshop_service: WorkshopService) -> None:
    mock_workshop = MagicMock()
    mock_workshop.get_schedule_for_day.return_value = None
    res = workshop_service._get_reception_window(mock_workshop, "2030-01-01")
    assert "7:30" in res
