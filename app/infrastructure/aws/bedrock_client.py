"""AWS Bedrock client using Strands Agents SDK."""

import asyncio
import logging
from pathlib import Path
from typing import Any

from strands import Agent
from strands.models import BedrockModel, CacheConfig

from app.infrastructure.aws.strands_tools import (
    book_appointment,
    cancel_appointment,
    configure_tools,
    get_available_days,
    get_services,
    get_tool_calls,
    get_user_appointments,
    get_workshops,
    update_appointment,
)
from app.infrastructure.ports.llm import LLMClientPort
from app.utils.timezone import bogota_now, get_day_of_week

logger = logging.getLogger(__name__)

# All Strands tools to register with the Agent
STRANDS_TOOLS = [
    get_workshops,
    get_services,
    get_available_days,
    book_appointment,
    get_user_appointments,
    cancel_appointment,
    update_appointment,
]


def load_system_prompt() -> str:
    """Load system prompt from markdown file."""
    prompt_path = Path(__file__).parent.parent.parent / "modules" / "chat" / "system_prompt.md"
    return prompt_path.read_text(encoding="utf-8")


def _null_callback(**kwargs: Any) -> None:
    """Null callback handler — suppresses print output in Lambda."""
    pass


# Patterns that indicate the model claims to have performed an action
_BOOKING_CONFIRMED_PATTERNS = [
    "cita ha sido agendada",
    "cita ha sido confirmada",
    "cita fue agendada",
    "cita fue confirmada",
    "agendada exitosamente",
    "confirmada exitosamente",
    "tu cita está confirmada",
    "he agendado tu cita",
    "ID de cita:",
]

_CANCELLATION_CONFIRMED_PATTERNS = [
    "cita ha sido cancelada",
    "cita fue cancelada",
    "cancelada exitosamente",
    "he cancelado tu cita",
    "tu cita está cancelada",
]

_UPDATE_CONFIRMED_PATTERNS = [
    # reagendar
    "cita ha sido reagendada",
    "cita fue reagendada",
    "reagendada exitosamente",
    "he reagendado tu cita",
    # modificar
    "cita ha sido modificada",
    "cita fue modificada",
    "modificada exitosamente",
    "he modificado tu cita",
    # reprogramar
    "cita ha sido reprogramada",
    "cita fue reprogramada",
    "reprogramada exitosamente",
    "he reprogramado tu cita",
    "tu cita está reprogramada",
    # mover/cambiar (also used in prompt)
    "cita ha sido movida",
    "cita fue movida",
    "he movido tu cita",
    "cita ha sido cambiada",
    "cita fue cambiada",
    "he cambiado tu cita",
    # actualizar (common variant)
    "cita ha sido actualizada",
    "cita fue actualizada",
    "actualizada exitosamente",
]


def _response_claims_action(response: str, patterns: list[str]) -> bool:
    """Check if the response text claims to have performed an action."""
    response_lower = response.lower()
    return any(pattern.lower() in response_lower for pattern in patterns)


