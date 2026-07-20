"""Unit tests for WhatsAppClient."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.modules.whatsapp.client import WhatsAppAPIError, WhatsAppClient


@pytest.fixture
def mock_httpx_client() -> type[AsyncMock]:
    with patch("httpx.AsyncClient") as mock_client:
        client_instance = AsyncMock()
        client_instance.is_closed = False
        mock_client.return_value = client_instance
        yield client_instance


@pytest.fixture
def whatsapp_client(mock_httpx_client: AsyncMock) -> WhatsAppClient:
    with patch("app.modules.whatsapp.client.get_settings") as mock_settings:
        settings = MagicMock()
        settings.meta_whatsapp_token = "test-token"
        settings.meta_phone_number_id = "test-phone-id"
        settings.meta_whatsapp_api_base = "https://graph.facebook.com/v18.0"
        mock_settings.return_value = settings

        client = WhatsAppClient()
        return client


def test_is_client_stale(whatsapp_client: WhatsAppClient) -> None:
    # Initially none
    assert whatsapp_client._is_client_stale() is True

    # Initialize it
    c = whatsapp_client.client
    assert c is not None
    assert whatsapp_client._is_client_stale() is False

    # Mock closed
    if whatsapp_client._client is not None:
        whatsapp_client._client.is_closed = True
    assert whatsapp_client._is_client_stale() is True


def test_client_uses_configured_api_base(mock_httpx_client: AsyncMock) -> None:
    with patch("app.modules.whatsapp.client.get_settings") as mock_settings:
        settings = MagicMock()
        settings.meta_whatsapp_token = "test-token"
        settings.meta_phone_number_id = "test-phone-id"
        settings.meta_whatsapp_api_base = "https://example.test/graph/"
        mock_settings.return_value = settings

        client = WhatsAppClient()
        assert client.client is mock_httpx_client

    import httpx

    httpx.AsyncClient.assert_called_once()  # type: ignore[attr-defined]
    assert httpx.AsyncClient.call_args.kwargs["base_url"] == "https://example.test/graph"  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_close(whatsapp_client: WhatsAppClient) -> None:
    c = whatsapp_client.client
    await whatsapp_client.close()
    if c is not None and hasattr(c, "aclose"):
        c.aclose.assert_called_once()


@pytest.mark.asyncio
async def test_send_text_message_success(whatsapp_client: WhatsAppClient) -> None:
    c = whatsapp_client.client

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"messages": [{"id": "msg-123"}]}
    c.post.return_value = mock_response  # type: ignore

    result = await whatsapp_client.send_text_message("123", "Hello")
    assert result["messages"][0]["id"] == "msg-123"

    c.post.assert_called_once()  # type: ignore
    assert "123" in c.post.call_args[1]["json"]["to"]  # type: ignore
    assert "Hello" in c.post.call_args[1]["json"]["text"]["body"]  # type: ignore


@pytest.mark.asyncio
async def test_send_text_message_error_400(whatsapp_client: WhatsAppClient) -> None:
    c = whatsapp_client.client

    mock_response = MagicMock()
    mock_response.status_code = 400
    mock_response.text = "Error"
    c.post.return_value = mock_response  # type: ignore

    with pytest.raises(WhatsAppAPIError):
        await whatsapp_client.send_text_message("123", "Hello")


@pytest.mark.asyncio
async def test_send_template_message_success(whatsapp_client: WhatsAppClient) -> None:
    c = whatsapp_client.client

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"messages": [{"id": "msg-123"}]}
    c.post.return_value = mock_response  # type: ignore

    result = await whatsapp_client.send_template_message(
        "123", "tem1", "es", [{"type": "text", "text": "var"}]
    )
    assert result["messages"][0]["id"] == "msg-123"

    c.post.assert_called_once()  # type: ignore


@pytest.mark.asyncio
async def test_send_non_text_error_message(whatsapp_client: WhatsAppClient) -> None:
    c = whatsapp_client.client

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"messages": [{"id": "msg-123"}]}
    c.post.return_value = mock_response  # type: ignore

    result = await whatsapp_client.send_non_text_error_message("123")
    assert result["messages"][0]["id"] == "msg-123"
