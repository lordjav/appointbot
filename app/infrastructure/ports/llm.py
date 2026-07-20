"""LLM port interface for multi-cloud abstraction."""

from abc import ABC, abstractmethod
from typing import Any


class LLMClientPort(ABC):
    """Abstract port for Large Language Model interactions with tool calling."""

    @abstractmethod
    def set_context_cache(self, context: str) -> None:
        """Set cached system context (e.g., catalogs, active workshops)."""
        pass

    @abstractmethod
    async def generate_response(
        self,
        user_message: str,
        conversation_history: list[dict[str, str]],
    ) -> tuple[str | None, list[dict[str, Any]]]:
        """
        Generate a response with potential function calls.

        Args:
            user_message: The latest user message.
            conversation_history: Previous messages in the conversation.

        Returns:
            Tuple of (response text or None, list of function calls).
        """
        pass

    @abstractmethod
    async def generate_with_function_result(
        self,
        user_message: str,
        conversation_history: list[dict[str, str]],
        function_name: str,
        function_args: dict[str, Any],
        function_result: dict[str, Any],
    ) -> tuple[str | None, list[dict[str, Any]]]:
        """
        Generate response after a function execution.

        Args:
            user_message: The original user message triggering the function.
            conversation_history: Previous messages.
            function_name: Name of the executed function.
            function_args: Arguments passed to the function.
            function_result: Result produced by the function.

        Returns:
            Tuple of (response text or None, list of function calls).
        """
        pass
