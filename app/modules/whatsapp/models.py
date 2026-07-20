"""Pydantic models for WhatsApp webhook payloads."""

from pydantic import BaseModel, Field


class MessageText(BaseModel):
    """WhatsApp text message content."""

    body: str = Field(..., description="Message text content")


class Message(BaseModel):
    """WhatsApp incoming message."""

    from_number: str = Field(..., alias="from", description="Sender phone number")
    id: str = Field(..., description="Message ID")
    timestamp: str = Field(..., description="Message timestamp")
    type: str = Field(..., description="Message type (text, image, audio, etc.)")
    text: MessageText | None = Field(default=None, description="Text content if type is text")

    model_config = {"populate_by_name": True}


class Contact(BaseModel):
    """WhatsApp contact information."""

    profile: dict = Field(default_factory=dict)
    wa_id: str = Field(..., description="WhatsApp ID")


class Metadata(BaseModel):
    """Webhook metadata."""

    display_phone_number: str = Field(..., description="Business phone number")
    phone_number_id: str = Field(..., description="Phone number ID")


class WebhookValue(BaseModel):
    """Webhook change value containing messages."""

    messaging_product: str = Field(default="whatsapp")
    metadata: Metadata | None = None
    contacts: list[Contact] = Field(default_factory=list)
    messages: list[Message] = Field(default_factory=list)


class WebhookChange(BaseModel):
    """Single change in webhook payload."""

    field: str = Field(..., description="Changed field name")
    value: WebhookValue = Field(..., description="Change value")


class WebhookEntry(BaseModel):
    """Webhook entry for a business account."""

    id: str = Field(..., description="Business account ID")
    changes: list[WebhookChange] = Field(default_factory=list)


class WebhookPayload(BaseModel):
    """Complete WhatsApp webhook payload."""

    object: str = Field(..., description="Object type (whatsapp_business_account)")
    entry: list[WebhookEntry] = Field(default_factory=list)


class SendMessageRequest(BaseModel):
    """Request body for sending WhatsApp message."""

    messaging_product: str = Field(default="whatsapp")
    recipient_type: str = Field(default="individual")
    to: str = Field(..., description="Recipient phone number")
    type: str = Field(default="text")
    text: dict = Field(..., description="Text message content")


class SendMessageResponse(BaseModel):
    """Response from WhatsApp send message API."""

    messaging_product: str
    contacts: list[dict] = Field(default_factory=list)
    messages: list[dict] = Field(default_factory=list)
