"""Conversation safeguards to prevent runaway bot interactions."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.config import get_settings
from app.infrastructure.ports.database import ConversationRepositoryPort
from app.models.conversation import Conversation, MessageRole

logger = logging.getLogger(__name__)

CONVERSATION_LIMIT_MESSAGE = (
    "Por seguridad, voy a pausar esta conversación por unos minutos. "
    "Si necesitas continuar, intenta de nuevo más tarde."
)


@dataclass(frozen=True)
class ConversationGuardResult:
    """Result of a conversation safeguard check."""

    allowed: bool
    reason: str | None = None
    should_send_notice: bool = False


class ConversationGuard:
    """Prevents excessive user interaction within configured time windows."""

    def __init__(self, conversation_repo: ConversationRepositoryPort) -> None:
        """Initialize conversation guard from application settings."""
        settings = get_settings()
        self.repo = conversation_repo
        self.max_messages_per_window = settings.max_user_messages_per_15min
        self.window_minutes = settings.conversation_rate_window_minutes
        self.max_messages_per_day = settings.max_user_messages_per_day
        self.cooldown_minutes = settings.conversation_cooldown_minutes

    async def check(self, user_id: str) -> ConversationGuardResult:
        """Check whether a user is allowed to continue the conversation."""
        conversation = await self.repo.get_today_conversation(user_id)
        if not conversation:
            return ConversationGuardResult(allowed=True)

        now = datetime.now(UTC)

        if self._has_recent_limit_notice(conversation, now):
            return self._blocked(conversation, now, "cooldown")

        user_messages = [msg for msg in conversation.messages if msg.role == MessageRole.USER]
        daily_count = len(user_messages)

        window_start = now - timedelta(minutes=self.window_minutes)
        window_count = sum(
            1 for msg in user_messages if self._as_utc(msg.timestamp) >= window_start
        )

        if daily_count >= self.max_messages_per_day:
            return self._blocked(conversation, now, "daily_limit")

        if window_count >= self.max_messages_per_window:
            return self._blocked(conversation, now, "rate_limit")

        return ConversationGuardResult(allowed=True)

    def _blocked(
        self,
        conversation: Conversation,
        now: datetime,
        reason: str,
    ) -> ConversationGuardResult:
        should_send_notice = not self._has_recent_limit_notice(conversation, now)
        logger.warning(
            "Conversation guard blocked user=%s reason=%s should_send_notice=%s",
            conversation.user_id,
            reason,
            should_send_notice,
        )
        return ConversationGuardResult(
            allowed=False,
            reason=reason,
            should_send_notice=should_send_notice,
        )

    def _has_recent_limit_notice(self, conversation: Conversation, now: datetime) -> bool:
        cooldown_start = now - timedelta(minutes=self.cooldown_minutes)

        return any(
            msg.role == MessageRole.ASSISTANT
            and msg.content == CONVERSATION_LIMIT_MESSAGE
            and self._as_utc(msg.timestamp) >= cooldown_start
            for msg in conversation.messages
        )

    def _as_utc(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
