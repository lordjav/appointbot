"""Availability service for workshop scheduling."""

import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any

from app.infrastructure.ports.database import AppointmentRepositoryPort
from app.models.workshop import Workshop
from app.modules.calendar.client import GoogleCalendarClient
from app.utils.holidays_co import is_colombian_holiday
from app.utils.timezone import bogota_now, combine_date_time_bogota, get_day_of_week, to_bogota_time

logger = logging.getLogger(__name__)


@dataclass
class TimeSlot:
    """Represents an available time slot."""

    start_time: datetime
    available_minutes: int

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "start_time": self.start_time,
            "available_minutes": self.available_minutes,
        }


class AvailabilityService:
    """Service for checking and managing appointment availability."""

    def __init__(
        self,
        calendar_client: GoogleCalendarClient,
        appointment_repo: AppointmentRepositoryPort,
    ) -> None:
        """Initialize availability service."""
        logger.info("init START - Initializing service")
        self.calendar = calendar_client
        self.appointments = appointment_repo
        logger.info("init END - Service initialized")

    async def get_available_days(
        self,
        workshop: Workshop,
        service_duration_minutes: int,
        max_days: int = 3,
        search_days: int = 30,
        start_from_date: str | None = None,
    ) -> list[str]:
        """
        Find available days for a service at a workshop.

        Returns up to max_days dates (YYYY-MM-DD) with sufficient capacity.
        Excludes Sundays and Example Countryn holidays.

        Args:
            workshop: Workshop entity
            service_duration_minutes: Duration of the service in minutes
            max_days: Maximum number of days to return
            search_days: Number of days to search ahead
            start_from_date: Optional date to start searching from (YYYY-MM-DD)

        Returns:
            List of date strings in YYYY-MM-DD format
        """
        logger.info(
            "get_available_days START - workshop=%s, duration=%d, max_days=%d, start_from=%s",
            workshop.id,
            service_duration_minutes,
            max_days,
            start_from_date,
        )

        available_dates = []
        today = bogota_now().date()

        # Determine start date
        if start_from_date:
            from datetime import datetime as dt

            try:
                requested_start = dt.strptime(start_from_date, "%Y-%m-%d").date()
                # Ensure we don't search in the past (must be at least tomorrow)
                if requested_start <= today:
                    start_date = today
                    initial_offset = 1  # Start from tomorrow
                else:
                    start_date = today
                    initial_offset = (requested_start - today).days
            except ValueError:
                logger.warning(
                    "Invalid start_from_date format: %s, using tomorrow",
                    start_from_date,
                )
                start_date = today
                initial_offset = 1
        else:
            start_date = today
            initial_offset = 1  # Start from tomorrow

        # Start from initial_offset to avoid same-day appointments
        for day_offset in range(initial_offset, initial_offset + search_days):
            check_date = start_date + timedelta(days=day_offset)

            # Skip Sundays (weekday 6)
            if check_date.weekday() == 6:
                continue

            # Skip Example Countryn holidays
            if is_colombian_holiday(check_date):
                logger.debug("Skipping holiday: %s", check_date)
                continue

            # Get day name (monday, tuesday, etc.)
            day_name = check_date.strftime("%A").lower()
            schedule = workshop.get_schedule_for_day(day_name)

            if not schedule or schedule.is_closed:
                continue

            # Check actual available slots using Google Calendar
            # This ensures we find CONTIGUOUS time for one mechanic
            check_datetime = combine_date_time_bogota(check_date.isoformat(), time(0, 0))
            slots = await self.get_available_slots(workshop, check_datetime)

            # Check if any slot has enough contiguous time for the service
            has_availability = any(
                slot.available_minutes >= service_duration_minutes for slot in slots
            )

            logger.debug(
                "Day %s: slots=%d, has_availability=%s, needed=%d min",
                check_date,
                len(slots),
                has_availability,
                service_duration_minutes,
            )

            if has_availability:
                available_dates.append(check_date.strftime("%Y-%m-%d"))

                if len(available_dates) >= max_days:
                    break

        logger.info(
            "get_available_days END - Found %d available days: %s",
            len(available_dates),
            available_dates,
        )
        return available_dates

    async def get_available_slots(
        self,
        workshop: Workshop,
        date: datetime,
    ) -> list[TimeSlot]:
        """
        Get available time slots for a workshop on a given date.

        Returns time ranges with variable available minutes instead of
        fixed-duration slots. The available_minutes indicates maximum
        contiguous time available from start_time.

        Args:
            workshop: Workshop to check
            date: Date to check availability

        Returns:
            List of TimeSlot objects with start_time and available_minutes
        """
        logger.info(
            "get_available_slots START - workshop=%s, date=%s",
            workshop.id,
            date,
        )
        try:
            date_bogota = to_bogota_time(date)
            day_name = get_day_of_week(date_bogota)
            schedule = workshop.get_schedule_for_day(day_name)

            if not schedule or schedule.is_closed:
                logger.info(
                    "get_available_slots END - Workshop closed on %s",
                    day_name,
                )
                return []

            current_date = date_bogota.date()

            # Generate time windows based on schedule
            from app.utils.timezone import combine_date_time_bogota

            day_open = combine_date_time_bogota(current_date.isoformat(), schedule.open_time)
            day_close = combine_date_time_bogota(current_date.isoformat(), schedule.close_time)
            # Slots start when mechanic work begins, not at reception/open time
            slot_start_time = schedule.work_start if schedule.work_start else schedule.open_time
            day_work_start = combine_date_time_bogota(current_date.isoformat(), slot_start_time)

            logger.debug(
                "get_available_slots Schedule: open=%s, work_start=%s, close=%s",
                day_open,
                day_work_start,
                day_close,
            )

            # Fetch events from open_time to capture anything booked before work_start
            events = await self.calendar.get_events(
                workshop.google_calendar_id, day_open, day_close
            )
            logger.info(
                "get_available_slots Found %d existing events",
                len(events),
            )

            # Slot window starts at work_start so bookings are anchored to mechanic hours
            time_windows = [
                (day_work_start, day_close),
            ]

            available_slots = []

            for window_start, window_end in time_windows:
                # Find gaps in this window not occupied by events
                slots = self._find_available_ranges(
                    window_start, window_end, events, workshop.capacity
                )
                available_slots.extend(slots)

            logger.info(
                "get_available_slots END - Found %d available slots",
                len(available_slots),
            )
            return available_slots

        except Exception as e:
            logger.exception("get_available_slots ERROR - %s", e)
            raise

    def _find_available_ranges(
        self,
        window_start: datetime,
        window_end: datetime,
        events: list[dict[str, Any]],
        max_capacity: int,
    ) -> list[TimeSlot]:
        """
        Find available time ranges within a window.

        Args:
            window_start: Window start time
            window_end: Window end time
            events: List of calendar events
            max_capacity: Maximum concurrent appointments

        Returns:
            List of TimeSlots with start_time and available_minutes
        """
        logger.debug(
            "_find_available_ranges START - window=%s to %s, events=%d, capacity=%d",
            window_start,
            window_end,
            len(events),
            max_capacity,
        )
        # Simple approach: divide into 30-min slots and check each
        slots = []
        current = window_start
        slot_duration = timedelta(minutes=30)

        while current < window_end:
            slot_end = min(current + slot_duration, window_end)

            # Count events that overlap with this slot
            overlapping = 0
            for event in events:
                event_start = self._parse_event_time(event.get("start", {}))
                event_end = self._parse_event_time(event.get("end", {}))
                if event_start and event_end:
                    if event_start < slot_end and event_end > current:
                        overlapping += 1

            # If capacity available, calculate available minutes from this point
            if overlapping < max_capacity:
                available_minutes = self._calculate_available_minutes(
                    current, window_end, events, max_capacity
                )
                if available_minutes >= 30:  # Minimum useful window
                    slots.append(
                        TimeSlot(
                            start_time=current,
                            available_minutes=available_minutes,
                        )
                    )
                    # Skip ahead since we've calculated from this point
                    current += timedelta(minutes=available_minutes)
                    continue

            current += slot_duration

        logger.debug(
            "_find_available_ranges END - Found %d slots",
            len(slots),
        )
        return slots

    def _calculate_available_minutes(
        self,
        start: datetime,
        window_end: datetime,
        events: list[dict[str, Any]],
        max_capacity: int,
    ) -> int:
        """Calculate contiguous available minutes from start time."""
        check_duration = timedelta(minutes=15)
        current = start
        available = 0

        while current < window_end:
            slot_end = current + check_duration

            # Count overlapping events
            overlapping = 0
            for event in events:
                event_start = self._parse_event_time(event.get("start", {}))
                event_end = self._parse_event_time(event.get("end", {}))
                if event_start and event_end:
                    if event_start < slot_end and event_end > current:
                        overlapping += 1

            if overlapping >= max_capacity:
                break

            available += 15
            current += check_duration

        return available

    def _parse_event_time(self, time_dict: dict[str, Any]) -> datetime | None:
        """Parse datetime from Google Calendar event time dict."""
        if not time_dict:
            return None
        dt_str = time_dict.get("dateTime") or time_dict.get("date")
        if dt_str:
            return datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
        return None

    async def _check_slot_availability(
        self,
        workshop: Workshop,
        start_time: datetime,
        end_time: datetime,
    ) -> bool:
        """Check if a time slot is available at a workshop."""
        logger.debug(
            "_check_slot_availability START - workshop=%s, start=%s, end=%s",
            workshop.id,
            start_time,
            end_time,
        )
        event_count = await self.calendar.count_events_in_slot(
            workshop.google_calendar_id, start_time, end_time
        )
        is_available = event_count < workshop.capacity
        logger.debug(
            "_check_slot_availability END - events=%d, capacity=%d, available=%s",
            event_count,
            workshop.capacity,
            is_available,
        )
        return is_available

    async def book_with_check(
        self,
        workshop: Workshop,
        start_time: datetime,
        duration_minutes: int,
        user_id: str,
        service_names: list[str],
        user_name: str = "",
        user_phone: str = "",
        user_email: str = "",
        motorcycle_brand: str = "",
        motorcycle_model: str = "",
        notes: str = "",
    ) -> dict[str, Any]:
        """
        Book an appointment with race condition check.

        Args:
            workshop: Workshop for the appointment
            start_time: Appointment start time
            duration_minutes: Appointment duration
            user_id: User's WhatsApp ID
            service_names: List of service names being booked
            user_name: Client's full name
            user_phone: Client's phone number
            user_email: Client's email address
            motorcycle_brand: Brand of the motorcycle
            motorcycle_model: Model of the motorcycle
            notes: User's notes about issues or special requests

        Returns:
            Created calendar event

        Raises:
            SlotUnavailableError: If slot is no longer available
        """
        logger.info(
            "book_with_check START - workshop=%s, user=%s, start=%s, duration=%d, services=%s",
            workshop.id,
            user_id,
            start_time,
            duration_minutes,
            service_names,
        )
        try:
            end_time = start_time + timedelta(minutes=duration_minutes)

            # Join service names for calendar event
            services_text = ", ".join(service_names)
            summary = f"{services_text} - {user_name}"
            description = (
                f"Cliente: {user_name}\n"
                f"Celular: {user_phone}\n"
                f"Correo: {user_email}\n"
                f"WhatsApp: {user_id}\n"
                f"Moto: {motorcycle_brand} {motorcycle_model}\n"
                f"Servicio: {services_text}"
            )
            novedades_text = (
                f"\n\nNovedades reportadas:\n{notes}" if notes else "Sin novedades reportadas"
            )
            description += novedades_text

            logger.info(
                "book_with_check Creating event - summary=%s, calendar_id=%s",
                summary,
                workshop.google_calendar_id[:20] + "...",
            )

            # Use check-before-write pattern
            event = await self.calendar.create_event_with_check(
                calendar_id=workshop.google_calendar_id,
                max_concurrent=workshop.capacity,
                summary=summary,
                start_time=start_time,
                end_time=end_time,
                description=description,
            )

            logger.info(
                "book_with_check END - Event created, event_id=%s",
                event.get("id"),
            )
            return event

        except Exception as e:
            logger.exception("book_with_check ERROR - %s", e)
            raise

    async def find_next_available_slot(
        self,
        workshop: Workshop,
        min_duration_minutes: int,
        after_time: datetime | None = None,
    ) -> TimeSlot | None:
        """
        Find the next available slot at a workshop.

        Args:
            workshop: Workshop to check
            min_duration_minutes: Minimum required duration
            after_time: Start looking after this time

        Returns:
            Next available TimeSlot or None
        """
        logger.info(
            "find_next_available_slot START - workshop=%s, min_duration=%d, after=%s",
            workshop.id,
            min_duration_minutes,
            after_time,
        )
        try:
            if after_time is None:
                after_time = bogota_now()
            else:
                after_time = to_bogota_time(after_time)

            # Check next 7 days
            for day_offset in range(7):
                check_date = after_time + timedelta(days=day_offset)
                slots = await self.get_available_slots(workshop, check_date)

                # Filter slots that are in the future and have enough time
                for slot in slots:
                    if (
                        slot.start_time > after_time
                        and slot.available_minutes >= min_duration_minutes
                    ):
                        logger.info(
                            "find_next_available_slot END - Found slot at %s (%d min)",
                            slot.start_time,
                            slot.available_minutes,
                        )
                        return slot

            logger.info("find_next_available_slot END - No slots found in 7 days")
            return None

        except Exception as e:
            logger.exception("find_next_available_slot ERROR - %s", e)
            raise
