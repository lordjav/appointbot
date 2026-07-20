"""Vertex AI Gemini client for AI-powered responses with function calling."""

import logging
from pathlib import Path
from typing import Any

import vertexai
from google.api_core.exceptions import ResourceExhausted, ServiceUnavailable
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from vertexai.generative_models import (
    Content,
    GenerationConfig,
    GenerativeModel,
    Part,
)

from app.config import get_settings
from app.infrastructure.ports.llm import LLMClientPort
from app.modules.chat.tools import booking_tools
from app.utils.timezone import bogota_now, get_day_of_week

logger = logging.getLogger(__name__)


def load_system_prompt() -> str:
    """Load system prompt from markdown file."""
    prompt_path = Path(__file__).parent / "system_prompt.md"
    return prompt_path.read_text(encoding="utf-8")


class VertexAIClient(LLMClientPort):
    """Vertex AI Gemini client for conversational AI with function calling."""

    def __init__(self) -> None:
        """Initialize Vertex AI client."""
        logger.info("init START - Initializing client")
        settings = get_settings()
        self._initialized = False
        self._model: GenerativeModel | None = None
        self._project_id = settings.gcp_project_id
        self._region = settings.gcp_region
        self._cached_context: str | None = None
        logger.info("init END - Client ready (lazy init)")

    def _ensure_initialized(self) -> None:
        """Ensure Vertex AI is initialized."""
        if not self._initialized:
            logger.info("_ensure_initialized START - Initializing Vertex AI")
            try:
                vertexai.init(project=self._project_id, location=self._region)
                self._model = GenerativeModel(
                    model_name="gemini-2.0-flash-exp",
                    system_instruction=load_system_prompt(),
                    tools=[booking_tools],
                )
                self._initialized = True
                logger.info(
                    "_ensure_initialized END - Vertex AI initialized for project %s",
                    self._project_id,
                )
            except Exception as e:
                logger.exception("_ensure_initialized ERROR - %s", e)
                raise

    @property
    def model(self) -> GenerativeModel:
        """Get the generative model."""
        self._ensure_initialized()
        if self._model is None:
            msg = "Model not initialized"
            raise RuntimeError(msg)
        return self._model

    def set_context_cache(self, context: str) -> None:
        """Set cached context for catalogs."""
        self._cached_context = context
        logger.info("set_context_cache Context updated (%d chars)", len(context))

    @retry(
        retry=retry_if_exception_type((ResourceExhausted, ServiceUnavailable)),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        stop=stop_after_attempt(5),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def generate_response(
        self,
        user_message: str,
        conversation_history: list[dict[str, str]],
    ) -> tuple[str | None, list[dict[str, Any]]]:
        """
        Generate a response using Gemini with potential function calls.

        Returns:
            Tuple of (response text or None, list of function calls)
        """
        logger.info(
            "generate_response START - message=%s, history=%d",
            user_message[:100] + "..." if len(user_message) > 100 else user_message,
            len(conversation_history),
        )
        try:
            contents = self._build_contents(user_message, conversation_history)

            # Log last messages for context
            if conversation_history:
                logger.info("generate_response Last 2 history messages:")
                for msg in conversation_history[-2:]:
                    logger.info("  %s: %s", msg.get("role"), msg.get("content", "")[:80])

            # Import ToolConfig for function calling mode
            from vertexai.generative_models import ToolConfig

            # Generate with explicit tools and AUTO mode
            response = self.model.generate_content(
                contents,
                generation_config=GenerationConfig(
                    temperature=0.4,
                    max_output_tokens=1024,
                    top_p=0.95,
                ),
                tools=[booking_tools],
                tool_config=ToolConfig(
                    function_calling_config=ToolConfig.FunctionCallingConfig(
                        mode=ToolConfig.FunctionCallingConfig.Mode.AUTO,
                    )
                ),
            )

            function_calls = []
            response_text = None

            for candidate in response.candidates:
                for part in candidate.content.parts:
                    if hasattr(part, "function_call") and part.function_call:
                        fc = part.function_call
                        function_calls.append(
                            {
                                "name": fc.name,
                                "args": dict(fc.args) if fc.args else {},
                            }
                        )
                        logger.info(
                            "generate_response Function call: %s(%s)",
                            fc.name,
                            fc.args,
                        )
                    elif hasattr(part, "text") and part.text:
                        response_text = part.text.strip()

            if function_calls:
                logger.info(
                    "generate_response END - %d function calls",
                    len(function_calls),
                )
                return response_text, function_calls

            if response_text:
                logger.info("generate_response END - Text response")
                return response_text, []

            logger.warning("generate_response Empty response from Gemini")
            return (
                "Lo siento, hubo un problema procesando tu mensaje. ¿Podrías intentarlo de nuevo?",
                [],
            )

        except (ResourceExhausted, ServiceUnavailable):
            # Let tenacity handle it
            raise
        except Exception as e:
            logger.exception("generate_response ERROR - %s", e)
            return (
                "Lo siento, tuve un problema técnico. Por favor intenta de nuevo en unos momentos. 🙏",
                [],
            )

    @retry(
        retry=retry_if_exception_type((ResourceExhausted, ServiceUnavailable)),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        stop=stop_after_attempt(5),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def generate_with_function_result(
        self,
        user_message: str,
        conversation_history: list[dict[str, str]],
        function_name: str,
        function_args: dict[str, Any],
        function_result: dict[str, Any],
    ) -> tuple[str | None, list[dict[str, Any]]]:
        """
        Generate response after function execution using a chat session.

        This method starts a new chat, sends the user message to get the function call,
        then sends the function response to get the final text response or more function calls.

        Returns:
            Tuple of (response text or None, list of function calls)
        """
        logger.info(
            "generate_with_function_result START - function=%s",
            function_name,
        )
        try:
            # Start a chat session with history (no fake turns)
            chat = self.model.start_chat(history=self._build_history(conversation_history))

            # Prepare message with context
            context_str = self._get_full_system_context()
            full_message = (
                f"[CONTEXTO DEL SISTEMA]\n{context_str}\n\nMENSAJE USUARIO:\n{user_message}"
            )

            # Send user message - this should trigger the function call
            response1 = chat.send_message(
                full_message,
                generation_config=GenerationConfig(
                    temperature=0.3,
                    max_output_tokens=1024,
                ),
            )

            # Check if it has function call
            has_fc = False
            for candidate in response1.candidates:
                for part in candidate.content.parts:
                    if hasattr(part, "function_call") and part.function_call:
                        has_fc = True
                        break

            if not has_fc:
                # No function call, just return the text
                if response1.text:
                    return response1.text.strip(), []
                return "No pude procesar la solicitud.", []

            # Send function response
            response2 = chat.send_message(
                Part.from_function_response(
                    name=function_name,
                    response=function_result,
                )
            )

            # Check if response2 contains new function calls
            new_function_calls = []
            response_text = None

            for candidate in response2.candidates:
                for part in candidate.content.parts:
                    if hasattr(part, "function_call") and part.function_call:
                        fc = part.function_call
                        new_function_calls.append(
                            {
                                "name": fc.name,
                                "args": dict(fc.args) if fc.args else {},
                            }
                        )
                        logger.info(
                            "generate_with_function_result Chained function call: %s(%s)",
                            fc.name,
                            fc.args,
                        )
                    elif hasattr(part, "text") and part.text:
                        response_text = part.text.strip()

            if new_function_calls:
                logger.info(
                    "generate_with_function_result END - %d chained function calls",
                    len(new_function_calls),
                )
                return response_text, new_function_calls

            if response_text:
                logger.info(
                    "generate_with_function_result END - Response generated",
                )
                return response_text, []

            logger.warning("generate_with_function_result Empty response")
            return "He procesado tu solicitud. ¿Necesitas algo más?", []

        except (ResourceExhausted, ServiceUnavailable):
            # Let tenacity handle it
            raise
        except Exception as e:
            logger.exception("generate_with_function_result ERROR - %s", e)
            return "Tuve un problema procesando el resultado. Por favor intenta de nuevo.", []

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

    def _get_full_system_context(self) -> str:
        """Combine cached context and time context."""
        time_context = self._get_time_context()
        system_context = ""

        if self._cached_context:
            system_context += f"{self._cached_context}\n\n"

        system_context += time_context
        return system_context

    def _build_contents(
        self,
        user_message: str,
        conversation_history: list[dict[str, str]],
    ) -> list[Content]:
        """Build content list for Gemini API."""
        contents: list[Content] = []

        # 1. Conversation History (Pure history, no fake system turns)
        for msg in conversation_history:
            role = "user" if msg.get("role") == "user" else "model"
            contents.append(Content(role=role, parts=[Part.from_text(msg.get("content", ""))]))

        # 2. Current Message with Prepend Context
        context_str = self._get_full_system_context()
        full_message = f"[CONTEXTO DEL SISTEMA]\n{context_str}\n\nMENSAJE USUARIO:\n{user_message}"

        contents.append(Content(role="user", parts=[Part.from_text(full_message)]))

        return contents

    def _build_history(
        self,
        conversation_history: list[dict[str, str]],
    ) -> list[Content]:
        """Build history for chat session."""
        history: list[Content] = []

        # 1. Conversation History Only
        for msg in conversation_history:
            role = "user" if msg.get("role") == "user" else "model"
            history.append(Content(role=role, parts=[Part.from_text(msg.get("content", ""))]))

        return history
