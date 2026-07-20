"""Workshop business logic service."""

from __future__ import annotations

import logging
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from app.infrastructure.ports.database import (
    AppointmentRepositoryPort,
    ServiceRepositoryPort,
    WorkshopRepositoryPort,
)
from app.models.appointment import Appointment, AppointmentCreate
from app.modules.calendar.availability import AvailabilityService, TimeSlot
from app.modules.calendar.client import GoogleCalendarClient, SlotUnavailableError
from app.utils.timezone import bogota_now, format_date_spanish

if TYPE_CHECKING:
    from app.infrastructure.aws.scheduler_client import SchedulerClient

logger = logging.getLogger(__name__)


class BookingError(Exception):
    """Error during booking process."""


class WorkshopService:
    """Business logic for workshop operations."""

    def __init__(
        self,
        workshop_repo: WorkshopRepositoryPort,
        service_repo: ServiceRepositoryPort,
        appointment_repo: AppointmentRepositoryPort,
        calendar_client: GoogleCalendarClient,
        scheduler_client: SchedulerClient | None = None,
    ) -> None:
        """
        Initialize workshop service.

        Args:
            workshop_repo: Workshop repository
            service_repo: Service repository
            appointment_repo: Appointment repository
            calendar_client: Google Calendar client
            scheduler_client: EventBridge Scheduler client for reminders (optional)
        """
        logger.info("init START - Initializing workshop service")
        self.workshops = workshop_repo
        self.services = service_repo
        self.appointments = appointment_repo
        self.calendar = calendar_client
        self.scheduler = scheduler_client
        self.availability = AvailabilityService(calendar_client, appointment_repo)
        logger.info("init END - Workshop service initialized")

    async def get_workshop_list(self) -> list[dict[str, Any]]:
        """
        Get list of active workshops for display.

        Returns:
            List of workshop summaries
        """
        logger.info("get_workshop_list START")
        try:
            workshops = await self.workshops.get_all_active()
            result = [
                {
                    "id": w.id,
                    "name": w.name,
                    "address": w.address,
                    "phone": w.phone,
                    "multibrand_allowed": w.multibrand_allowed,
                    "capacity": w.capacity,
                }
                for w in workshops
            ]
            logger.info("get_workshop_list END - Found %d workshops", len(result))
            return result
        except Exception as e:
            logger.exception("get_workshop_list ERROR - %s", e)
            raise

    async def get_service_list(self) -> list[dict[str, Any]]:
        """
        Get list of active services for display.

        Returns:
            List of service summaries
        """
        logger.info("get_service_list START")
        try:
            services = await self.services.get_all_active()
            result = [
                {
                    "id": s.id,
                    "name": s.name,
                    "type": s.type,
                    "description": s.description,
                    "duration_minutes": s.duration_default,
                }
                for s in services
            ]
            logger.info("get_service_list END - Found %d services", len(result))
            return result
        except Exception as e:
            logger.exception("get_service_list ERROR - %s", e)
            raise

    async def get_available_days(
        self,
        workshop_id: str,
        service_ids: list[str],
        start_from_date: str | None = None,
    ) -> list[str]:
        """
        Get available days for services at a workshop.

        Returns up to 3 dates in YYYY-MM-DD format.

        Args:
            workshop_id: Workshop ID
            service_ids: List of service IDs (to calculate total duration)
            start_from_date: Optional date to start searching from (YYYY-MM-DD)

        Returns:
            List of date strings
        """
        logger.info(
            "get_available_days START - workshop=%s, services=%s, start_from=%s",
            workshop_id,
            service_ids,
            start_from_date,
        )
        try:
            workshop = await self.workshops.get_by_id(workshop_id)
            if not workshop:
                logger.warning("get_available_days END - Workshop not found")
                return []

            # Calculate total duration for all services
            total_duration = 0
            for service_id in service_ids:
                service = await self.services.get_by_id(service_id)
                if not service:
                    logger.warning("get_available_days Service not found: %s", service_id)
                    continue

                # Check if service is available at this workshop
                if not service.is_available_at_workshop(workshop_id):
                    logger.warning(
                        "get_available_days Service %s not available at workshop",
                        service_id,
                    )
                    continue

                duration = service.get_duration_for_workshop(workshop_id)
                total_duration += duration
                logger.debug("get_available_days Service %s: %d min", service_id, duration)

            if total_duration == 0:
                logger.warning("get_available_days END - No valid services found")
                return []

            logger.info("get_available_days Total duration: %d min", total_duration)

            days = await self.availability.get_available_days(
                workshop, total_duration, start_from_date=start_from_date
            )

            logger.info("get_available_days END - Found %d days", len(days))
            return days

        except Exception as e:
            logger.exception("get_available_days ERROR - %s", e)
            raise

    async def get_available_slots(
        self,
        workshop_id: str,
        date: datetime,
    ) -> list[TimeSlot]:
        """
        Get available time slots for a workshop on a date.

        Returns TimeSlots with start_time and available_minutes.
        This allows booking variable-duration appointments.

        Args:
            workshop_id: Workshop ID
            date: Date to check

        Returns:
            List of TimeSlot objects
        """
        logger.info(
            "get_available_slots START - workshop_id=%s, date=%s",
            workshop_id,
            date,
        )
        try:
            workshop = await self.workshops.get_by_id(workshop_id)
            if not workshop:
                logger.warning(
                    "get_available_slots END - Workshop not found: %s",
                    workshop_id,
                )
                return []

            slots = await self.availability.get_available_slots(workshop, date)
            logger.info(
                "get_available_slots END - Found %d slots",
                len(slots),
            )
            return slots
        except Exception as e:
            logger.exception("get_available_slots ERROR - %s", e)
            raise

    async def calculate_total_duration(
        self,
        service_ids: list[str],
        workshop_id: str,
    ) -> int:
        """
        Calculate total duration for multiple services.

        Args:
            service_ids: List of service IDs
            workshop_id: Workshop ID

        Returns:
            Total duration in minutes
        """
        logger.info(
            "calculate_total_duration START - services=%s, workshop=%s",
            service_ids,
            workshop_id,
        )
        try:
            total = 0
            for service_id in service_ids:
                duration = await self.services.get_duration_for_workshop(service_id, workshop_id)
                if duration:
                    total += duration
                    logger.debug(
                        "calculate_total_duration Service %s: %d min",
                        service_id,
                        duration,
                    )
            logger.info(
                "calculate_total_duration END - total=%d min",
                total,
            )
            return total
        except Exception as e:
            logger.exception("calculate_total_duration ERROR - %s", e)
            raise

    def _get_reception_time(self, workshop: Any, date_str: str) -> datetime:
        """
        Get the reception time for a workshop on a given date.

        Reception time is when the customer drops off their motorcycle.

        Args:
            workshop: Workshop entity
            date_str: Date string in YYYY-MM-DD format

        Returns:
            Reception datetime
        """
        from datetime import datetime as dt

        date_obj = dt.strptime(date_str, "%Y-%m-%d").date()
        day_name = date_obj.strftime("%A").lower()
        schedule = workshop.get_schedule_for_day(day_name)

        if schedule and schedule.work_start:
            reception_time = schedule.work_start
        elif schedule and schedule.reception_start:
            reception_time = schedule.reception_start
        elif schedule:
            reception_time = schedule.open_time
        else:
            reception_time = time(8, 0)

        from app.utils.timezone import combine_date_time_bogota

        return combine_date_time_bogota(date_str, reception_time)

    def _get_reception_window(self, workshop: Any, date_str: str) -> str:
        """
        Get the formatted reception window for display.

        Args:
            workshop: Workshop entity
            date_str: Date string in YYYY-MM-DD format

        Returns:
            Formatted reception window (e.g., "7:30 AM - 8:30 AM")
        """
        from datetime import datetime as dt

        date_obj = dt.strptime(date_str, "%Y-%m-%d").date()
        day_name = date_obj.strftime("%A").lower()
        schedule = workshop.get_schedule_for_day(day_name)

        if schedule:
            start = schedule.reception_start or schedule.open_time
            end = (
                schedule.reception_end
                or (datetime.combine(date_obj, start) + timedelta(hours=1)).time()
            )
            return f"{start.strftime('%I:%M %p')} - {end.strftime('%I:%M %p')}"

        return "7:30 AM - 8:30 AM"  # Default

    async def book_appointment(
        self,
        user_id: str,
        workshop_id: str,
        service_ids: list[str],
        requested_date: str,
        user_name: str = "",
        user_phone: str = "",
        user_email: str = "",
        motorcycle_brand: str = "",
        motorcycle_model: str = "",
        motorcycle_mileage: int = 0,
        notes: str = "",
    ) -> Appointment | None:
        """
        Book an appointment.

        Args:
            user_id: User's WhatsApp ID
            workshop_id: Workshop ID
            service_ids: List of service IDs to book
            requested_date: Date in YYYY-MM-DD format
            user_name: Client's full name
            user_phone: Client's phone number
            user_email: Client's email address
            motorcycle_brand: Motorcycle brand
            motorcycle_model: Motorcycle model
            motorcycle_mileage: Current mileage
            notes: User notes or reported issues

        Returns:
            Created appointment or None if booking failed

        Raises:
            BookingError: If booking fails
        """
        logger.info(
            "book_appointment START - user=%s, workshop=%s, services=%s, date=%s",
            user_id,
            workshop_id,
            service_ids,
            requested_date,
        )
        try:
            # Get workshop
            workshop = await self.workshops.get_by_id(workshop_id)
            if not workshop:
                logger.error("book_appointment ERROR - Workshop not found: %s", workshop_id)
                msg = "Taller no encontrado"
                raise BookingError(msg)

            logger.info(
                "book_appointment Workshop found: %s, calendar_id=%s",
                workshop.name,
                workshop.google_calendar_id[:20] + "...",
            )

            # Validate motorcycle brand vs workshop
            if not workshop.multibrand_allowed:
                brand_lower = motorcycle_brand.lower().strip()
                if brand_lower not in ("royal enfield", "royalenfield", "royal-enfield"):
                    logger.warning(
                        "book_appointment Brand %s not allowed at workshop %s",
                        motorcycle_brand,
                        workshop.name,
                    )
                    msg = (
                        f"El taller {workshop.name} solo atiende motocicletas Royal Enfield. "
                        "Por favor agenda en el taller Riverside que es multimarca."
                    )
                    raise BookingError(msg)

            # Validate services
            service_names = []
            for service_id in service_ids:
                service = await self.services.get_by_id(service_id)
                if not service:
                    logger.error("book_appointment ERROR - Service not found: %s", service_id)
                    msg = f"Servicio {service_id} no encontrado"
                    raise BookingError(msg)

                # Check if service is available at this workshop
                if not service.is_available_at_workshop(workshop_id):
                    logger.warning(
                        "book_appointment Service %s not available at workshop %s",
                        service.name,
                        workshop.name,
                    )
                    msg = f"El servicio '{service.name}' no está disponible en el taller {workshop.name}."
                    raise BookingError(msg)

                service_names.append(service.name)

            logger.info("book_appointment Services: %s", service_names)

            # Calculate total duration
            duration = await self.calculate_total_duration(service_ids, workshop_id)
            if duration == 0:
                logger.error("book_appointment ERROR - Duration is 0")
                msg = "No se pudo calcular la duración del servicio"
                raise BookingError(msg)

            # Get reception time for the requested date
            requested_time = self._get_reception_time(workshop, requested_date)

            # Check if date is in the past
            now_bogota = bogota_now()
            if requested_time.date() < now_bogota.date():
                logger.warning(
                    "book_appointment Attempted to book in past: %s < %s",
                    requested_time.date(),
                    now_bogota.date(),
                )
                msg = "No se puede agendar una cita en el pasado."
                raise BookingError(msg)

            logger.info(
                "book_appointment Duration=%d min, reception=%s",
                duration,
                requested_time,
            )

            # Find the best available slot starting from reception time
            # This handles the case where reception time is full but later slots are available
            booking_slot = await self.availability.find_next_available_slot(
                workshop=workshop,
                min_duration_minutes=duration,
                after_time=requested_time - timedelta(minutes=1),  # Include reception time itself
            )

            if not booking_slot:
                logger.warning(
                    "book_appointment No available slots on %s for %d minutes",
                    requested_date,
                    duration,
                )
                msg = "No hay disponibilidad para este servicio en el día seleccionado."
                raise BookingError(msg)

            # Validate the slot is on the same day (not a future day)
            if booking_slot.start_time.date() != requested_time.date():
                logger.warning(
                    "book_appointment No slots on requested day %s, next available is %s",
                    requested_time.date(),
                    booking_slot.start_time.date(),
                )
                msg = "No hay disponibilidad para este servicio en el día seleccionado."
                raise BookingError(msg)

            # Use the found slot's start time for the actual calendar event
            actual_start_time = booking_slot.start_time

            logger.info(
                "book_appointment Found slot at %s (reception was %s)",
                actual_start_time,
                requested_time,
            )

            # Book with race condition check
            event = await self.availability.book_with_check(
                workshop=workshop,
                start_time=actual_start_time,
                duration_minutes=duration,
                user_id=user_id,
                service_names=service_names,
                user_name=user_name,
                user_phone=user_phone,
                user_email=user_email,
                motorcycle_brand=motorcycle_brand,
                motorcycle_model=motorcycle_model,
                notes=notes,
            )

            logger.info(
                "book_appointment Calendar event created: %s",
                event.get("id"),
            )

            # Create appointment record
            # Note: scheduled_time is the actual work slot time (for calendar sync),
            # but the user is shown the reception_window (constant drop-off time)
            create_data = AppointmentCreate(
                user_id=user_id,
                user_name=user_name,
                user_phone=user_phone,
                user_email=user_email,
                workshop_id=workshop_id,
                service_ids=service_ids,
                scheduled_time=actual_start_time,
                motorcycle_brand=motorcycle_brand,
                motorcycle_model=motorcycle_model,
                motorcycle_mileage=motorcycle_mileage,
                notes=notes,
            )

            appointment = await self.appointments.create(
                create_data,
                google_event_id=event["id"],
                duration_minutes=duration,
            )

            # Schedule reminder notification (day before at 6 PM)
            if self.scheduler:
                try:
                    await self.scheduler.create_reminder_schedule(
                        appointment_id=appointment.id,
                        appointment_time=actual_start_time,
                        user_id=user_id,
                        workshop_name=workshop.name,
                        workshop_address=workshop.address,
                        formatted_date=format_date_spanish(requested_time),
                        reception_window=self._get_reception_window(workshop, requested_date),
                    )
                except Exception as e:
                    logger.warning("Failed to create reminder schedule: %s", e)

            logger.info(
                "book_appointment END - Appointment created: %s for user %s at %s",
                appointment.id,
                user_id,
                workshop.name,
            )
            return appointment

        except BookingError:
            raise
        except SlotUnavailableError as e:
            logger.warning("book_appointment Slot became unavailable: %s", e)
            msg = "El día seleccionado ya no tiene disponibilidad. Por favor selecciona otro día."
            raise BookingError(msg) from e
        except Exception as e:
            logger.exception("book_appointment ERROR - Unexpected error: %s", e)
            raise

    async def cancel_appointment(self, appointment_id: str, user_id: str) -> bool:
        """
        Cancel an appointment.

        Cancellation must be done at least one day before the appointment.

        Args:
            appointment_id: Appointment ID
            user_id: User ID (for verification)

        Returns:
            True if cancelled successfully

        Raises:
            BookingError: If cancellation is not allowed
        """
        logger.info(
            "cancel_appointment START - appointment=%s, user=%s",
            appointment_id,
            user_id,
        )
        try:
            appointment = await self.appointments.get_by_id(appointment_id)
            if not appointment:
                logger.warning("cancel_appointment END - Appointment not found")
                return False

            if appointment.user_id != user_id:
                logger.warning(
                    "cancel_appointment END - User %s tried to cancel appointment %s owned by %s",
                    user_id,
                    appointment_id,
                    appointment.user_id,
                )
                return False

            # Check if cancellation is allowed (must be at least one day before)
            now_bogota = bogota_now()
            appointment_date = appointment.scheduled_time.date()
            today = now_bogota.date()

            if appointment_date <= today:
                logger.warning(
                    "cancel_appointment Attempted same-day cancellation: %s <= %s",
                    appointment_date,
                    today,
                )
                msg = "Solo se puede cancelar hasta el día anterior a la cita."
                raise BookingError(msg)

            # Get workshop for calendar ID
            workshop = await self.workshops.get_by_id(appointment.workshop_id)
            if workshop:
                # Delete calendar event
                await self.calendar.delete_event(
                    workshop.google_calendar_id,
                    appointment.google_event_id,
                )

            # Update appointment status to CANCELLED (persists in DB)
            await self.appointments.cancel(appointment_id)

            # Delete reminder schedule
            if self.scheduler:
                try:
                    await self.scheduler.delete_reminder_schedule(appointment_id)
                except Exception as e:
                    logger.warning("Failed to delete reminder schedule: %s", e)

            logger.info(
                "cancel_appointment END - Cancelled appointment %s",
                appointment_id,
            )
            return True

        except BookingError:
            raise
        except Exception as e:
            logger.exception("cancel_appointment ERROR - %s", e)
            raise

    async def update_appointment(
        self,
        appointment_id: str,
        user_id: str,
        new_date: str | None = None,
        new_workshop_id: str | None = None,
        new_service_ids: list[str] | None = None,
        new_notes: str | None = None,
    ) -> dict[str, Any]:
        """
        Update an existing appointment.

        Modifications must be done at least one day before the appointment.

        Args:
            appointment_id: Appointment ID to update
            user_id: User ID (for verification)
            new_date: New date in YYYY-MM-DD format (optional)
            new_workshop_id: New workshop ID (optional)
            new_service_ids: New list of service IDs (optional)
            new_notes: New notes (optional)

        Returns:
            Updated appointment details

        Raises:
            BookingError: If update fails
        """
        logger.info(
            "update_appointment START - appointment=%s, user=%s",
            appointment_id,
            user_id,
        )
        try:
            # Fetch existing appointment
            appointment = await self.appointments.get_by_id(appointment_id)
            if not appointment:
                msg = "No se encontró la cita."
                raise BookingError(msg)

            if appointment.user_id != user_id:
                msg = "No tienes permiso para modificar esta cita."
                raise BookingError(msg)

            # Check if modification is allowed (must be at least one day before)
            now_bogota = bogota_now()
            appointment_date = appointment.scheduled_time.date()
            today = now_bogota.date()

            if appointment_date <= today:
                msg = "Solo se puede modificar hasta el día anterior a la cita."
                raise BookingError(msg)

            # Resolve effective values (new or keep existing)
            effective_workshop_id = new_workshop_id or appointment.workshop_id

            # Get new workshop
            new_workshop = await self.workshops.get_by_id(effective_workshop_id)
            if not new_workshop:
                msg = f"Taller '{effective_workshop_id}' no encontrado."
                raise BookingError(msg)

            # Validate motorcycle brand vs new workshop
            if new_workshop_id and not new_workshop.multibrand_allowed:
                brand_lower = appointment.motorcycle_brand.lower().strip()
                if brand_lower not in ("royal enfield", "royalenfield", "royal-enfield"):
                    msg = (
                        f"El taller {new_workshop.name} solo atiende motocicletas Royal Enfield. "
                        "Tu moto es {appointment.motorcycle_brand}."
                    )
                    raise BookingError(msg)

            effective_service_ids = new_service_ids or appointment.service_ids

            # Validate services
            service_names = []
            for sid in effective_service_ids:
                service = await self.services.get_by_id(sid)
                if not service:
                    msg = f"Servicio '{sid}' no encontrado."
                    raise BookingError(msg)

                if not service.is_available_at_workshop(effective_workshop_id):
                    msg = f"El servicio '{service.name}' no está disponible en el taller {new_workshop.name}."
                    raise BookingError(msg)

                service_names.append(service.name)

            # Recalculate duration
            duration = await self.calculate_total_duration(
                effective_service_ids,
                effective_workshop_id,
            )
            if duration == 0:
                msg = "No se pudo calcular la duración de los servicios."
                raise BookingError(msg)

            # Determine effective date and time
            if new_date:
                effective_time = self._get_reception_time(new_workshop, new_date)
                # Validate new date is not in the past
                if effective_time.date() < today:
                    msg = "No se puede mover la cita a una fecha en el pasado."
                    raise BookingError(msg)
            else:
                effective_time = appointment.scheduled_time

            logger.info(
                "update_appointment Effective: workshop=%s, time=%s, services=%s",
                effective_workshop_id,
                effective_time,
                effective_service_ids,
            )

            # Handle calendar update
            workshop_changed = new_workshop_id and new_workshop_id != appointment.workshop_id
            google_event_id = appointment.google_event_id
            old_workshop = await self.workshops.get_by_id(appointment.workshop_id)

            # Determine effective notes
            effective_notes = new_notes if new_notes is not None else appointment.notes

            if workshop_changed or new_date:
                # Need to create new event and delete old one
                event = await self.availability.book_with_check(
                    workshop=new_workshop,
                    start_time=effective_time,
                    duration_minutes=duration,
                    user_id=user_id,
                    service_names=service_names,
                    user_name=appointment.user_name,
                    user_phone=appointment.user_phone,
                    user_email=appointment.user_email,
                    motorcycle_brand=appointment.motorcycle_brand,
                    motorcycle_model=appointment.motorcycle_model,
                    notes=effective_notes,
                )
                google_event_id = event["id"]
                logger.info("update_appointment New calendar event: %s", google_event_id)

                # Delete old event
                if old_workshop:
                    await self.calendar.delete_event(
                        old_workshop.google_calendar_id,
                        appointment.google_event_id,
                    )
                    logger.info("update_appointment Old calendar event deleted")
            elif new_service_ids:
                # Same workshop, same date, but services changed - update event
                end_time = effective_time + timedelta(minutes=duration)
                calendar_updates = {
                    "summary": f"{', '.join(service_names)} - {appointment.user_name}",
                    "end": {
                        "dateTime": end_time.isoformat(),
                        "timeZone": "America/Bogota",
                    },
                }
                await self.calendar.update_event(
                    new_workshop.google_calendar_id,
                    appointment.google_event_id,
                    calendar_updates,
                )
                logger.info("update_appointment Calendar event patched")

            # Build database updates
            db_updates: dict[str, Any] = {
                "google_event_id": google_event_id,
                "duration_minutes": duration,
            }
            if new_date:
                db_updates["scheduled_time"] = effective_time
            if new_workshop_id:
                db_updates["workshop_id"] = new_workshop_id
            if new_service_ids:
                db_updates["service_ids"] = new_service_ids
            if new_notes is not None:
                db_updates["notes"] = new_notes

            updated = await self.appointments.update(appointment_id, db_updates)
            if not updated:
                msg = "Error actualizando la cita en la base de datos."
                raise BookingError(msg)

            # Update reminder schedule if date changed
            if self.scheduler and new_date:
                try:
                    await self.scheduler.update_reminder_schedule(
                        appointment_id=appointment_id,
                        new_appointment_time=effective_time,
                        user_id=user_id,
                        workshop_name=new_workshop.name,
                        workshop_address=new_workshop.address,
                        formatted_date=format_date_spanish(effective_time),
                        reception_window=self._get_reception_window(
                            new_workshop, effective_time.strftime("%Y-%m-%d")
                        ),
                    )
                except Exception as e:
                    logger.warning("Failed to update reminder schedule: %s", e)

            logger.info(
                "update_appointment END - Updated appointment %s",
                appointment_id,
            )

            return {
                "id": updated.id,
                "workshop_id": updated.workshop_id,
                "workshop_name": new_workshop.name,
                "service_names": service_names,
                "scheduled_date": effective_time.strftime("%Y-%m-%d"),
                "reception_window": self._get_reception_window(
                    new_workshop, effective_time.strftime("%Y-%m-%d")
                ),
                "duration_minutes": updated.duration_minutes,
                "status": updated.status.value,
            }

        except BookingError:
            raise
        except SlotUnavailableError as e:
            logger.warning("update_appointment Slot unavailable: %s", e)
            msg = "El día solicitado ya no tiene disponibilidad."
            raise BookingError(msg) from e
        except Exception as e:
            logger.exception("update_appointment ERROR - %s", e)
            raise

    async def get_user_appointments(
        self,
        user_id: str,
        include_past: bool = False,
    ) -> list[dict[str, Any]]:
        """
        Get appointments for a user.

        Args:
            user_id: User's WhatsApp ID
            include_past: Include past appointments

        Returns:
            List of appointment details
        """
        logger.info(
            "get_user_appointments START - user=%s, include_past=%s",
            user_id,
            include_past,
        )
        try:
            from app.models.appointment import AppointmentStatus

            appointments = await self.appointments.get_by_user(user_id)

            results = []
            now = bogota_now()

            for apt in appointments:
                # Skip past appointments unless requested
                if not include_past and apt.scheduled_time < now:
                    continue

                # Skip cancelled appointments
                if apt.status == AppointmentStatus.CANCELLED:
                    continue

                # Get related data
                workshop = await self.workshops.get_by_id(apt.workshop_id)

                # Get all service names
                service_names = []
                for sid in apt.service_ids:
                    service = await self.services.get_by_id(sid)
                    if service:
                        service_names.append(service.name)

                # Get reception window
                reception_window = ""
                if workshop:
                    reception_window = self._get_reception_window(
                        workshop, apt.scheduled_time.strftime("%Y-%m-%d")
                    )

                # Format notes with quotes to show they are customer's words
                notes_formatted = f'"{apt.notes}"' if apt.notes else "Ninguna"

                results.append(
                    {
                        "id": apt.id,
                        "workshop_name": workshop.name if workshop else "Unknown",
                        "service_names": service_names,
                        "scheduled_date": apt.scheduled_time.strftime("%Y-%m-%d"),
                        "formatted_date": format_date_spanish(apt.scheduled_time),
                        "reception_window": reception_window,
                        "duration_minutes": apt.duration_minutes,
                        "status": apt.status.value,
                        "user_name": apt.user_name,
                        "user_phone": apt.user_phone,
                        "user_email": apt.user_email,
                        "motorcycle_brand": apt.motorcycle_brand,
                        "motorcycle_model": apt.motorcycle_model,
                        "motorcycle_mileage": apt.motorcycle_mileage,
                        "notes": notes_formatted,
                    }
                )

            # Sort chronologically (earliest first)
            results.sort(key=lambda r: r["scheduled_date"])

            logger.info(
                "get_user_appointments END - Found %d appointments",
                len(results),
            )
            return results

        except Exception as e:
            logger.exception("get_user_appointments ERROR - %s", e)
            raise
