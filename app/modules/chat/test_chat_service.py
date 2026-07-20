"""Unit tests for ChatService."""

from unittest.mock import AsyncMock, patch

import pytest

from app.modules.chat.conversation_guard import (
    CONVERSATION_LIMIT_MESSAGE,
    ConversationGuardResult,
)
from app.modules.chat.service import ChatService


@pytest.fixture
def mock_llm_client() -> AsyncMock:
    llm = AsyncMock()
    llm.generate_response.return_value = ("Hello from AI", [])
    llm.generate_followup.return_value = "Appointment booked."
    llm.generate_with_function_result.return_value = ("Appointment booked.", [])
    return llm


@pytest.fixture
def mock_memory_manager() -> AsyncMock:
    memory = AsyncMock()
    memory.get_context.return_value = []
    return memory


@pytest.fixture
def mock_whatsapp_client() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def mock_function_executor() -> AsyncMock:
    executor = AsyncMock()
    return executor


@pytest.fixture
def mock_conversation_guard() -> AsyncMock:
    guard = AsyncMock()
    guard.check.return_value = ConversationGuardResult(allowed=True)
    return guard


@pytest.fixture
def chat_service(
    mock_llm_client: AsyncMock,
    mock_memory_manager: AsyncMock,
    mock_whatsapp_client: AsyncMock,
    mock_function_executor: AsyncMock,
    mock_conversation_guard: AsyncMock,
) -> ChatService:
    # Reset singleton
    ChatService._instance = None

    service = ChatService(
        llm_client=mock_llm_client,
        memory_manager=mock_memory_manager,
        whatsapp_client=mock_whatsapp_client,
        function_executor=mock_function_executor,
        conversation_guard=mock_conversation_guard,
    )
    ChatService._instance = service
    return service


@pytest.mark.asyncio
async def test_process_message_no_functions(
    chat_service: ChatService,
    mock_llm_client: AsyncMock,
    mock_memory_manager: AsyncMock,
    mock_whatsapp_client: AsyncMock,
) -> None:
    response = await chat_service._process_message_internal("user123", "hi")

    assert response == "Hello from AI"
    # Verify interactions
    mock_memory_manager.get_context.assert_called_once_with("user123")
    mock_conversation_guard = chat_service.guard
    mock_conversation_guard.check.assert_called_once_with("user123")
    mock_memory_manager.add_user_message.assert_called_once_with("user123", "hi")
    mock_llm_client.generate_response.assert_called_once_with("hi", [])
    mock_memory_manager.add_assistant_message.assert_called_once_with("user123", "Hello from AI")
    mock_whatsapp_client.send_text_message.assert_called_once_with("user123", "Hello from AI")


@pytest.mark.asyncio
async def test_process_message_sanitizes_double_asterisks(
    chat_service: ChatService,
    mock_llm_client: AsyncMock,
    mock_memory_manager: AsyncMock,
    mock_whatsapp_client: AsyncMock,
) -> None:
    mock_llm_client.generate_response.return_value = (
        "La **Inspección por garantía** está confirmada.",
        [],
    )

    response = await chat_service._process_message_internal("user123", "hi")

    assert response == "La *Inspección por garantía* está confirmada."
    mock_memory_manager.add_assistant_message.assert_called_once_with(
        "user123",
        "La *Inspección por garantía* está confirmada.",
    )
    mock_whatsapp_client.send_text_message.assert_called_once_with(
        "user123",
        "La *Inspección por garantía* está confirmada.",
    )


@pytest.mark.asyncio
async def test_process_message_with_functions(
    chat_service: ChatService,
    mock_llm_client: AsyncMock,
    mock_function_executor: AsyncMock,
) -> None:
    # Setup LLM to return a function call
    mock_llm_client.generate_response.return_value = (
        "Calling function...",
        [{"name": "book_appointment", "args": {"date": "2030-01-01"}}],
    )

    # Setup function executor to return dict
    mock_function_executor.execute.return_value = {"success": True, "message": "Success"}

    response = await chat_service._process_message_internal("user123", "book me")

    assert response == "Appointment booked."
    mock_function_executor.execute.assert_called_once()
    mock_llm_client.generate_with_function_result.assert_called_once()


