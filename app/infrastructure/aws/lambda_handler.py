"""AWS Lambda handler for WhatsApp Webhooks."""

import asyncio
import hashlib
import hmac
import json
import logging
from typing import Any

from app.config import get_settings
from app.infrastructure.aws.dynamodb.client import DynamoDBClient
from app.infrastructure.aws.dynamodb.repos import MessageIdempotencyRepository
from app.modules.chat.service import ChatService

# Configure logging for CloudWatch
logger = logging.getLogger()
logger.setLevel(logging.INFO)

settings = get_settings()

# Initialize idempotency repository
dynamodb_client = DynamoDBClient()
idempotency_repo = MessageIdempotencyRepository(dynamodb_client)


def verify_signature(payload: str, signature_header: str) -> bool:
    """Verify the request signature from Meta."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False

    # Extract the actual signature hash
    signature = signature_header.split("sha256=")[1]

    # Calculate expected signature
    secret = settings.meta_app_secret.encode("utf-8")
    expected_hash = hmac.new(secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()

    return hmac.compare_digest(expected_hash, signature)


def process_webhook_event(body: dict[str, Any]) -> None:
    """Extract messages from webhook and process them asynchronously with idempotency."""
    # WhatsApp webhook payload structure
    for entry in body.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})

            # Skip status updates (delivered, read, etc.) - only process new messages
            if "statuses" in value:
                logger.info("Skipping status update event")
                continue

            messages = value.get("messages", [])

            for message in messages:
                phone_number_id = value.get("metadata", {}).get("phone_number_id")

                # Verify message is for our bot
                if phone_number_id != settings.meta_phone_number_id:
                    continue

                user_id = message.get("from")
                message_id = message.get("id")

                if not user_id or not message_id:
                    logger.warning("Missing user_id or message_id in webhook")
                    continue

                # Check if message was already processed (idempotency)
                if idempotency_repo.is_message_processed(message_id):
                    logger.info("Message %s already processed, skipping", message_id)
                    continue

                # Mark message as processed before processing to prevent race conditions
                idempotency_repo.mark_message_processed(message_id, user_id)

                if "text" in message:
                    text = message["text"]["body"]
                    logger.info("Processing text message %s from %s", message_id, user_id)

                    # Reset singleton to avoid stale event loop references
                    # (asyncio.run() creates & closes a new loop each time)
                    ChatService._instance = None
                    asyncio.run(ChatService.process_message(user_id, text))
                else:
                    logger.warning("Received non-text message %s from %s", message_id, user_id)
                    ChatService._instance = None
                    asyncio.run(ChatService.send_non_text_error(user_id))


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Lambda Function URL entry point."""
    logger.info("Received event: %s", json.dumps(event))

    request_context = event.get("requestContext", {})
    http_ctx = request_context.get("http", {})
    method = http_ctx.get("method", "")

    # Validation GET request from Meta
    if method == "GET":
        query_params = event.get("queryStringParameters", {})
        hub_mode = query_params.get("hub.mode")
        hub_challenge = query_params.get("hub.challenge")
        hub_verify_token = query_params.get("hub.verify_token")

        if hub_mode == "subscribe" and hub_verify_token == settings.meta_verify_token:
            logger.info("Webhook verified successfully")
            return {"statusCode": 200, "body": hub_challenge}

        logger.warning("Webhook verification failed")
        return {"statusCode": 403, "body": "Verification failed"}

    # Incoming webhook POST from Meta
    if method == "POST":
        headers = event.get("headers", {})
        # Note: Function URL headers are lowercase
        signature = headers.get("x-hub-signature-256", "")
        body_str = event.get("body", "")

        if event.get("isBase64Encoded", False):
            import base64

            body_str = base64.b64decode(body_str).decode("utf-8")

        if not verify_signature(body_str, signature):
            logger.warning("Invalid signature")
            return {"statusCode": 401, "body": "Invalid signature"}

        try:
            body_json = json.loads(body_str)
            logger.info("Webhook payload: %s", json.dumps(body_json))
            process_webhook_event(body_json)

            return {"statusCode": 200, "body": "EVENT_RECEIVED"}
        except json.JSONDecodeError:
            logger.error("Invalid JSON payload")
            return {"statusCode": 400, "body": "Invalid JSON"}
        except Exception as e:
            logger.exception("Error processing webhook: %s", e)
            return {"statusCode": 500, "body": "Internal Server Error"}

    # Unsupported method
    return {"statusCode": 405, "body": "Method Not Allowed"}
