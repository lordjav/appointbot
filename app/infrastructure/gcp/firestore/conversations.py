"""Conversation repository for chat memory with 24h window."""

import logging

from app.infrastructure.gcp.firestore.client import FirestoreClient
from app.infrastructure.ports.database import ConversationRepositoryPort
from app.models.conversation import Conversation, ConversationMessage, MessageRole
from app.utils.timezone import bogota_now, is_within_24h, today_bogota

logger = logging.getLogger(__name__)

COLLECTION_NAME = "conversations"


class ConversationRepository(ConversationRepositoryPort):
    """Repository for conversation persistence with 24h memory window."""

    def __init__(self, client: FirestoreClient) -> None:
        """Initialize repository with Firestore client."""
        self.client = client

    def _get_doc_path(self, user_id: str, date: str) -> tuple[str, str]:
        """
        Get document path for a user's daily conversation.

        Args:
            user_id: User ID (phone number)
            date: Date string (YYYY-MM-DD)

        Returns:
            Tuple of (collection name, document ID)
        """
        # Structure: conversations/{user_id}_{date}
        # Using flat collection with composite doc_id for simplicity
        doc_id = f"{user_id}_{date}"
        return COLLECTION_NAME, doc_id

    async def get_today_conversation(self, user_id: str) -> Conversation | None:
        """
        Get today's conversation for a user.

        Args:
            user_id: User ID (phone number)

        Returns:
            Today's conversation or None if not exists
        """
        date = today_bogota()
        collection, doc_id = self._get_doc_path(user_id, date)
        data = await self.client.get_document(collection, doc_id)
        if data:
            return Conversation.from_dict(data)
        return None

    async def get_or_create_today_conversation(self, user_id: str) -> Conversation:
        """
        Get today's conversation or create a new one.

        Args:
            user_id: User ID (phone number)

        Returns:
            Today's conversation
        """
        conversation = await self.get_today_conversation(user_id)
        if conversation:
            return conversation

        # Create new conversation for today
        date = today_bogota()
        conversation = Conversation(user_id=user_id, date=date, messages=[])
        await self._save_conversation(conversation)
        return conversation

    async def get_context_messages(
        self,
        user_id: str,
        max_messages: int = 10,
    ) -> list[ConversationMessage]:
        """
        Get recent context messages respecting 24h window.

        This implements the 24h memory window:
        - If last message is older than 24h, return empty (start fresh)
        - Otherwise, return up to max_messages recent messages

        Args:
            user_id: User ID (phone number)
            max_messages: Maximum messages to return

        Returns:
            List of recent messages or empty if outside 24h window
        """
        conversation = await self.get_today_conversation(user_id)
        if not conversation or not conversation.messages:
            # Check yesterday's conversation for continuity
            yesterday = await self._get_yesterday_conversation(user_id)
            if yesterday and yesterday.messages:
                last_msg_time = yesterday.last_message_timestamp
                if last_msg_time and is_within_24h(last_msg_time):
                    # Combine yesterday's and today's messages
                    all_messages = yesterday.messages + (
                        conversation.messages if conversation else []
                    )
                    return all_messages[-max_messages:]
            return []

        # Check if last message is within 24h window
        last_msg_time = conversation.last_message_timestamp
        if last_msg_time and not is_within_24h(last_msg_time):
            logger.info("Last message for user %s is older than 24h, starting fresh", user_id)
            return []

        return conversation.get_recent_messages(max_messages)

    async def add_message(
        self,
        user_id: str,
        role: MessageRole,
        content: str,
    ) -> ConversationMessage:
        """
        Add a message to today's conversation.

        Args:
            user_id: User ID (phone number)
            role: Message role (user/assistant)
            content: Message content

        Returns:
            Added message
        """
        conversation = await self.get_or_create_today_conversation(user_id)
        message = conversation.add_message(role, content)
        await self._save_conversation(conversation)
        logger.debug("Added %s message for user %s", role.value, user_id)
        return message

    async def add_user_message(self, user_id: str, content: str) -> ConversationMessage:
        """Add a user message to conversation."""
        return await self.add_message(user_id, MessageRole.USER, content)

    async def add_assistant_message(self, user_id: str, content: str) -> ConversationMessage:
        """Add an assistant message to conversation."""
        return await self.add_message(user_id, MessageRole.ASSISTANT, content)

    async def _save_conversation(self, conversation: Conversation) -> None:
        """Save conversation to Firestore."""
        collection, doc_id = self._get_doc_path(conversation.user_id, conversation.date)
        await self.client.set_document(collection, doc_id, conversation.to_dict())

    async def _get_yesterday_conversation(self, user_id: str) -> Conversation | None:
        """Get yesterday's conversation for continuity check."""
        from datetime import timedelta

        now = bogota_now()
        yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        collection, doc_id = self._get_doc_path(user_id, yesterday)
        data = await self.client.get_document(collection, doc_id)
        if data:
            return Conversation.from_dict(data)
        return None

    async def clear_user_history(self, user_id: str) -> None:
        """
        Clear all conversation history for a user.

        Note: Use with caution - this deletes all history.

        Args:
            user_id: User ID (phone number)
        """
        # Delete today's conversation using the correct path
        date = today_bogota()
        collection, doc_id = self._get_doc_path(user_id, date)
        await self.client.delete_document(collection, doc_id)
        logger.info("Cleared conversation history for user %s", user_id)
