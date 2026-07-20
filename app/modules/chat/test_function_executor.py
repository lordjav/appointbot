"""Unit tests for FunctionExecutor."""

from unittest.mock import AsyncMock, patch

import pytest

from app.modules.chat.function_executor import FunctionExecutor
from app.modules.workshops.service import BookingError


@pytest.fixture
def mock_workshop_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def mock_service_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def mock_appointment_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def function_executor(
    mock_workshop_repo: AsyncMock,
    mock_service_repo: AsyncMock,
    mock_appointment_repo: AsyncMock,
) -> FunctionExecutor:
    with patch("app.modules.chat.function_executor.GoogleCalendarClient"):
        executor = FunctionExecutor(
            workshop_repo=mock_workshop_repo,
            service_repo=mock_service_repo,
            appointment_repo=mock_appointment_repo,
        )
        # Mock the internal workshop_service for unit testing
        executor.workshop_service = AsyncMock()  # type: ignore
        return executor


@pytest.mark.asyncio
async def test_execute_get_workshops(function_executor: FunctionExecutor) -> None:
    function_executor.workshop_service.get_workshop_list.return_value = [{"id": "ws-1"}]  # type: ignore
    res = await function_executor.execute("get_workshops", {}, "user1")
    assert res["success"] is True
    assert res["data"] == [{"id": "ws-1"}]


@pytest.mark.asyncio
async def test_execute_get_services(function_executor: FunctionExecutor) -> None:
    function_executor.workshop_service.get_service_list.return_value = [{"id": "svc-1"}]  # type: ignore
    res = await function_executor.execute("get_services", {}, "user1")
    assert res["success"] is True
    assert res["data"] == [{"id": "svc-1"}]


@pytest.mark.asyncio
async def test_execute_get_available_days(function_executor: FunctionExecutor) -> None:
    function_executor.workshop_service.get_available_days.return_value = ["2030-01-01"]  # type: ignore
    # Test with service_ids (new format)
    args = {"workshop_id": "ws-1", "service_ids": ["svc-1"]}
    res = await function_executor.execute("get_available_days", args, "user1")
    assert res["success"] is True
    # Now returns list of dicts with date and formatted day of week
    assert len(res["data"]) == 1
    assert res["data"][0]["date"] == "2030-01-01"
    assert "formatted" in res["data"][0]
    assert "Martes" in res["data"][0]["formatted"]  # Jan 1, 2030 is a Tuesday


@pytest.mark.asyncio
async def test_execute_get_available_days_backward_compat(
    function_executor: FunctionExecutor,
) -> None:
    function_executor.workshop_service.get_available_days.return_value = ["2030-01-01"]  # type: ignore
    # Test backward compatibility with single service_id
    args = {"workshop_id": "ws-1", "service_id": "svc-1"}
    res = await function_executor.execute("get_available_days", args, "user1")
    assert res["success"] is True
    # Now returns list of dicts with date and formatted day of week
    assert len(res["data"]) == 1
    assert res["data"][0]["date"] == "2030-01-01"


@pytest.mark.asyncio
async def test_execute_book_appointment(function_executor: FunctionExecutor) -> None:
    mock_appt = AsyncMock()
    mock_appt.id = "apt-1"
    mock_appt.duration_minutes = 60
    mock_appt.status.value = "pending"
    mock_appt.workshop_id = "ws-1"

    function_executor.workshop_service.book_appointment.return_value = mock_appt  # type: ignore
    function_executor.workshop_repo.get_by_id.return_value = None  # type: ignore
    function_executor.workshop_service._get_reception_window.return_value = ""  # type: ignore

    args = {
        "workshop_id": "ws-1",
        "service_ids": ["svc-1"],
        "date": "2030-01-01",
        "user_name": "John",
        "user_phone": "123",
        "user_email": "e@e.com",
        "motorcycle_brand": "Brand",
        "motorcycle_model": "Model",
        "motorcycle_mileage": 1000,
    }
    res = await function_executor.execute("book_appointment", args, "user1")
    assert res["success"] is True
    assert res["data"]["id"] == "apt-1"


@pytest.mark.asyncio
async def test_execute_cancel_appointment(function_executor: FunctionExecutor) -> None:
    # test auto resolution to 1 appt
    function_executor.workshop_service.get_user_appointments.return_value = [  # type: ignore
        {"id": "apt-1", "scheduled_date": "2030-01-01"}
    ]
    function_executor.workshop_service.cancel_appointment.return_value = True  # type: ignore

    res = await function_executor.execute("cancel_appointment", {}, "user1")
    assert res["success"] is True
    assert res["data"]["cancelled"] is True


@pytest.mark.asyncio
async def test_execute_unknown_function(function_executor: FunctionExecutor) -> None:
    res = await function_executor.execute("unknown", {}, "user1")
    assert res["success"] is False
    assert "Unknown function" in str(res["error"])


@pytest.mark.asyncio
async def test_execute_booking_error(function_executor: FunctionExecutor) -> None:
    function_executor.workshop_service.get_workshop_list.side_effect = BookingError("Some error")  # type: ignore
    res = await function_executor.execute("get_workshops", {}, "user1")
    assert res["success"] is False
    assert res["error"] == "Some error"


@pytest.mark.asyncio
async def test_resolve_appointment_multiple(function_executor: FunctionExecutor) -> None:
    function_executor.workshop_service.get_user_appointments.return_value = [  # type: ignore
        {
            "id": "apt-1",
            "scheduled_date": "2030-01-01",
            "formatted_date": "1 Ene",
            "workshop_name": "ws1",
            "service_names": [],
        },
        {
            "id": "apt-2",
            "scheduled_date": "2030-01-02",
            "formatted_date": "2 Ene",
            "workshop_name": "ws2",
            "service_names": [],
        },
    ]

    res = await function_executor.execute(
        "update_appointment",
        {"current_scheduled_date": "2030-01-01", "notes": "New note"},
        "user1",
    )
    # the function update_appointment relies on _resolve_appointment
    # using current_scheduled_date, it should successfully resolve to apt-1
    # and call update_appointment on workshop_service
    assert res["success"] is True

    # without date, should fail with BookingError and return success=False
    res_fail = await function_executor.execute("update_appointment", {"notes": "x"}, "user1")
    assert res_fail["success"] is False
