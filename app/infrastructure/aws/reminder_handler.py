"""Lambda handler for appointment reminder events from EventBridge Scheduler."""

import asyncio
import json
import logging
from typing import Any

from app.infrastructure.aws.dynamodb.client import DynamoDBClient
from app.infrastructure.aws.dynamodb.repos import AppointmentRepository
from app.models.appointment import AppointmentStatus
from app.modules.whatsapp.client import WhatsAppClient

logger = logging.getLogger()
logger.setLevel(logging.INFO)

REMINDER_TEMPLATE_NAME = "recordatorio_cita_moto"
REMINDER_TEMPLATE_LANGUAGE = "es"


async def send_reminder(event_detail: dict[str, Any]) -> bool:
    """
    Send WhatsApp reminder message.

    Args:
        event_detail: Event payload from EventBridge Scheduler

    Returns:
        True if message sent successfully
    """
    appointment_id = event_detail["appointment_id"]
    user_id = event_detail["user_id"]
    workshop_name = event_detail["workshop_name"]
    workshop_address = event_detail["workshop_address"]
    formatted_date = event_detail["formatted_date"]
    reception_window = event_detail["reception_window"]

    logger.info(
        "send_reminder START - appointment=%s, user=%s",
        appointment_id,
        user_id,
    )

    dynamodb_client = DynamoDBClient()
    appointment_repo = AppointmentRepository(dynamodb_client)

    appointment = await appointment_repo.get_by_id(appointment_id)

    if not appointment:
        logger.warning("send_reminder END - Appointment not found: %s", appointment_id)
        return False

    if appointment.status != AppointmentStatus.CONFIRMED:
        logger.info(
            "send_reminder END - Appointment %s is %s, skipping",
            appointment_id,
            appointment.status,
        )
        return False

    components = [
        {
            "type": "body",
            "parameters": [
                {"type": "text", "text": workshop_name},
                {"type": "text", "text": workshop_address},
                {"type": "text", "text": formatted_date},
                {"type": "text", "text": reception_window},
            ],
        }
    ]

    whatsapp_client = WhatsAppClient()

    try:
        await whatsapp_client.send_template_message(
            user_id,
            REMINDER_TEMPLATE_NAME,
            REMINDER_TEMPLATE_LANGUAGE,
            components,
        )
        logger.info("send_reminder END - Message sent to %s", user_id)
        return True
    except Exception as e:
        logger.exception("send_reminder ERROR - Failed to send message: %s", e)
        raise


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """
    Lambda handler for EventBridge Scheduler reminder events.

    Event format from Scheduler (Input is passed directly):
    {
        "source": "appointbot.reminder",
        "detail-type": "AppointmentReminder",
        "detail": {
            "appointment_id": "...",
            "user_id": "...",
            "workshop_name": "...",
            "formatted_date": "...",
            "reception_window": "..."
        }
    }
    """
    logger.info("Received reminder event: %s", json.dumps(event))

    try:
        if "detail" in event:
            detail = event["detail"]
        else:
            detail = event

        success = asyncio.run(send_reminder(detail))

        return {
            "statusCode": 200 if success else 204,
            "body": json.dumps({"success": success}),
        }

    except Exception as e:
        logger.exception("Handler error: %s", e)
        return {
            "statusCode": 500,
            "body": json.dumps({"error": str(e)}),
        }
