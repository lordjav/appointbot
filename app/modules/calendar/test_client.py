"""Unit tests for GoogleCalendarClient."""

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest
from googleapiclient.errors import HttpError

from app.modules.calendar.client import CalendarAPIError, GoogleCalendarClient, SlotUnavailableError


@pytest.fixture
def mock_google_creds() -> MagicMock:
    with patch(
        "app.modules.calendar.client.service_account.Credentials.from_service_account_info"
    ) as mock_creds:
        mock_creds.return_value = MagicMock()
        yield mock_creds


@pytest.fixture
def mock_build() -> MagicMock:
    with patch("app.modules.calendar.client.build") as mock_b:
        service_mock = MagicMock()
        mock_b.return_value = service_mock
        yield mock_b


@pytest.fixture
def calendar_client(mock_google_creds: MagicMock, mock_build: MagicMock) -> GoogleCalendarClient:
    with patch("app.modules.calendar.client.get_settings") as mock_settings:
        settings = MagicMock()
        settings.cloud_provider = "GCP"
        settings.google_calendar_credentials = ""
        settings.calendar_credentials_dict = {"project_id": "test", "client_email": "test@test.com"}
        mock_settings.return_value = settings

        client = GoogleCalendarClient()
        return client


def test_client_init(calendar_client: GoogleCalendarClient, mock_build: MagicMock) -> None:
    svc = calendar_client.service
    assert svc is not None
    mock_build.assert_called_once()


@pytest.mark.asyncio
async def test_get_events_success(calendar_client: GoogleCalendarClient) -> None:
    mock_events = MagicMock()
    mock_events.list.return_value.execute.return_value = {"items": [{"id": "event-1"}]}
    calendar_client.service.events.return_value = mock_events

    events = await calendar_client.get_events(
        "cal_id", datetime(2030, 1, 1, tzinfo=UTC), datetime(2030, 1, 2, tzinfo=UTC)
    )
    assert len(events) == 1
    assert events[0]["id"] == "event-1"
    mock_events.list.assert_called_once()


@pytest.mark.asyncio
async def test_get_events_http_error(calendar_client: GoogleCalendarClient) -> None:
    mock_events = MagicMock()
    mock_resp = MagicMock()
    mock_resp.status = 400
    mock_events.list.return_value.execute.side_effect = HttpError(mock_resp, b"error")
    calendar_client.service.events.return_value = mock_events

    with pytest.raises(CalendarAPIError):
        await calendar_client.get_events(
            "cal_id", datetime(2030, 1, 1, tzinfo=UTC), datetime(2030, 1, 2, tzinfo=UTC)
        )


@pytest.mark.asyncio
async def test_create_event_success(calendar_client: GoogleCalendarClient) -> None:
    mock_events = MagicMock()
    mock_events.insert.return_value.execute.return_value = {"id": "event-1"}
    calendar_client.service.events.return_value = mock_events

    event = await calendar_client.create_event(
        "cal_id", "title", datetime(2030, 1, 1, tzinfo=UTC), datetime(2030, 1, 2, tzinfo=UTC)
    )
    assert event["id"] == "event-1"


@pytest.mark.asyncio
async def test_delete_event_success(calendar_client: GoogleCalendarClient) -> None:
    mock_events = MagicMock()
    calendar_client.service.events.return_value = mock_events

    await calendar_client.delete_event("cal_id", "event-1")
    mock_events.delete.assert_called_once()


@pytest.mark.asyncio
async def test_delete_event_not_found(calendar_client: GoogleCalendarClient) -> None:
    mock_events = MagicMock()
    mock_resp = MagicMock()
    mock_resp.status = 404
    mock_events.delete.return_value.execute.side_effect = HttpError(mock_resp, b"error")
    calendar_client.service.events.return_value = mock_events

    # should not raise
    await calendar_client.delete_event("cal_id", "event-1")


@pytest.mark.asyncio
async def test_update_event_success(calendar_client: GoogleCalendarClient) -> None:
    mock_events = MagicMock()
    mock_events.patch.return_value.execute.return_value = {"id": "event-1"}
    calendar_client.service.events.return_value = mock_events

    event = await calendar_client.update_event("cal_id", "event-1", {"summary": "new"})
    assert event["id"] == "event-1"


@pytest.mark.asyncio
async def test_create_event_with_check_success(calendar_client: GoogleCalendarClient) -> None:
    with patch.object(calendar_client, "count_events_in_slot", side_effect=[0, 1]):
        with patch.object(calendar_client, "create_event", return_value={"id": "new-event"}):
            event = await calendar_client.create_event_with_check(
                "cal_id",
                2,
                "Title",
                datetime(2030, 1, 1, tzinfo=UTC),
                datetime(2030, 1, 2, tzinfo=UTC),
            )
            assert event["id"] == "new-event"


@pytest.mark.asyncio
async def test_create_event_with_check_full_before(calendar_client: GoogleCalendarClient) -> None:
    with patch.object(calendar_client, "count_events_in_slot", return_value=2):
        with pytest.raises(SlotUnavailableError, match="Slot is full"):
            await calendar_client.create_event_with_check(
                "cal_id",
                2,
                "Title",
                datetime(2030, 1, 1, tzinfo=UTC),
                datetime(2030, 1, 2, tzinfo=UTC),
            )


@pytest.mark.asyncio
async def test_create_event_with_check_race_condition(
    calendar_client: GoogleCalendarClient,
) -> None:
    with patch.object(calendar_client, "count_events_in_slot", side_effect=[1, 3]):
        with patch.object(calendar_client, "create_event", return_value={"id": "new-event"}):
            with patch.object(calendar_client, "delete_event") as mock_del:
                with pytest.raises(SlotUnavailableError, match="became unavailable"):
                    await calendar_client.create_event_with_check(
                        "cal_id",
                        2,
                        "Title",
                        datetime(2030, 1, 1, tzinfo=UTC),
                        datetime(2030, 1, 2, tzinfo=UTC),
                    )
                mock_del.assert_called_once_with("cal_id", "new-event")
