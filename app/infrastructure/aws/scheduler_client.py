"""EventBridge Scheduler client for appointment reminders."""

import json
import logging
from datetime import datetime, timedelta

import boto3
import pytz
from botocore.exceptions import ClientError

from app.config import get_settings
from app.utils.timezone import BOGOTA_TZ, bogota_now, to_bogota_time

logger = logging.getLogger(__name__)

REMINDER_HOUR = 18
REMINDER_MINUTE = 0


class SchedulerClient:
    """EventBridge Scheduler client for managing appointment reminders."""

    def __init__(self) -> None:
        """Initialize Scheduler client from settings."""
        settings = get_settings()
        self.client = boto3.client("scheduler", region_name=settings.aws_region)
        self.target_lambda_arn = settings.reminder_lambda_arn
        self.role_arn = settings.scheduler_role_arn
        self.schedule_group = f"appointbot-reminders-{settings.app_env}"

        logger.info(
            "SchedulerClient initialized - group=%s, lambda=%s",
            self.schedule_group,
            self.target_lambda_arn[:50] + "..." if self.target_lambda_arn else "NOT_SET",
        )

    def _get_schedule_name(self, appointment_id: str) -> str:
        """Generate unique schedule name from appointment ID."""
        return f"reminder-{appointment_id}"

    def _calculate_reminder_time(self, appointment_time: datetime) -> datetime | None:
        """
        Calculate when the reminder should be sent.

        Returns 6 PM Bogota time the day before the appointment,
        or None if the reminder time would be in the past.
        """
        appointment_bogota = to_bogota_time(appointment_time)
        reminder_date = appointment_bogota.date() - timedelta(days=1)

        reminder_datetime = BOGOTA_TZ.localize(
            datetime.combine(
                reminder_date,
                datetime.min.time().replace(hour=REMINDER_HOUR, minute=REMINDER_MINUTE),
            )
        )

        now = bogota_now()
        if reminder_datetime <= now:
            logger.info(
                "Reminder time %s is in the past (now: %s), skipping",
                reminder_datetime,
                now,
            )
            return None

        return reminder_datetime

    def _build_schedule_expression(self, reminder_time: datetime) -> str:
        """Build EventBridge Scheduler 'at' expression in UTC."""
        reminder_utc = reminder_time.astimezone(pytz.UTC)
        return f"at({reminder_utc.strftime('%Y-%m-%dT%H:%M:%S')})"

    async def create_reminder_schedule(
        self,
        appointment_id: str,
        appointment_time: datetime,
        user_id: str,
        workshop_name: str,
        workshop_address: str,
        formatted_date: str,
        reception_window: str,
    ) -> bool:
        """
        Create a one-time schedule for appointment reminder.

        Returns True if schedule was created, False if skipped.
        """
        if not self.target_lambda_arn or not self.role_arn:
            logger.warning("Scheduler not configured, skipping reminder creation")
            return False

        logger.info(
            "create_reminder_schedule START - appointment=%s, time=%s",
            appointment_id,
            appointment_time,
        )

        reminder_time = self._calculate_reminder_time(appointment_time)
        if reminder_time is None:
            logger.info("create_reminder_schedule END - Skipped (past reminder time)")
            return False

        schedule_name = self._get_schedule_name(appointment_id)
        schedule_expression = self._build_schedule_expression(reminder_time)

        payload = {
            "source": "appointbot.reminder",
            "detail-type": "AppointmentReminder",
            "detail": {
                "appointment_id": appointment_id,
                "user_id": user_id,
                "workshop_name": workshop_name,
                "workshop_address": workshop_address,
                "formatted_date": formatted_date,
                "reception_window": reception_window,
            },
        }

        try:
            self.client.create_schedule(
                Name=schedule_name,
                GroupName=self.schedule_group,
                ScheduleExpression=schedule_expression,
                ScheduleExpressionTimezone="UTC",
                FlexibleTimeWindow={"Mode": "OFF"},
                Target={
                    "Arn": self.target_lambda_arn,
                    "RoleArn": self.role_arn,
                    "Input": json.dumps(payload),
                },
                ActionAfterCompletion="DELETE",
            )

            logger.info(
                "create_reminder_schedule END - Created %s for %s",
                schedule_name,
                reminder_time,
            )
            return True

        except ClientError as e:
            logger.exception("create_reminder_schedule ERROR - %s", e)
            raise

    async def update_reminder_schedule(
        self,
        appointment_id: str,
        new_appointment_time: datetime,
        user_id: str,
        workshop_name: str,
        workshop_address: str,
        formatted_date: str,
        reception_window: str,
    ) -> bool:
        """
        Update an existing reminder schedule with new appointment time.

        If new time results in past reminder, deletes the schedule instead.
        """
        if not self.target_lambda_arn or not self.role_arn:
            logger.warning("Scheduler not configured, skipping reminder update")
            return False

        logger.info(
            "update_reminder_schedule START - appointment=%s, new_time=%s",
            appointment_id,
            new_appointment_time,
        )

        reminder_time = self._calculate_reminder_time(new_appointment_time)

        if reminder_time is None:
            await self.delete_reminder_schedule(appointment_id)
            return False

        schedule_name = self._get_schedule_name(appointment_id)
        schedule_expression = self._build_schedule_expression(reminder_time)

        payload = {
            "source": "appointbot.reminder",
            "detail-type": "AppointmentReminder",
            "detail": {
                "appointment_id": appointment_id,
                "user_id": user_id,
                "workshop_name": workshop_name,
                "workshop_address": workshop_address,
                "formatted_date": formatted_date,
                "reception_window": reception_window,
            },
        }

        try:
            self.client.update_schedule(
                Name=schedule_name,
                GroupName=self.schedule_group,
                ScheduleExpression=schedule_expression,
                ScheduleExpressionTimezone="UTC",
                FlexibleTimeWindow={"Mode": "OFF"},
                Target={
                    "Arn": self.target_lambda_arn,
                    "RoleArn": self.role_arn,
                    "Input": json.dumps(payload),
                },
                ActionAfterCompletion="DELETE",
            )

            logger.info("update_reminder_schedule END - Updated to %s", reminder_time)
            return True

        except self.client.exceptions.ResourceNotFoundException:
            logger.info("Schedule not found, creating new one")
            return await self.create_reminder_schedule(
                appointment_id,
                new_appointment_time,
                user_id,
                workshop_name,
                workshop_address,
                formatted_date,
                reception_window,
            )
        except ClientError as e:
            logger.exception("update_reminder_schedule ERROR - %s", e)
            raise

    async def delete_reminder_schedule(self, appointment_id: str) -> bool:
        """
        Delete a reminder schedule.

        Returns True if deleted, False if not found.
        """
        if not self.target_lambda_arn:
            return False

        logger.info("delete_reminder_schedule START - appointment=%s", appointment_id)

        schedule_name = self._get_schedule_name(appointment_id)

        try:
            self.client.delete_schedule(
                Name=schedule_name,
                GroupName=self.schedule_group,
            )
            logger.info("delete_reminder_schedule END - Deleted %s", schedule_name)
            return True

        except self.client.exceptions.ResourceNotFoundException:
            logger.info("delete_reminder_schedule END - Not found (already deleted)")
            return False
        except ClientError as e:
            logger.exception("delete_reminder_schedule ERROR - %s", e)
            raise