class BedrockClient(LLMClientPort):
    """Bedrock LLM client implementation using Strands SDK."""

    def __init__(self) -> None:
        """Initialize Bedrock client."""
        logger.info("init START - Initializing Bedrock client")

        # Build LLM for Claude Haiku 4.5 using Strands
        # Note: Claude 4.x models require inference profiles, not direct model IDs
        self.model = BedrockModel(
            model_id="us.anthropic.claude-haiku-4-5-20251001-v1:0",
            temperature=0.4,
            cache_config=CacheConfig(strategy="auto"),
            cache_tools="default",
        )

        # Load system prompt
        self._base_system_prompt = load_system_prompt()
        self._context_cache = ""

        # Reference to function executor (set by ChatService)
        self._executor: Any = None

        logger.info("init END - Bedrock client initialized")

    def set_executor(self, executor: Any) -> None:
        """Set the function executor reference for tool calls."""
        self._executor = executor

    def set_context_cache(self, context: str) -> None:
        """Set cached system context."""
        self._context_cache = context

    def _get_time_context(self) -> str:
        """Get current time context string."""
        now = bogota_now()
        day_name = get_day_of_week(now)
        date_str = now.strftime("%Y-%m-%d")
        time_str = now.strftime("%H:%M")

        return (
            f"DATOS DE TIEMPO REAL (CONFÍA EN ESTO):\n"
            f"- HOY ES: {day_name.upper()}, {date_str}\n"
            f"- HORA ACTUAL: {time_str}\n"
            f"- ZONA HORARIA: America/Bogota (UTC-5)\n"
        )

    def _get_full_system_prompt(self) -> str:
        """Combine base system prompt, cached context, and time context."""
        parts = [self._base_system_prompt]

        if self._context_cache:
            parts.append(f"\n[CONTEXTO DEL SISTEMA]\n{self._context_cache}")

        parts.append(f"\n{self._get_time_context()}")

        return "\n".join(parts)

    def _build_messages(
        self, user_message: str, conversation_history: list[dict[str, str]]
    ) -> list[dict[str, Any]]:
        """Build a Strands messages list from conversation history and user message.

        Uses the proper Strands message format instead of text with 'User:' prefixes,
        which prevents the model from hallucinating fake user turns.
        """
        messages: list[dict[str, Any]] = []
        for msg in conversation_history:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            messages.append(
                {
                    "role": role,
                    "content": [{"text": content}],
                }
            )
        # Add current user message
        messages.append(
            {
                "role": "user",
                "content": [{"text": user_message}],
            }
        )
        return messages

    def _create_agent(self) -> Agent:
        """Create a fresh Strands Agent with current system prompt and tools."""
        return Agent(
            model=self.model,
            system_prompt=self._get_full_system_prompt(),
            tools=STRANDS_TOOLS,
            callback_handler=_null_callback,
        )

    def _build_retry_message(
        self,
        user_message: str,
        validation_result: dict[str, Any] | None,
    ) -> str:
        """Build retry instructions based on the previous validation failure."""
        if not validation_result:
            return user_message

        if validation_result.get("action_type") == "empty":
            return (
                f"{user_message}\n\n"
                "[SISTEMA: Tu respuesta anterior quedó vacía. Debes responder al usuario en "
                "español, de forma útil y concreta, usando el contexto de la conversación. "
                "Si necesitas herramientas, úsalas antes de responder. NO devuelvas una "
                "respuesta vacía.]"
            )

        return (
            f"{user_message}\n\n"
            "[SISTEMA: DEBES usar la herramienta correspondiente (book_appointment, "
            "cancel_appointment, o update_appointment) para completar esta acción. "
            "NO respondas que la acción fue completada sin haber ejecutado la herramienta.]"
        )

    def _invoke_agent(
        self, user_message: str, conversation_history: list[dict[str, str]], user_id: str
    ) -> str:
        """Invoke the Strands agent synchronously with proper messages and tools.

        Includes validation to ensure the model actually calls tools when claiming
        to perform actions. Will retry up to 3 times if validation fails.
        """
        loop = asyncio.new_event_loop()
        max_retries = 3

        logger.info(
            "_invoke_agent START - user_id=%s, history_len=%d, message_len=%d",
            user_id,
            len(conversation_history),
            len(user_message),
        )

        try:
            validation_result: dict[str, Any] | None = None
            for attempt in range(1, max_retries + 1):
                logger.info("_invoke_agent attempt %d/%d", attempt, max_retries)

                # Configure tools (also resets tool call tracking)
                logger.info("_invoke_agent Configuring tools for user_id=%s", user_id)
                configure_tools(self._executor, user_id, loop)
                logger.info("_invoke_agent Tools configured")

                # Create fresh agent with current system prompt
                logger.info(
                    "_invoke_agent Creating agent with model=%s",
                    "us.anthropic.claude-haiku-4-5-20251001-v1:0",
                )
                agent = self._create_agent()
                logger.info("_invoke_agent Agent created")

                # Load conversation history as proper messages
                messages = self._build_messages(user_message, conversation_history)
                logger.info("_invoke_agent Messages built: %d total", len(messages))

                # Set historical messages (all but the last which is the current user message)
                if len(messages) > 1:
                    agent.messages = messages[:-1]
                    logger.info(
                        "_invoke_agent Loaded %d historical messages into agent", len(messages) - 1
                    )

                # Determine the message to send
                if attempt == 1:
                    current_message = user_message
                else:
                    current_message = self._build_retry_message(user_message, validation_result)
                    logger.info(
                        "Retry attempt %d after validation failure: %s",
                        attempt,
                        validation_result.get("reason", "unknown"),
                    )

                # Invoke with the current message — this is the Bedrock API call
                logger.info(
                    "_invoke_agent Calling Bedrock API (attempt %d) - this may take several seconds",
                    attempt,
                )
                result = agent(current_message)
                logger.info("_invoke_agent Bedrock API returned (attempt %d)", attempt)

                response_text = str(result)
                logger.info(
                    "_invoke_agent Response text (attempt %d): %s",
                    attempt,
                    response_text[:200] + "..." if len(response_text) > 200 else response_text,
                )

                # Validate response
                validation_result = self._validate_response(response_text)

                if validation_result["valid"]:
                    return response_text
                else:
                    logger.warning(
                        "Validation failed (attempt %d/%d): %s",
                        attempt,
                        max_retries,
                        validation_result["reason"],
                    )

            # All retries exhausted - return error message
            logger.error(
                "All %d validation attempts failed for action: %s",
                max_retries,
                validation_result.get("action_type", "unknown"),
            )
            return self._get_error_message_for_action(
                validation_result.get("action_type", "unknown")
            )

        finally:
            loop.close()

    def _validate_response(self, response: str) -> dict[str, Any]:
        """Validate that the model's response matches actual tool calls.

        Args:
            response: The model's response text

        Returns:
            Dict with 'valid' (bool), 'reason' (str), and 'action_type' (str) if invalid
        """
        if not response.strip():
            return {
                "valid": False,
                "reason": "Model returned empty response",
                "action_type": "empty",
            }

        tool_calls = get_tool_calls()

        # If any mutating tool was called, the response is valid
        # (the model legitimately performed an action)
        any_action_tool_called = (
            tool_calls.get("book_appointment", False)
            or tool_calls.get("cancel_appointment", False)
            or tool_calls.get("update_appointment", False)
        )

        # Check for booking claims without actual tool call
        # Allow if update_appointment was called (reagendamiento can say "confirmada")
        if _response_claims_action(response, _BOOKING_CONFIRMED_PATTERNS):
            if not any_action_tool_called:
                return {
                    "valid": False,
                    "reason": "Model claimed booking but no action tool was called",
                    "action_type": "booking",
                }

        # Check for cancellation claims without actual tool call
        if _response_claims_action(response, _CANCELLATION_CONFIRMED_PATTERNS):
            if not tool_calls.get("cancel_appointment", False):
                return {
                    "valid": False,
                    "reason": "Model claimed cancellation but cancel_appointment was not called",
                    "action_type": "cancellation",
                }

        # Check for update/reschedule claims without actual tool call
        if _response_claims_action(response, _UPDATE_CONFIRMED_PATTERNS):
            if not tool_calls.get("update_appointment", False):
                return {
                    "valid": False,
                    "reason": "Model claimed update but update_appointment was not called",
                    "action_type": "update",
                }

        return {"valid": True, "reason": None, "action_type": None}

    def _get_error_message_for_action(self, action_type: str) -> str:
        """Get user-friendly error message for a failed action type."""
        messages = {
            "booking": (
                "Lo siento, hubo un problema técnico al procesar tu cita. "
                "Por favor, envía nuevamente tu confirmación para que pueda agendarla correctamente. 🙏"
            ),
            "cancellation": (
                "Lo siento, hubo un problema técnico al cancelar tu cita. "
                "Por favor, intenta nuevamente. 🙏"
            ),
            "update": (
                "Lo siento, hubo un problema técnico al modificar tu cita. "
                "Por favor, intenta nuevamente. 🙏"
            ),
        }
        return messages.get(
            action_type,
            "Lo siento, hubo un problema técnico. Por favor, intenta nuevamente. 🙏",
        )

    async def generate_response(
        self,
        user_message: str,
        conversation_history: list[dict[str, str]],
    ) -> tuple[str | None, list[dict[str, Any]]]:
        """
        Generate response using Strands Agent.

        The Agent handles tool execution internally via registered @tool functions.
        """
        user_id = getattr(self, "_current_user_id", "unknown")
        logger.info(
            "generate_response START - user_id=%s, model=%s, history_len=%d",
            user_id,
            "us.anthropic.claude-haiku-4-5-20251001-v1:0",
            len(conversation_history),
        )
        try:
            # Run sync agent in thread pool to not block event loop
            logger.info("generate_response Dispatching to thread pool via asyncio.to_thread")
            text = await asyncio.to_thread(
                self._invoke_agent, user_message, conversation_history, user_id
            )
            logger.info("generate_response Thread pool call returned")

            # Strands handles tool execution internally, so we return empty function_calls
            function_calls: list[dict[str, Any]] = []

            logger.info("generate_response END - Generated response")
            return text, function_calls

        except Exception as e:
            logger.exception("generate_response ERROR - %s", e)
            raise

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

        Note: With Strands tools registered, this method should rarely be called
        since the Agent handles tool execution internally.
        """
        logger.info("generate_with_function_result START - function=%s", function_name)
        try:
            user_id = getattr(self, "_current_user_id", "unknown")

            # Include function result context in the user message
            enriched_message = (
                f"{user_message}\n\n[Resultado de la función {function_name}]: {function_result}"
            )

            text = await asyncio.to_thread(
                self._invoke_agent, enriched_message, conversation_history, user_id
            )
            function_calls: list[dict[str, Any]] = []

            logger.info("generate_with_function_result END")
            return text, function_calls

        except Exception as e:
            logger.exception("generate_with_function_result ERROR - %s", e)
            raise
