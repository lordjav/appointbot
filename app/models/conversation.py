"""Conversation models for chat memory management."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class MessageRole(StrEnum):
    """Message role in conversation."""

    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class ConversationMessage(BaseModel):
    """Single message in a conversation."""

    role: MessageRole = Field(..., description="Message role (user/assistant/system)")
    content: str = Field(..., description="Message content")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(UTC), description="Message timestamp"
    )

    def to_dict(self) -> dict[str, Any]:
        """Convert to Firestore-compatible dictionary."""
        return {
            "role": self.role.value,
            "content": self.content,
            "timestamp": self.timestamp.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ConversationMessage":
        """Create from Firestore dictionary."""
        if isinstance(data.get("role"), str):
            data["role"] = MessageRole(data["role"])
        if isinstance(data.get("timestamp"), str):
            data["timestamp"] = datetime.fromisoformat(data["timestamp"])
        return cls.model_validate(data)


class Conversation(BaseModel):
    """Daily conversation container for a user."""

    user_id: str = Field(..., description="WhatsApp user ID (phone number)")
    date: str = Field(..., description="Conversation date (YYYY-MM-DD)")
    messages: list[ConversationMessage] = Field(
        default_factory=list, description="Messages in this conversation"
    )

    def to_dict(self) -> dict[str, Any]:
        """Convert to Firestore-compatible dictionary."""
        return {
            "user_id": self.user_id,
            "date": self.date,
            "messages": [msg.to_dict() for msg in self.messages],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Conversation":
        """Create from Firestore dictionary."""
        messages = [ConversationMessage.from_dict(msg) for msg in data.get("messages", [])]
        return cls(
            user_id=data["user_id"],
            date=data["date"],
            messages=messages,
        )

    def add_message(self, role: MessageRole, content: str) -> ConversationMessage:
        """Add a new message to the conversation."""
        message = ConversationMessage(role=role, content=content)
        self.messages.append(message)
        return message

    @property
    def last_message_timestamp(self) -> datetime | None:
        """Get timestamp of the last message."""
        if not self.messages:
            return None
        return self.messages[-1].timestamp

    def get_recent_messages(self, count: int = 10) -> list[ConversationMessage]:
        """Get the most recent messages."""
        return self.messages[-count:] if len(self.messages) > count else self.messages
