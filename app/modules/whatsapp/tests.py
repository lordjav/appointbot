"""Unit tests for WhatsApp module."""

from app.modules.whatsapp.models import Message, MessageText, WebhookPayload


class TestWebhookModels:
    """Tests for WhatsApp webhook models."""

    def test_parse_text_message(self) -> None:
        """Test parsing a text message from webhook payload."""
        payload_data = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "id": "123456789",
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "metadata": {
                                    "display_phone_number": "15551234567",
                                    "phone_number_id": "987654321",
                                },
                                "contacts": [
                                    {
                                        "profile": {"name": "Test User"},
                                        "wa_id": "573001234567",
                                    }
                                ],
                                "messages": [
                                    {
                                        "from": "573001234567",
                                        "id": "wamid.xxx",
                                        "timestamp": "1706700000",
                                        "type": "text",
                                        "text": {"body": "Hola, quiero agendar una cita"},
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        }

        payload = WebhookPayload.model_validate(payload_data)

        assert payload.object == "whatsapp_business_account"
        assert len(payload.entry) == 1
        assert len(payload.entry[0].changes) == 1

        change = payload.entry[0].changes[0]
        assert change.field == "messages"
        assert len(change.value.messages) == 1

        message = change.value.messages[0]
        assert message.from_number == "573001234567"
        assert message.type == "text"
        assert message.text is not None
        assert message.text.body == "Hola, quiero agendar una cita"

    def test_parse_image_message(self) -> None:
        """Test parsing an image message (non-text)."""
        payload_data = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "id": "123456789",
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "messages": [
                                    {
                                        "from": "573001234567",
                                        "id": "wamid.xxx",
                                        "timestamp": "1706700000",
                                        "type": "image",
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        }

        payload = WebhookPayload.model_validate(payload_data)
        message = payload.entry[0].changes[0].value.messages[0]

        assert message.type == "image"
        assert message.text is None

    def test_parse_audio_message(self) -> None:
        """Test parsing an audio message (non-text)."""
        payload_data = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "id": "123456789",
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "messages": [
                                    {
                                        "from": "573001234567",
                                        "id": "wamid.xxx",
                                        "timestamp": "1706700000",
                                        "type": "audio",
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        }

        payload = WebhookPayload.model_validate(payload_data)
        message = payload.entry[0].changes[0].value.messages[0]

        assert message.type == "audio"
        assert message.text is None

    def test_empty_messages(self) -> None:
        """Test parsing payload with no messages (status update)."""
        payload_data = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "id": "123456789",
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "messages": [],
                            },
                        }
                    ],
                }
            ],
        }

        payload = WebhookPayload.model_validate(payload_data)
        assert len(payload.entry[0].changes[0].value.messages) == 0

    def test_message_text_model(self) -> None:
        """Test MessageText model."""
        text = MessageText(body="Hello world")
        assert text.body == "Hello world"

    def test_message_with_alias(self) -> None:
        """Test Message model uses 'from' alias correctly."""
        message = Message(
            **{
                "from": "573001234567",
                "id": "wamid.xxx",
                "timestamp": "1234567890",
                "type": "text",
                "text": {"body": "Test"},
            }
        )
        assert message.from_number == "573001234567"
