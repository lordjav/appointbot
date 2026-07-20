"""Unit tests for conversation safeguards."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from app.models.conversation import Conversation, ConversationMessage, MessageRole
from app.modules.chat.conversation_guard import (
    CONVERSATION_LIMIT_MESSAGE,
    ConversationGuard,
)


class MockConversationRepo:
    """Mock conversation repository for guard tests."""

    def __init__(self, conversation: Conversation | None) -> None:
        self.conversation = conversation

    async def get_today_conversation(self, user_id: str) -> Conversation | None:
        return self.conversation


def _settings() -> MagicMock:
    return MagicMock(
        max_user_messages_per_15min=20,
        conversation_rate_window_minutes=15,
        max_user_messages_per_day=80,
        conversation_cooldown_minutes=15,
    )


def _conversation(messages: list[ConversationMessage]) -> Conversation:
    return Conversation(user_id="user123", date="2026-06-09", messages=messages)


def _user_message(timestamp: datetime) -> ConversationMessage:
    return ConversationMessage(role=MessageRole.USER, content="hi", timestamp=timestamp)


def _assistant_message(content: str, timestamp: datetime) -> ConversationMessage:
    return ConversationMessage(role=MessageRole.ASSISTANT, content=content, timestamp=timestamp)


@pytest.mark.asyncio
async def test_guard_allows_user_below_limits() -> None:
    now = datetime.now(UTC)
    messages = [_user_message(now - timedelta(minutes=1)) for _ in range(19)]
    repo = MockConversationRepo(_conversation(messages))

    with patch("app.modules.chat.conversation_guard.get_settings", return_value=_settings()):
        guard = ConversationGuard(repo)  # type: ignore[arg-type]
        result = await guard.check("user123")

    assert result.allowed is True
    assert result.reason is None


@pytest.mark.asyncio
async def test_guard_blocks_at_20_user_messages_in_15_minutes() -> None:
    now = datetime.now(UTC)
    messages = [_user_message(now - timedelta(minutes=1)) for _ in range(20)]
    repo = MockConversationRepo(_conversation(messages))

    with patch("app.modules.chat.conversation_guard.get_settings", return_value=_settings()):
        guard = ConversationGuard(repo)  # type: ignore[arg-type]
        result = await guard.check("user123")

    assert result.allowed is False
    assert result.reason == "rate_limit"
    assert result.should_send_notice is True


@pytest.mark.asyncio
async def test_guard_blocks_at_80_user_messages_per_day() -> None:
    now = datetime.now(UTC)
    messages = [_user_message(now - timedelta(hours=1)) for _ in range(80)]
    repo = MockConversationRepo(_conversation(messages))

    with patch("app.modules.chat.conversation_guard.get_settings", return_value=_settings()):
        guard = ConversationGuard(repo)  # type: ignore[arg-type]
        result = await guard.check("user123")

    assert result.allowed is False
    assert result.reason == "daily_limit"
    assert result.should_send_notice is True


@pytest.mark.asyncio
async def test_guard_suppresses_notice_during_cooldown() -> None:
    now = datetime.now(UTC)
    messages = [_user_message(now - timedelta(minutes=1)) for _ in range(20)]
    messages.append(_assistant_message(CONVERSATION_LIMIT_MESSAGE, now - timedelta(minutes=2)))
    repo = MockConversationRepo(_conversation(messages))

    with patch("app.modules.chat.conversation_guard.get_settings", return_value=_settings()):
        guard = ConversationGuard(repo)  # type: ignore[arg-type]
        result = await guard.check("user123")

    assert result.allowed is False
    assert result.reason == "cooldown"
    assert result.should_send_notice is False
