"""Chat service orchestrating AI responses, function calling, and memory."""

import logging

from app.config import get_settings
from app.infrastructure.ports.llm import LLMClientPort
from app.modules.chat.conversation_guard import CONVERSATION_LIMIT_MESSAGE, ConversationGuard
from app.modules.chat.function_executor import FunctionExecutor
from app.modules.chat.memory import MemoryManager
from app.modules.chat.response_sanitizer import sanitize_response_for_whatsapp
from app.modules.whatsapp.client import WhatsAppClient

logger = logging.getLogger(__name__)


class ChatService:
    """
    Orchestrates chat interactions with function calling.

    Handles:
    - Message processing
    - Memory management (24h window)
    - AI response generation with function calling
    - Function execution
    - WhatsApp message sending
    """

    _instance: "ChatService | None" = None

    def __init__(
        self,
        llm_client: LLMClientPort,
        memory_manager: MemoryManager,
        whatsapp_client: WhatsAppClient,
        function_executor: FunctionExecutor,
        conversation_guard: ConversationGuard | None = None,
    ) -> None:
        """
        Initialize chat service.

        Args:
            llm_client: LLM client for AI responses (Bedrock or Vertex)
            memory_manager: Memory manager for conversation context
            whatsapp_client: WhatsApp client for sending messages
            function_executor: Executor for function calls
            conversation_guard: Safeguard against excessive interactions
        """
        logger.info("init START - Initializing chat service")
        self.llm = llm_client
        self.memory = memory_manager
        self.whatsapp = whatsapp_client
        self.executor = function_executor
        self.guard = conversation_guard
        logger.info("init END - Chat service initialized with function calling")

    @classmethod
    def get_instance(cls) -> "ChatService":
        """Get singleton instance of ChatService."""
        if cls._instance is None:
            logger.info("get_instance START - Creating singleton instance")
            try:
                settings = get_settings()
                cloud_provider = getattr(settings, "cloud_provider", "GCP").upper()

                if cloud_provider == "AWS":
                    from app.infrastructure.aws.bedrock_client import BedrockClient
                    from app.infrastructure.aws.dynamodb.client import DynamoDBClient
                    from app.infrastructure.aws.dynamodb.repos import (
                        AppointmentRepository,
                        ConversationRepository,
                        ServiceRepository,
                        WorkshopRepository,
                    )

                    dynamodb = DynamoDBClient()
                    conversation_repo = ConversationRepository(dynamodb)
                    appointment_repo = AppointmentRepository(dynamodb)
                    service_repo = ServiceRepository(dynamodb)
                    workshop_repo = WorkshopRepository(dynamodb)
                    llm_client = BedrockClient()
                else:
                    from app.infrastructure.gcp.firestore.appointments import AppointmentRepository
                    from app.infrastructure.gcp.firestore.client import FirestoreClient
                    from app.infrastructure.gcp.firestore.conversations import (
                        ConversationRepository,
                    )
                    from app.infrastructure.gcp.firestore.services import ServiceRepository
                    from app.infrastructure.gcp.firestore.workshops import WorkshopRepository
                    from app.infrastructure.gcp.vertex_client import VertexAIClient

                    firestore = FirestoreClient(project_id=settings.gcp_project_id)
                    conversation_repo = ConversationRepository(firestore)
                    appointment_repo = AppointmentRepository(firestore)
                    service_repo = ServiceRepository(firestore)
                    workshop_repo = WorkshopRepository(firestore)
                    llm_client = VertexAIClient()

                memory_manager = MemoryManager(conversation_repo)
                conversation_guard = ConversationGuard(conversation_repo)
                whatsapp_client = WhatsAppClient()
                function_executor = FunctionExecutor(
                    workshop_repo=workshop_repo,
                    service_repo=service_repo,
                    appointment_repo=appointment_repo,
                )

                cls._instance = cls(
                    llm_client=llm_client,
                    memory_manager=memory_manager,
                    whatsapp_client=whatsapp_client,
                    function_executor=function_executor,
                    conversation_guard=conversation_guard,
                )

                # Wire executor into BedrockClient so Strands tools can call real functions
                if hasattr(llm_client, "set_executor"):
                    llm_client.set_executor(function_executor)

                logger.info("get_instance END - Singleton instance created")
            except Exception as e:
                logger.exception("get_instance ERROR - Failed to create instance: %s", e)
                raise
        return cls._instance

    @classmethod
    async def process_message(cls, user_id: str, message_text: str) -> str:
        """
        Process an incoming user message.

        This is the main entry point for handling messages.

        Args:
            user_id: User's WhatsApp ID (phone number)
            message_text: User's message text

        Returns:
            AI-generated response
        """
        logger.info(
            "process_message START - user_id=%s, message=%s",
            user_id,
            message_text,
        )
        service = cls.get_instance()
        response = await service._process_message_internal(user_id, message_text)
        logger.info(
            "process_message END - user_id=%s, response=%s",
            user_id,
            response,
        )
        return response

    @classmethod
    async def send_non_text_error(cls, user_id: str) -> None:
        """
        Send friendly error for non-text messages.

        Args:
            user_id: User's WhatsApp ID
        """
        logger.info("send_non_text_error START - user_id=%s", user_id)
        try:
            service = cls.get_instance()
            await service.whatsapp.send_non_text_error_message(user_id)
            logger.info("send_non_text_error END - Error message sent")
        except Exception as e:
            logger.exception("send_non_text_error ERROR - %s", e)
            raise

    async def _process_message_internal(self, user_id: str, message_text: str) -> str:
        """
        Internal message processing logic with function calling.

        Args:
            user_id: User's WhatsApp ID
            message_text: User's message

        Returns:
            AI-generated response
        """
        logger.info(
            "_process_message_internal START - user_id=%s, message=%s",
            user_id,
            message_text[:50] + "..." if len(message_text) > 50 else message_text,
        )
        try:
            # Get conversation context (implements 24h window)
            context = await self.memory.get_context(user_id)
            logger.info(
                "_process_message_internal Context loaded - %d messages",
                len(context) if context else 0,
            )

            # Log if starting fresh session
            if not context:
                logger.info("_process_message_internal Starting new conversation session")

            if self.guard:
                guard_result = await self.guard.check(user_id)
                if not guard_result.allowed:
                    logger.warning(
                        "_process_message_internal Blocked by conversation guard - "
                        "user=%s, reason=%s",
                        user_id,
                        guard_result.reason,
                    )

                    if guard_result.should_send_notice:
                        await self.memory.add_assistant_message(
                            user_id,
                            CONVERSATION_LIMIT_MESSAGE,
                        )
                        await self.whatsapp.send_text_message(
                            user_id,
                            CONVERSATION_LIMIT_MESSAGE,
                        )

                    return CONVERSATION_LIMIT_MESSAGE

            # Save user message
            await self.memory.add_user_message(user_id, message_text)
            logger.info("_process_message_internal User message saved")

            # Generate AI response (may include function calls)
            # Set user context so Strands tools know which user to act for
            if hasattr(self.llm, "_current_user_id"):
                self.llm._current_user_id = user_id
            self.llm._current_user_id = user_id
            logger.info("_process_message_internal Generating AI response...")
            response_text, function_calls = await self.llm.generate_response(message_text, context)

            # Handle function calls
            if function_calls:
                response = await self._handle_function_calls(
                    user_id=user_id,
                    message_text=message_text,
                    context=context,
                    initial_response=response_text,
                    function_calls=function_calls,
                )
            else:
                response = response_text or "No pude procesar tu mensaje."

            response = sanitize_response_for_whatsapp(response)

            logger.info(
                "_process_message_internal Final response - %s",
                response,
            )

            # Save assistant response
            await self.memory.add_assistant_message(user_id, response)
            logger.info("_process_message_internal Assistant message saved")

            # Send response via WhatsApp
            await self.whatsapp.send_text_message(user_id, response)
            logger.info("_process_message_internal Response sent via WhatsApp")

            logger.info("_process_message_internal END - Message processed successfully")
            return response

        except Exception as e:
            logger.exception("_process_message_internal ERROR - %s", e)

            # Send error message
            error_msg = (
                "Lo siento, tuve un problema procesando tu mensaje. "
                "Por favor intenta de nuevo en unos momentos. 🙏"
            )
            try:
                await self.whatsapp.send_text_message(user_id, error_msg)
            except Exception as send_error:
                logger.exception(
                    "_process_message_internal ERROR sending error message - %s", send_error
                )
            return error_msg

    async def _handle_function_calls(
        self,
        user_id: str,
        message_text: str,
        context: list[dict[str, str]],
        initial_response: str | None,
        function_calls: list[dict],
    ) -> str:
        """
        Handle function calls from AI and generate final response.

        Supports multi-turn function calling: after executing a function,
        if the model requests another function call, it will be executed
        in a loop (max 5 iterations to prevent infinite loops).

        Args:
            user_id: User's WhatsApp ID
            message_text: Original user message
            context: Conversation history
            initial_response: Any text response from initial generation
            function_calls: List of function calls to execute

        Returns:
            Final response after executing functions
        """
        logger.info(
            "_handle_function_calls START - %d function calls",
            len(function_calls),
        )

        max_iterations = 5
        iteration = 0
        pending_calls = list(function_calls)
        response = (
            initial_response or "Procesé tu solicitud pero no tengo una respuesta específica."
        )

        while pending_calls and iteration < max_iterations:
            iteration += 1
            logger.info(
                "_handle_function_calls Iteration %d - %d pending calls",
                iteration,
                len(pending_calls),
            )

            # Process each function call in the current batch
            for fc in pending_calls:
                function_name = fc["name"]
                function_args = fc["args"]

                logger.info(
                    "_handle_function_calls Executing: %s(%s)",
                    function_name,
                    function_args,
                )

                # Execute the function
                result = await self.executor.execute(
                    function_name=function_name,
                    args=function_args,
                    user_id=user_id,
                )

                logger.info(
                    "_handle_function_calls Function result: success=%s, data=%s",
                    result.get("success"),
                    result.get("data") if result.get("success") else result.get("error"),
                )

                # Generate response with function result (may return new function calls)
                response_text, new_calls = await self.llm.generate_with_function_result(
                    user_message=message_text,
                    conversation_history=context,
                    function_name=function_name,
                    function_args=function_args,
                    function_result=result,
                )

                if response_text:
                    response = response_text

                logger.info(
                    "_handle_function_calls Function %s processed, chained_calls=%d",
                    function_name,
                    len(new_calls),
                )

            # Set pending_calls to any new function calls from the last result
            pending_calls = new_calls

        if iteration >= max_iterations:
            logger.warning("_handle_function_calls Max iterations reached (%d)", max_iterations)

        logger.info("_handle_function_calls END - Completed in %d iterations", iteration)
        return response

    async def update_catalog_context(
        self,
        services_info: str,
        workshops_info: str,
    ) -> None:
        """
        Update the catalog context cache.

        Should be called periodically to refresh service/workshop info.

        Args:
            services_info: Formatted string with services catalog
            workshops_info: Formatted string with workshops info
        """
        logger.info("update_catalog_context START")
        try:
            context = f"""
SERVICIOS DISPONIBLES:
{services_info}

TALLERES DISPONIBLES:
{workshops_info}
"""
            self.llm.set_context_cache(context)
            logger.info("update_catalog_context END - Catalog context updated")
        except Exception as e:
            logger.exception("update_catalog_context ERROR - %s", e)
            raise
