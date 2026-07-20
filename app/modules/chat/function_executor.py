"""Function executor for handling AI function calls."""

import logging
from typing import Any

from app.config import get_settings
from app.infrastructure.ports.database import (
    AppointmentRepositoryPort,
    ServiceRepositoryPort,
    WorkshopRepositoryPort,
)
from app.modules.calendar.client import GoogleCalendarClient
from app.modules.workshops.service import BookingError, WorkshopService

logger = logging.getLogger(__name__)


class FunctionExecutor:
    """Executes functions called by the AI and returns structured results."""

    def __init__(
        self,
        workshop_repo: WorkshopRepositoryPort,
        service_repo: ServiceRepositoryPort,
        appointment_repo: AppointmentRepositoryPort,
    ) -> None:
        """Initialize function executor with dependencies."""
        logger.info("init START - Initializing executor")

        # Initialize repositories
        self.workshop_repo = workshop_repo
        self.service_repo = service_repo
        self.appointment_repo = appointment_repo

        # Initialize calendar client
        self.calendar_client = GoogleCalendarClient()

        # Initialize scheduler client for reminders (AWS only)
        scheduler_client = None
        settings = get_settings()
        if settings.cloud_provider == "AWS" and settings.reminder_lambda_arn:
            from app.infrastructure.aws.scheduler_client import SchedulerClient

            scheduler_client = SchedulerClient()
            logger.info("init Scheduler client initialized for reminders")

        # Initialize workshop service
        self.workshop_service = WorkshopService(
            workshop_repo=self.workshop_repo,
            service_repo=self.service_repo,
            appointment_repo=self.appointment_repo,
            calendar_client=self.calendar_client,
            scheduler_client=scheduler_client,
        )
        logger.info("init END - Executor initialized")

    async def execute(
        self,
        function_name: str,
        args: dict[str, Any],
        user_id: str,
    ) -> dict[str, Any]:
        """
        Execute a function by name with given arguments.

        Args:
            function_name: Name of the function to execute
            args: Arguments for the function
            user_id: User's WhatsApp ID (for user-specific operations)

        Returns:
            Function result as a dictionary
        """
        logger.info(
            "execute START - function=%s, args=%s, user=%s",
            function_name,
            args,
            user_id,
        )
        try:
            result = await self._dispatch(function_name, args, user_id)
            logger.info(
                "execute END - function=%s, success=True",
                function_name,
            )
            return {"success": True, "data": result}
        except BookingError as e:
            logger.warning("execute BookingError - %s", e)
            return {"success": False, "error": str(e)}
        except Exception as e:
            logger.exception("execute ERROR - %s", e)
            return {"success": False, "error": f"Error ejecutando {function_name}: {e}"}

    async def _dispatch(
        self,
        function_name: str,
        args: dict[str, Any],
        user_id: str,
    ) -> Any:
        """Dispatch function call to the appropriate handler."""
        if function_name == "get_workshops":
            return await self._get_workshops()
        elif function_name == "get_services":
            return await self._get_services()
        elif function_name == "get_available_days":
            return await self._get_available_days(args)
        elif function_name == "book_appointment":
            return await self._book_appointment(args, user_id)
        elif function_name == "get_user_appointments":
            return await self._get_user_appointments(args, user_id)
        elif function_name == "cancel_appointment":
            return await self._cancel_appointment(args, user_id)
        elif function_name == "update_appointment":
            return await self._update_appointment(args, user_id)
        else:
            msg = f"Unknown function: {function_name}"
            raise ValueError(msg)

    async def _get_workshops(self) -> list[dict[str, Any]]:
        """Get list of available workshops."""
        logger.info("_get_workshops Fetching workshops")
        return await self.workshop_service.get_workshop_list()

    async def _get_services(self) -> list[dict[str, Any]]:
        """Get list of available services."""
        logger.info("_get_services Fetching services")
        return await self.workshop_service.get_service_list()

    async def _get_available_days(self, args: dict[str, Any]) -> list[dict[str, str]]:
        """Get available days for services at a workshop."""
        from datetime import datetime as dt

        from app.utils.timezone import BOGOTA_TZ, format_date_spanish

        workshop_id = args.get("workshop_id")
        # Support both service_ids (list) and service_id (single) for backwards compatibility
        service_ids = args.get("service_ids")
        if not service_ids:
            service_id = args.get("service_id")
            service_ids = [service_id] if service_id else None
        start_from_date = args.get("start_from_date")

        if not workshop_id or not service_ids:
            msg = "Se requiere workshop_id y service_ids"
            raise ValueError(msg)

        logger.info(
            "_get_available_days workshop=%s, services=%s, start_from=%s",
            workshop_id,
            service_ids,
            start_from_date,
        )

        date_strings = await self.workshop_service.get_available_days(
            workshop_id, service_ids, start_from_date
        )

        # Convert date strings to objects with precomputed day of week
        # This prevents the AI from incorrectly calculating the day of week
        result = []
        for date_str in date_strings:
            date_obj = dt.strptime(date_str, "%Y-%m-%d")
            date_bogota = BOGOTA_TZ.localize(date_obj)
            result.append(
                {
                    "date": date_str,
                    "formatted": format_date_spanish(date_bogota),
                }
            )

        return result

    async def _book_appointment(
        self,
        args: dict[str, Any],
        user_id: str,
    ) -> dict[str, Any]:
        """Book an appointment."""
        workshop_id = args.get("workshop_id")
        service_ids = args.get("service_ids", [])
        date_str = args.get("date")
        user_name = args.get("user_name")
        user_phone = args.get("user_phone")
        user_email = args.get("user_email")
        motorcycle_brand = args.get("motorcycle_brand")
        motorcycle_model = args.get("motorcycle_model")
        motorcycle_mileage = args.get("motorcycle_mileage")
        notes = args.get("notes", "")

        if not all(
            [
                workshop_id,
                service_ids,
                date_str,
                user_name,
                user_phone,
                user_email,
                motorcycle_brand,
                motorcycle_model,
                motorcycle_mileage is not None,
            ]
        ):
            msg = (
                "Se requiere workshop_id, service_ids, date, user_name, user_phone, "
                "user_email, motorcycle_brand, motorcycle_model y motorcycle_mileage"
            )
            raise ValueError(msg)

        logger.info(
            "_book_appointment workshop=%s, services=%s, date=%s, moto=%s %s",
            workshop_id,
            service_ids,
            date_str,
            motorcycle_brand,
            motorcycle_model,
        )

        appointment = await self.workshop_service.book_appointment(
            user_id=user_id,
            workshop_id=workshop_id,
            service_ids=service_ids,
            requested_date=date_str,
            user_name=user_name,
            user_phone=user_phone,
            user_email=user_email,
            motorcycle_brand=motorcycle_brand,
            motorcycle_model=motorcycle_model,
            motorcycle_mileage=int(motorcycle_mileage),
            notes=notes,
        )

        if appointment:
            # Get workshop for reception window
            workshop = await self.workshop_repo.get_by_id(workshop_id)
            reception_window = ""
            if workshop:
                reception_window = self.workshop_service._get_reception_window(workshop, date_str)

            return {
                "id": appointment.id,
                "workshop_id": appointment.workshop_id,
                "scheduled_date": date_str,
                "reception_window": reception_window,
                "duration_minutes": appointment.duration_minutes,
                "status": appointment.status.value,
                "recommendation": (
                    "Para brindarte un mejor servicio, te recomendamos traer la motocicleta lavada. "
                    "Esto nos permite realizar una mejor inspección y diagnóstico."
                ),
            }

        msg = "No se pudo crear la cita"
        raise BookingError(msg)

    async def _get_user_appointments(
        self,
        args: dict[str, Any],
        user_id: str,
    ) -> dict[str, Any]:
        """Get user's appointments."""
        include_past = args.get("include_past", False)

        logger.info(
            "_get_user_appointments user=%s, include_past=%s",
            user_id,
            include_past,
        )

        appointments = await self.workshop_service.get_user_appointments(user_id, include_past)

        # Return structured response with explicit count to prevent AI from
        # hallucinating extra appointments from conversation history
        return {
            "total_appointments": len(appointments),
            "appointments": appointments,
            "instruction": (
                f"El usuario tiene EXACTAMENTE {len(appointments)} cita(s) activa(s). "
                "SOLO reporta las citas listadas aquí. NO agregues citas de mensajes "
                "anteriores en la conversación, ya que pueden haber sido canceladas o eliminadas. "
                "USA el campo 'formatted_date' para mostrar la fecha y hora de cada cita, "
                "ya que contiene el día de la semana correcto en español."
            ),
        }

    async def _resolve_appointment(
        self,
        user_id: str,
        scheduled_date: str | None = None,
    ) -> str:
        """
        Resolve an appointment by date or auto-resolve if user has only one.

        Args:
            user_id: User's WhatsApp ID
            scheduled_date: Optional date to match (YYYY-MM-DD format)

        Returns:
            Valid appointment ID

        Raises:
            BookingError: If appointment cannot be resolved
        """
        appointments = await self.workshop_service.get_user_appointments(user_id)

        if not appointments:
            msg = "No tienes citas pendientes."
            raise BookingError(msg)

        # If date provided, try to find matching appointment
        if scheduled_date:
            for appt in appointments:
                # Compare dates (scheduled_date is YYYY-MM-DD)
                if appt.get("scheduled_date") == scheduled_date:
                    logger.info(
                        "_resolve_appointment Found by date %s: %s",
                        scheduled_date,
                        appt["id"],
                    )
                    return appt["id"]

            # Date provided but no match found
            msg = (
                f"No encontré una cita para el {scheduled_date}. "
                "Tus citas pendientes son:\n"
                + "\n".join(
                    f"- {a['formatted_date']} en {a['workshop_name']} ({', '.join(a['service_names'])})"
                    for a in appointments
                )
            )
            raise BookingError(msg)

        # No date provided — auto-resolve if only one appointment
        if len(appointments) == 1:
            resolved_id = appointments[0]["id"]
            logger.info(
                "_resolve_appointment Auto-resolved to %s (single appointment)",
                resolved_id,
            )
            return resolved_id

        # Multiple appointments and no date — ask user to specify
        msg = "Tienes varias citas pendientes. ¿Cuál quieres modificar?\n" + "\n".join(
            f"- {a['formatted_date']} en {a['workshop_name']} ({', '.join(a['service_names'])})"
            for a in appointments
        )
        raise BookingError(msg)

    async def _cancel_appointment(
        self,
        args: dict[str, Any],
        user_id: str,
    ) -> dict[str, Any]:
        """Cancel an appointment."""
        scheduled_date = args.get("scheduled_date")

        # Resolve appointment by date or auto-resolve
        appointment_id = await self._resolve_appointment(user_id, scheduled_date)

        logger.info(
            "_cancel_appointment appointment=%s, user=%s",
            appointment_id,
            user_id,
        )

        success = await self.workshop_service.cancel_appointment(appointment_id, user_id)

        if success:
            return {"cancelled": True, "appointment_id": appointment_id}

        return {
            "cancelled": False,
            "message": "No se encontró la cita o no tienes permiso para cancelarla",
        }

    async def _update_appointment(
        self,
        args: dict[str, Any],
        user_id: str,
    ) -> dict[str, Any]:
        """Update an existing appointment."""
        current_scheduled_date = args.get("current_scheduled_date")

        # Resolve appointment by date or auto-resolve
        appointment_id = await self._resolve_appointment(user_id, current_scheduled_date)

        logger.info(
            "_update_appointment appointment=%s, user=%s, updates=%s",
            appointment_id,
            user_id,
            {k: v for k, v in args.items() if k != "current_scheduled_date"},
        )

        result = await self.workshop_service.update_appointment(
            appointment_id=appointment_id,
            user_id=user_id,
            new_date=args.get("date"),
            new_workshop_id=args.get("workshop_id"),
            new_service_ids=args.get("service_ids"),
            new_notes=args.get("notes"),
        )

        return result
