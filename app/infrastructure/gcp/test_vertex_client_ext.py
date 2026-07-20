"""Extended unit tests for VertexAIClient."""

import sys
from unittest.mock import MagicMock, patch

sys.modules["vertexai"] = MagicMock()
sys.modules["vertexai.generative_models"] = MagicMock()

import types  # noqa: E402

api_core_exceptions = types.ModuleType("google.api_core.exceptions")


class DummyResourceExhausted(Exception):
    pass


class DummyServiceUnavailable(Exception):
    pass


api_core_exceptions.ResourceExhausted = DummyResourceExhausted
api_core_exceptions.ServiceUnavailable = DummyServiceUnavailable
sys.modules["google.api_core.exceptions"] = api_core_exceptions

import pytest  # noqa: E402

from app.infrastructure.gcp.vertex_client import VertexAIClient  # noqa: E402


@pytest.fixture
def mock_vertex_model() -> MagicMock:
    with patch("app.infrastructure.gcp.vertex_client.GenerativeModel") as mock_gm:
        model_instance = MagicMock()
        mock_gm.return_value = model_instance
        yield model_instance


@pytest.fixture
def vertex_client(mock_vertex_model: MagicMock) -> VertexAIClient:
    with patch("app.infrastructure.gcp.vertex_client.get_settings") as mock_settings:
        with patch("app.infrastructure.gcp.vertex_client.vertexai.init"):
            settings = MagicMock()
            settings.gcp_project_id = "test-project"
            settings.gcp_region = "us-central1"
            mock_settings.return_value = settings

            with patch("app.infrastructure.gcp.vertex_client.load_system_prompt") as mlsp:
                mlsp.return_value = "System prompt mock"
                client = VertexAIClient()
                client._model = mock_vertex_model
                client._initialized = True
                return client


@pytest.mark.asyncio
async def test_generate_response_text_only(
    vertex_client: VertexAIClient, mock_vertex_model: MagicMock
) -> None:
    # Setup mock response
    mock_resp = MagicMock()
    candidate = MagicMock()
    part = MagicMock()

    # Needs to match: if hasattr(part, "text") and part.text
    part.text = "Hello from Vertex"
    part.function_call = None

    candidate.content.parts = [part]
    mock_resp.candidates = [candidate]

    mock_vertex_model.generate_content.return_value = mock_resp

    text, calls = await vertex_client.generate_response("Hi", [])
    assert text == "Hello from Vertex"
    assert len(calls) == 0
    mock_vertex_model.generate_content.assert_called_once()


@pytest.mark.asyncio
async def test_generate_response_function_call(
    vertex_client: VertexAIClient, mock_vertex_model: MagicMock
) -> None:
    # Setup mock response with function call
    mock_resp = MagicMock()
    candidate = MagicMock()
    part = MagicMock()

    # Needs to match: if hasattr(part, "function_call") and part.function_call
    fc_mock = MagicMock()
    fc_mock.name = "book_appointment"
    fc_mock.args = {"date": "2030-01-01"}

    part.function_call = fc_mock
    part.text = None

    candidate.content.parts = [part]
    mock_resp.candidates = [candidate]

    mock_vertex_model.generate_content.return_value = mock_resp

    text, calls = await vertex_client.generate_response("Book an appointment", [])
    assert len(calls) == 1
    assert calls[0]["name"] == "book_appointment"
    assert calls[0]["args"]["date"] == "2030-01-01"


@pytest.mark.asyncio
async def test_generate_response_empty(
    vertex_client: VertexAIClient, mock_vertex_model: MagicMock
) -> None:
    # Setup mock response with no parts
    mock_resp = MagicMock()
    candidate = MagicMock()
    candidate.content.parts = []
    mock_resp.candidates = [candidate]

    mock_vertex_model.generate_content.return_value = mock_resp

    text, calls = await vertex_client.generate_response("Hi", [])
    # Should fallback to a default error message
    assert "hubo un problema" in text.lower()


@pytest.mark.asyncio
async def test_generate_response_error(
    vertex_client: VertexAIClient, mock_vertex_model: MagicMock
) -> None:
    mock_vertex_model.generate_content.side_effect = Exception("Vertex error")

    text, calls = await vertex_client.generate_response("Hi", [])
    assert "tuve un problema" in text.lower()
    assert len(calls) == 0


@pytest.mark.asyncio
async def test_generate_with_function_result_text(
    vertex_client: VertexAIClient, mock_vertex_model: MagicMock
) -> None:
    # Setup chat session mock
    mock_chat = MagicMock()
    mock_vertex_model.start_chat.return_value = mock_chat

    # First response: function call
    mock_resp1 = MagicMock()
    candidate1 = MagicMock()
    part1 = MagicMock()
    part1.function_call = True
    candidate1.content.parts = [part1]
    mock_resp1.candidates = [candidate1]

    # Second response: text response after function result
    mock_resp2 = MagicMock()
    candidate2 = MagicMock()
    part2 = MagicMock()
    part2.function_call = False
    part2.text = "Function completed!"
    candidate2.content.parts = [part2]
    mock_resp2.candidates = [candidate2]

    mock_chat.send_message.side_effect = [mock_resp1, mock_resp2]

    with patch("app.infrastructure.gcp.vertex_client.Part.from_function_response"):
        text, calls = await vertex_client.generate_with_function_result(
            "Book", [], "book_appointment", {}, {"success": True}
        )

    assert text == "Function completed!"
    assert len(calls) == 0


@pytest.mark.asyncio
async def test_generate_with_function_result_chained_call(
    vertex_client: VertexAIClient, mock_vertex_model: MagicMock
) -> None:
    # Setup chat session mock
    mock_chat = MagicMock()
    mock_vertex_model.start_chat.return_value = mock_chat

    # First response: function call
    mock_resp1 = MagicMock()
    candidate1 = MagicMock()
    part1 = MagicMock()
    part1.function_call = True
    candidate1.content.parts = [part1]
    mock_resp1.candidates = [candidate1]

    # Second response: another function call
    mock_resp2 = MagicMock()
    candidate2 = MagicMock()
    part2 = MagicMock()
    fc_mock = MagicMock()
    fc_mock.name = "get_workshops"
    fc_mock.args = {}
    part2.function_call = fc_mock
    candidate2.content.parts = [part2]
    mock_resp2.candidates = [candidate2]

    mock_chat.send_message.side_effect = [mock_resp1, mock_resp2]

    with patch("app.infrastructure.gcp.vertex_client.Part.from_function_response"):
        text, calls = await vertex_client.generate_with_function_result(
            "Book", [], "book_appointment", {}, {"success": True}
        )

    assert len(calls) == 1
    assert calls[0]["name"] == "get_workshops"