@pytest.mark.asyncio
async def test_process_message_blocked_by_guard_sends_notice(
    chat_service: ChatService,
    mock_llm_client: AsyncMock,
    mock_memory_manager: AsyncMock,
    mock_whatsapp_client: AsyncMock,
    mock_conversation_guard: AsyncMock,
) -> None:
    mock_conversation_guard.check.return_value = ConversationGuardResult(
        allowed=False,
        reason="rate_limit",
        should_send_notice=True,
    )

    response = await chat_service._process_message_internal("user123", "hi again")

    assert response == CONVERSATION_LIMIT_MESSAGE
    mock_memory_manager.add_user_message.assert_not_called()
    mock_llm_client.generate_response.assert_not_called()
    mock_memory_manager.add_assistant_message.assert_called_once_with(
        "user123",
        CONVERSATION_LIMIT_MESSAGE,
    )
    mock_whatsapp_client.send_text_message.assert_called_once_with(
        "user123",
        CONVERSATION_LIMIT_MESSAGE,
    )


@pytest.mark.asyncio
async def test_process_message_blocked_by_guard_suppresses_repeated_notice(
    chat_service: ChatService,
    mock_llm_client: AsyncMock,
    mock_memory_manager: AsyncMock,
    mock_whatsapp_client: AsyncMock,
    mock_conversation_guard: AsyncMock,
) -> None:
    mock_conversation_guard.check.return_value = ConversationGuardResult(
        allowed=False,
        reason="rate_limit",
        should_send_notice=False,
    )

    response = await chat_service._process_message_internal("user123", "hi again")

    assert response == CONVERSATION_LIMIT_MESSAGE
    mock_memory_manager.add_user_message.assert_not_called()
    mock_llm_client.generate_response.assert_not_called()
    mock_memory_manager.add_assistant_message.assert_not_called()
    mock_whatsapp_client.send_text_message.assert_not_called()


@pytest.mark.asyncio
async def test_send_non_text_error(
    chat_service: ChatService, mock_whatsapp_client: AsyncMock
) -> None:
    with patch("app.modules.chat.service.ChatService.get_instance", return_value=chat_service):
        await ChatService.send_non_text_error("user123")
        mock_whatsapp_client.send_non_text_error_message.assert_called_once_with("user123")


@pytest.mark.asyncio
async def test_process_message_entry(
    chat_service: ChatService, mock_whatsapp_client: AsyncMock
) -> None:
    with patch("app.modules.chat.service.ChatService.get_instance", return_value=chat_service):
        res = await ChatService.process_message("user123", "hi")
        assert res == "Hello from AI"


@pytest.mark.asyncio
async def test_get_instance_gcp() -> None:
    import sys
    from unittest.mock import MagicMock

    ChatService._instance = None
    with patch("app.modules.chat.service.get_settings") as mock_settings:
        firestore_client_module = MagicMock()
        firestore_client_module.FirestoreClient = MagicMock()
        appointments_module = MagicMock()
        appointments_module.AppointmentRepository = MagicMock()
        conversations_module = MagicMock()
        conversations_module.ConversationRepository = MagicMock()
        services_module = MagicMock()
        services_module.ServiceRepository = MagicMock()
        workshops_module = MagicMock()
        workshops_module.WorkshopRepository = MagicMock()
        vertex_module = MagicMock()
        vertex_module.VertexAIClient = MagicMock()

        modules = {
            "app.infrastructure.gcp.firestore.client": firestore_client_module,
            "app.infrastructure.gcp.firestore.appointments": appointments_module,
            "app.infrastructure.gcp.firestore.conversations": conversations_module,
            "app.infrastructure.gcp.firestore.services": services_module,
            "app.infrastructure.gcp.firestore.workshops": workshops_module,
            "app.infrastructure.gcp.vertex_client": vertex_module,
        }

        with patch.dict(sys.modules, modules):
            with (
                patch("app.modules.chat.service.ConversationGuard"),
                patch("app.modules.chat.service.MemoryManager"),
                patch("app.modules.chat.service.WhatsAppClient"),
                patch("app.modules.chat.service.FunctionExecutor"),
            ):
                settings = MagicMock()
                settings.cloud_provider = "GCP"
                settings.gcp_project_id = "test"
                mock_settings.return_value = settings

                instance = ChatService.get_instance()
                assert instance is not None
                assert ChatService._instance is not None
