"""Memory manager for 24h conversation window."""

import logging
from datetime import datetime

from app.config import get_settings
from app.infrastructure.ports.database import ConversationRepositoryPort
from app.utils.timezone import is_within_24h

logger = logging.getLogger(__name__)


class MemoryManager:
    """
    Manages conversation memory with 24h window.

    Key behaviors:
    - If last message is older than 24 hours, start a fresh session
    - If within 24h, load up to max_messages as context
    - Messages are stored in daily partitions
    """

    def __init__(self, conversation_repo: ConversationRepositoryPort) -> None:
        """
        Initialize memory manager.

        Args:
            conversation_repo: Repository for conversation persistence
        """
        self.repo = conversation_repo
        settings = get_settings()
        self.max_messages = settings.max_context_messages
        self.window_hours = settings.memory_window_hours

    async def get_context(self, user_id: str) -> list[dict[str, str]]:
        """
        Get conversation context for a user.

        Implements the 24h window logic:
        - If last message is older than 24h, return empty list (fresh session)
        - Otherwise, return up to max_messages recent messages

        Args:
            user_id: User ID (phone number)

        Returns:
            List of message dictionaries for AI context
        """
        messages = await self.repo.get_context_messages(user_id, self.max_messages)

        if not messages:
            logger.info("Starting fresh session for user %s (no recent messages)", user_id)
            return []

        # Check if we should start fresh (last message > 24h)
        last_timestamp = messages[-1].timestamp
        if not is_within_24h(last_timestamp):
            logger.info(
                "Starting fresh session for user %s (last message older than 24h)",
                user_id,
            )
            return []

        # Convert to context format
        context = [{"role": msg.role.value, "content": msg.content} for msg in messages]

        logger.debug("Loaded %d context messages for user %s", len(context), user_id)
        return context

    async def add_user_message(self, user_id: str, content: str) -> None:
        """
        Add a user message to conversation history.

        Args:
            user_id: User ID (phone number)
            content: Message content
        """
        await self.repo.add_user_message(user_id, content)

    async def add_assistant_message(self, user_id: str, content: str) -> None:
        """
        Add an assistant message to conversation history.

        Args:
            user_id: User ID (phone number)
            content: Message content
        """
        await self.repo.add_assistant_message(user_id, content)

    async def should_start_fresh(self, user_id: str) -> bool:
        """
        Check if user should start a fresh session.

        Args:
            user_id: User ID (phone number)

        Returns:
            True if session should be fresh (no recent context)
        """
        context = await self.get_context(user_id)
        return len(context) == 0

    async def get_last_message_time(self, user_id: str) -> datetime | None:
        """
        Get timestamp of user's last message.

        Args:
            user_id: User ID (phone number)

        Returns:
            Timestamp of last message or None
        """
        conversation = await self.repo.get_today_conversation(user_id)
        if conversation:
            return conversation.last_message_timestamp
        return None

    async def clear_session(self, user_id: str) -> None:
        """
        Clear user's current session.

        Args:
            user_id: User ID (phone number)
        """
        await self.repo.clear_user_history(user_id)
        logger.info("Cleared session for user %s", user_id)
