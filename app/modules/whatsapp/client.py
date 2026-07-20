"""WhatsApp Business API client with retry logic."""

import logging
from typing import Any

import httpx

from app.config import get_settings
from app.utils.retry import retry_on_failure

logger = logging.getLogger(__name__)


class WhatsAppAPIError(Exception):
    """Custom exception for WhatsApp API errors."""


class WhatsAppClient:
    """WhatsApp Business API client with retry logic."""

    def __init__(self) -> None:
        """Initialize WhatsApp client."""
        try:
            settings = get_settings()
            self.token = settings.meta_whatsapp_token
            self.phone_number_id = settings.meta_phone_number_id
            self.api_base = settings.meta_whatsapp_api_base.rstrip("/")
            self._client: httpx.AsyncClient | None = None

            if self.token:
                logger.info("init START - Initializing WhatsApp client")
            else:
                logger.warning("init START - Missing WhatsApp token")

            logger.info(
                "init END - Client initialized, phone_number_id=%s",
                self.phone_number_id[:10] + "..." if self.phone_number_id else "NONE",
            )
        except Exception as e:
            logger.exception("init ERROR - %s", e)
            raise

    def _is_client_stale(self) -> bool:
        """Check if the existing HTTP client is bound to a closed event loop."""
        if self._client is None:
            return True
        if self._client.is_closed:
            return True
        # Detect if the event loop the client was created on has been closed
        # (happens in Lambda warm starts with asyncio.run())
        try:
            import asyncio

            loop = asyncio.get_event_loop()
            if loop.is_closed():
                return True
        except RuntimeError:
            # No current event loop — client will need to be recreated
            return True
        return False

    @property
    def client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._is_client_stale():
            logger.debug("client Creating new HTTP client")
            self._client = httpx.AsyncClient(
                base_url=self.api_base,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Content-Type": "application/json",
                },
                timeout=30.0,
            )
        return self._client

    async def close(self) -> None:
        """Close HTTP client."""
        logger.info("close START")
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            logger.info("close END - Client closed")
        else:
            logger.info("close END - No client to close")

    @retry_on_failure(max_attempts=3, min_wait=1.0, max_wait=10.0)
    async def send_text_message(self, to: str, text: str) -> dict[str, Any]:
        """
        Send a text message via WhatsApp.

        Args:
            to: Recipient phone number
            text: Message text

        Returns:
            API response data
        """
        logger.info(
            "[WhatsAppClient.send_text_message] START - to=%s, text=%s",
            to,
            text,
        )
        try:
            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "text",
                "text": {"preview_url": False, "body": text},
            }

            response = await self.client.post(
                f"/{self.phone_number_id}/messages",
                json=payload,
            )

            if response.status_code >= 500:
                logger.error(
                    "send_text_message ERROR - Server error status=%d",
                    response.status_code,
                )
                # Let retry decorator handle it
                response.raise_for_status()

            if response.status_code >= 400:
                logger.error(
                    "send_text_message ERROR - Client error status=%d, response=%s",
                    response.status_code,
                    response.text,
                )
                msg = f"WhatsApp API error: {response.status_code}"
                raise WhatsAppAPIError(msg)

            data = response.json()
            message_id = data.get("messages", [{}])[0].get("id")
            logger.info(
                "send_text_message END - Message sent, message_id=%s",
                message_id,
            )
            return data

        except WhatsAppAPIError:
            raise
        except Exception as e:
            logger.exception("send_text_message ERROR - %s", e)
            raise

    @retry_on_failure(max_attempts=3, min_wait=1.0, max_wait=10.0)
    async def send_template_message(
        self,
        to: str,
        template_name: str,
        language_code: str = "es",
        components: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Send a template message via WhatsApp.

        Args:
            to: Recipient phone number
            template_name: Template name
            language_code: Template language code
            components: Template components (variables)

        Returns:
            API response data
        """
        logger.info(
            "[WhatsAppClient.send_template_message] START - to=%s, template=%s",
            to,
            template_name,
        )
        try:
            payload: dict[str, Any] = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "template",
                "template": {
                    "name": template_name,
                    "language": {"code": language_code},
                },
            }

            if components:
                payload["template"]["components"] = components

            response = await self.client.post(
                f"/{self.phone_number_id}/messages",
                json=payload,
            )

            if response.status_code >= 500:
                logger.error(
                    "send_template_message ERROR - Server error status=%d",
                    response.status_code,
                )
                response.raise_for_status()

            if response.status_code >= 400:
                logger.error(
                    "send_template_message ERROR - Client error status=%d, response=%s",
                    response.status_code,
                    response.text,
                )
                msg = f"WhatsApp API error: {response.status_code}"
                raise WhatsAppAPIError(msg)

            logger.info("send_template_message END - Template sent")
            return response.json()

        except WhatsAppAPIError:
            raise
        except Exception as e:
            logger.exception("send_template_message ERROR - %s", e)
            raise

    async def mark_as_read(self, message_id: str) -> bool:
        """
        Mark a message as read.

        Args:
            message_id: Message ID to mark as read

        Returns:
            True if successful
        """
        logger.info("mark_as_read START - message_id=%s", message_id)
        try:
            payload = {
                "messaging_product": "whatsapp",
                "status": "read",
                "message_id": message_id,
            }

            response = await self.client.post(
                f"/{self.phone_number_id}/messages",
                json=payload,
            )

            success = response.status_code == 200
            logger.info(
                "mark_as_read END - success=%s, status=%d",
                success,
                response.status_code,
            )
            return success

        except Exception as e:
            logger.exception("mark_as_read ERROR - %s", e)
            return False

    async def send_non_text_error_message(self, to: str) -> dict[str, Any]:
        """
        Send friendly error message for non-text content.

        Args:
            to: Recipient phone number

        Returns:
            API response data
        """
        logger.info("send_non_text_error_message START - to=%s", to)
        message = (
            "¡Hola! 👋 Por el momento solo puedo procesar mensajes de texto. "
            "Por favor, escríbeme tu consulta en texto y con gusto te ayudo. 📝"
        )
        result = await self.send_text_message(to, message)
        logger.info("send_non_text_error_message END")
        return result
