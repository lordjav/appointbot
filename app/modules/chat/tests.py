"""Unit tests for chat module."""

import sys
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from app.models.conversation import ConversationMessage, MessageRole
from app.modules.chat.memory import MemoryManager

sys.modules["vertexai"] = MagicMock()
sys.modules["vertexai.generative_models"] = MagicMock()

from app.infrastructure.gcp.vertex_client import VertexAIClient  # noqa: E402


class MockConversationRepo:
    """Mock conversation repository."""

    def __init__(self) -> None:
        self.messages: list[dict] = []

    async def get_context_messages(
        self, user_id: str, max_messages: int
    ) -> list[ConversationMessage]:
        # Return all stored messages
        return [
            ConversationMessage(
                role=MessageRole(m["role"]),
                content=m["content"],
                timestamp=m.get("timestamp", datetime.now(UTC)),
            )
            for m in self.messages[-max_messages:]
        ]

    async def add_user_message(self, user_id: str, content: str) -> None:
        self.messages.append(
            {
                "role": "user",
                "content": content,
                "timestamp": datetime.now(UTC),
            }
        )

    async def add_assistant_message(self, user_id: str, content: str) -> None:
        self.messages.append(
            {
                "role": "assistant",
                "content": content,
                "timestamp": datetime.now(UTC),
            }
        )

    async def get_today_conversation(self, user_id: str) -> MagicMock | None:
        if not self.messages:
            return None
        mock = MagicMock()
        mock.last_message_timestamp = self.messages[-1].get("timestamp")
        return mock

    async def clear_user_history(self, user_id: str) -> None:
        self.messages.clear()


@pytest.fixture
def mock_repo() -> MockConversationRepo:
    return MockConversationRepo()


class TestMemoryManager:
    """Tests for MemoryManager."""

    @pytest.mark.asyncio
    async def test_get_context_returns_empty_for_new_user(
        self, mock_repo: MockConversationRepo
    ) -> None:
        """Test that new users get empty context."""
        with patch("app.modules.chat.memory.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                max_context_messages=10,
                memory_window_hours=24,
            )
            manager = MemoryManager(mock_repo)  # type: ignore

            context = await manager.get_context("+573001234567")
            assert context == []

    @pytest.mark.asyncio
    async def test_get_context_returns_recent_messages(
        self, mock_repo: MockConversationRepo
    ) -> None:
        """Test that recent messages are returned."""
        with patch("app.modules.chat.memory.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                max_context_messages=10,
                memory_window_hours=24,
            )
            manager = MemoryManager(mock_repo)  # type: ignore

            # Add messages
            mock_repo.messages = [
                {"role": "user", "content": "Hello", "timestamp": datetime.now(UTC)},
                {"role": "assistant", "content": "Hi!", "timestamp": datetime.now(UTC)},
            ]

            context = await manager.get_context("+573001234567")
            assert len(context) == 2
            assert context[0]["content"] == "Hello"
            assert context[1]["content"] == "Hi!"

    @pytest.mark.asyncio
    async def test_add_messages(self, mock_repo: MockConversationRepo) -> None:
        """Test adding user and assistant messages."""
        with patch("app.modules.chat.memory.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                max_context_messages=10,
                memory_window_hours=24,
            )
            manager = MemoryManager(mock_repo)  # type: ignore

            await manager.add_user_message("+573001234567", "Hello")
            await manager.add_assistant_message("+573001234567", "Hi there!")

            assert len(mock_repo.messages) == 2
            assert mock_repo.messages[0]["role"] == "user"
            assert mock_repo.messages[1]["role"] == "assistant"

    @pytest.mark.asyncio
    async def test_clear_session(self, mock_repo: MockConversationRepo) -> None:
        """Test clearing user session."""
        with patch("app.modules.chat.memory.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                max_context_messages=10,
                memory_window_hours=24,
            )
            manager = MemoryManager(mock_repo)  # type: ignore

            mock_repo.messages = [
                {"role": "user", "content": "Hello", "timestamp": datetime.now(UTC)},
            ]

            await manager.clear_session("+573001234567")
            assert len(mock_repo.messages) == 0


class TestVertexAIClient:
    """Tests for VertexAIClient."""

    def test_set_context_cache(self) -> None:
        """Test setting context cache."""
        with patch("app.infrastructure.gcp.vertex_client.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                gcp_project_id="test-project",
                gcp_region="us-central1",
            )
            client = VertexAIClient()
            client.set_context_cache("Test service catalog")

            assert client._cached_context == "Test service catalog"

    def test_build_contents_with_history(self) -> None:
        """Test building contents with conversation history."""
        with patch("app.infrastructure.gcp.vertex_client.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                gcp_project_id="test-project",
                gcp_region="us-central1",
            )
            client = VertexAIClient()

            history = [
                {"role": "user", "content": "Hello"},
                {"role": "assistant", "content": "Hi!"},
            ]

            contents = client._build_contents("How are you?", history)

            # Should have history + current message
            assert len(contents) == 3

    def test_build_contents_with_cached_context(self) -> None:
        """Test building contents with cached context."""
        with patch("app.infrastructure.gcp.vertex_client.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                gcp_project_id="test-project",
                gcp_region="us-central1",
            )
            client = VertexAIClient()
            client.set_context_cache("Service catalog info")

            contents = client._build_contents("Hello", [])

            # Should have context (current message with prepended full context)
            assert len(contents) == 1
