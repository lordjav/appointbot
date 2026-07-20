"""Google Calendar API client with retry logic."""

import logging
from datetime import datetime
from typing import Any

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.config import get_settings
from app.utils.retry import retry_on_failure
from app.utils.timezone import to_bogota_time

logger = logging.getLogger(__name__)

# Required scopes for Calendar API
SCOPES = ["https://www.googleapis.com/auth/calendar"]


class CalendarAPIError(Exception):
    """Custom exception for Calendar API errors."""


class SlotUnavailableError(CalendarAPIError):
    """Exception when a time slot becomes unavailable (race condition)."""


class GoogleCalendarClient:
    """Google Calendar API client with retry logic and multi-calendar support."""

    def __init__(self) -> None:
        """Initialize Google Calendar client."""
        logger.info("init START - Initializing client")
        self._service = None
        try:
            settings = get_settings()
            creds_raw = settings.google_calendar_credentials

            cloud_provider = getattr(settings, "cloud_provider", "GCP").upper()
            # If it's AWS and credentials doesn't look like an inline JSON mapping or file
            if cloud_provider == "AWS" and not creds_raw.endswith(".json") and "{" not in creds_raw:
                from app.infrastructure.aws.secrets import get_secret

                self._credentials_dict = get_secret(creds_raw)
                if isinstance(self._credentials_dict, str):
                    import json

                    self._credentials_dict = json.loads(self._credentials_dict)
            else:
                self._credentials_dict = settings.calendar_credentials_dict

            logger.info(
                "init END - Credentials loaded, project_id=%s",
                self._credentials_dict.get("project_id", "UNKNOWN"),
            )
        except Exception as e:
            logger.exception("init ERROR - Failed to load credentials: %s", e)
            raise

    @property
    def service(self) -> Any:
        """Get or create Calendar service (lazy initialization)."""
        if self._service is None:
            logger.info("service START - Creating Calendar service")
            try:
                credentials = service_account.Credentials.from_service_account_info(
                    self._credentials_dict,
                    scopes=SCOPES,
                )
                subject = get_settings().google_calendar_subject
                if subject:
                    credentials = credentials.with_subject(subject)
                self._service = build("calendar", "v3", credentials=credentials)
                logger.info(
                    "service END - Service created, client_email=%s",
                    self._credentials_dict.get("client_email", "UNKNOWN"),
                )
            except Exception as e:
                logger.exception("service ERROR - Failed to create service: %s", e)
                raise
        return self._service

    @retry_on_failure(max_attempts=3, min_wait=1.0, max_wait=10.0)
    async def get_events(
        self,
        calendar_id: str,
        time_min: datetime,
        time_max: datetime,
    ) -> list[dict[str, Any]]:
        """
        Get events from a calendar within a time range.

        Args:
            calendar_id: Google Calendar ID
            time_min: Start of time range
            time_max: End of time range

        Returns:
            List of calendar events
        """
        logger.info(
            "get_events START - calendar_id=%s, time_min=%s, time_max=%s",
            calendar_id[:20] + "..." if len(calendar_id) > 20 else calendar_id,
            time_min,
            time_max,
        )
        try:
            # Ensure datetimes have timezone info
            time_min_bogota = to_bogota_time(time_min)
            time_max_bogota = to_bogota_time(time_max)

            events_result = (
                self.service.events()
                .list(
                    calendarId=calendar_id,
                    timeMin=time_min_bogota.isoformat(),
                    timeMax=time_max_bogota.isoformat(),
                    singleEvents=True,
                    orderBy="startTime",
                )
                .execute()
            )

            events = events_result.get("items", [])
            logger.info(
                "get_events END - Found %d events",
                len(events),
            )
            return events

        except HttpError as e:
            logger.error(
                "get_events ERROR - HttpError status=%s, reason=%s, calendar_id=%s",
                e.resp.status,
                e.reason if hasattr(e, "reason") else str(e),
                calendar_id,
            )
            if e.resp.status >= 500:
                # Re-raise for retry
                raise
            msg = f"Failed to get calendar events: {e}"
            raise CalendarAPIError(msg) from e
        except Exception as e:
            logger.exception("get_events ERROR - Unexpected error: %s", e)
            raise

    @retry_on_failure(max_attempts=3, min_wait=1.0, max_wait=10.0)
    async def create_event(
        self,
        calendar_id: str,
        summary: str,
        start_time: datetime,
        end_time: datetime,
        description: str = "",
        attendee_email: str | None = None,
    ) -> dict[str, Any]:
        """
        Create a calendar event.

        Args:
            calendar_id: Google Calendar ID
            summary: Event title
            start_time: Event start time
            end_time: Event end time
            description: Event description
            attendee_email: Optional attendee email

        Returns:
            Created event data
        """
        logger.info(
            "create_event START - calendar_id=%s, summary=%s, start=%s, end=%s",
            calendar_id[:20] + "..." if len(calendar_id) > 20 else calendar_id,
            summary,
            start_time,
            end_time,
        )
        try:
            start_bogota = to_bogota_time(start_time)
            end_bogota = to_bogota_time(end_time)

            event_body: dict[str, Any] = {
                "summary": summary,
                "description": description,
                "start": {
                    "dateTime": start_bogota.isoformat(),
                    "timeZone": "America/Bogota",
                },
                "end": {
                    "dateTime": end_bogota.isoformat(),
                    "timeZone": "America/Bogota",
                },
            }

            if attendee_email:
                event_body["attendees"] = [{"email": attendee_email}]

            logger.debug("create_event Request body: %s", event_body)

            event = self.service.events().insert(calendarId=calendar_id, body=event_body).execute()
            logger.info(
                "create_event END - Created event_id=%s, htmlLink=%s",
                event.get("id"),
                event.get("htmlLink"),
            )
            return event

        except HttpError as e:
            logger.error(
                "create_event ERROR - HttpError status=%s, reason=%s, calendar_id=%s",
                e.resp.status,
                e.reason if hasattr(e, "reason") else str(e),
                calendar_id,
            )
            if e.resp.status >= 500:
                raise
            msg = f"Failed to create calendar event: {e}"
            raise CalendarAPIError(msg) from e
        except Exception as e:
            logger.exception("create_event ERROR - Unexpected error: %s", e)
            raise

    @retry_on_failure(max_attempts=3, min_wait=1.0, max_wait=10.0)
    async def delete_event(self, calendar_id: str, event_id: str) -> None:
        """
        Delete a calendar event.

        Args:
            calendar_id: Google Calendar ID
            event_id: Event ID to delete
        """
        logger.info(
            "delete_event START - calendar_id=%s, event_id=%s",
            calendar_id[:20] + "..." if len(calendar_id) > 20 else calendar_id,
            event_id,
        )
        try:
            self.service.events().delete(
                calendarId=calendar_id,
                eventId=event_id,
            ).execute()
            logger.info("delete_event END - Event deleted successfully")

        except HttpError as e:
            if e.resp.status == 404:
                logger.warning("delete_event END - Event not found (already deleted): %s", event_id)
                return
            logger.error(
                "delete_event ERROR - HttpError status=%s, event_id=%s",
                e.resp.status,
                event_id,
            )
            if e.resp.status >= 500:
                raise
            msg = f"Failed to delete calendar event: {e}"
            raise CalendarAPIError(msg) from e
        except Exception as e:
            logger.exception("delete_event ERROR - Unexpected error: %s", e)
            raise

    @retry_on_failure(max_attempts=3, min_wait=1.0, max_wait=10.0)
    async def update_event(
        self,
        calendar_id: str,
        event_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Update a calendar event.

        Args:
            calendar_id: Google Calendar ID
            event_id: Event ID to update
            updates: Fields to update

        Returns:
            Updated event data
        """
        logger.info(
            "update_event START - calendar_id=%s, event_id=%s, updates=%s",
            calendar_id[:20] + "..." if len(calendar_id) > 20 else calendar_id,
            event_id,
            list(updates.keys()),
        )
        try:
            event = (
                self.service.events()
                .patch(
                    calendarId=calendar_id,
                    eventId=event_id,
                    body=updates,
                )
                .execute()
            )
            logger.info("update_event END - Event updated successfully")
            return event

        except HttpError as e:
            logger.error(
                "update_event ERROR - HttpError status=%s, event_id=%s",
                e.resp.status,
                event_id,
            )
            if e.resp.status >= 500:
                raise
            msg = f"Failed to update calendar event: {e}"
            raise CalendarAPIError(msg) from e
        except Exception as e:
            logger.exception("update_event ERROR - Unexpected error: %s", e)
            raise

    async def count_events_in_slot(
        self,
        calendar_id: str,
        start_time: datetime,
        end_time: datetime,
    ) -> int:
        """
        Count number of events in a time slot.

        Args:
            calendar_id: Google Calendar ID
            start_time: Slot start time
            end_time: Slot end time

        Returns:
            Number of events in the slot
        """
        logger.info(
            "count_events_in_slot START - calendar_id=%s, start=%s, end=%s",
            calendar_id[:20] + "..." if len(calendar_id) > 20 else calendar_id,
            start_time,
            end_time,
        )
        events = await self.get_events(calendar_id, start_time, end_time)
        logger.info("count_events_in_slot END - count=%d", len(events))
        return len(events)

    async def create_event_with_check(
        self,
        calendar_id: str,
        max_concurrent: int,
        summary: str,
        start_time: datetime,
        end_time: datetime,
        description: str = "",
    ) -> dict[str, Any]:
        """
        Create event with race condition prevention (check-before-write).

        Checks availability immediately before creation to prevent
        overbooking when multiple requests come simultaneously.

        Args:
            calendar_id: Google Calendar ID
            max_concurrent: Maximum concurrent events allowed
            summary: Event title
            start_time: Event start time
            end_time: Event end time
            description: Event description

        Returns:
            Created event data

        Raises:
            SlotUnavailableError: If slot is no longer available
        """
        logger.info(
            "create_event_with_check START - calendar_id=%s, max_concurrent=%d, summary=%s",
            calendar_id[:20] + "..." if len(calendar_id) > 20 else calendar_id,
            max_concurrent,
            summary,
        )
        try:
            # Check current bookings
            current_count = await self.count_events_in_slot(calendar_id, start_time, end_time)
            logger.info(
                "create_event_with_check Current bookings: %d/%d",
                current_count,
                max_concurrent,
            )

            if current_count >= max_concurrent:
                msg = f"Slot is full ({current_count}/{max_concurrent} bookings)"
                logger.warning("create_event_with_check END - %s", msg)
                raise SlotUnavailableError(msg)

            # Create the event
            event = await self.create_event(
                calendar_id=calendar_id,
                summary=summary,
                start_time=start_time,
                end_time=end_time,
                description=description,
            )

            # Double-check after creation (verify we didn't exceed limit)
            final_count = await self.count_events_in_slot(calendar_id, start_time, end_time)
            logger.info(
                "create_event_with_check Post-creation count: %d/%d",
                final_count,
                max_concurrent,
            )

            if final_count > max_concurrent:
                # Rollback - delete the event we just created
                logger.warning(
                    "create_event_with_check Race condition detected, rolling back event %s",
                    event.get("id"),
                )
                await self.delete_event(calendar_id, event["id"])
                msg = "Slot became unavailable due to concurrent booking"
                raise SlotUnavailableError(msg)

            logger.info(
                "create_event_with_check END - Event created successfully, event_id=%s",
                event.get("id"),
            )
            return event

        except SlotUnavailableError:
            raise
        except Exception as e:
            logger.exception("create_event_with_check ERROR - Unexpected error: %s", e)
            raise
