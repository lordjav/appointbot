"""Unit tests for BedrockClient retry and validation behavior."""

from unittest.mock import MagicMock, patch

from app.infrastructure.aws.bedrock_client import BedrockClient


class FakeAgent:
    """Simple callable test double for Strands Agent."""

    def __init__(self, result: str) -> None:
        self.result = result
        self.messages: list[dict[str, object]] = []
        self.received_message: str | None = None

    def __call__(self, message: str) -> str:
        self.received_message = message
        return self.result


def _make_client() -> BedrockClient:
    client = object.__new__(BedrockClient)
    client._executor = object()  # type: ignore[attr-defined]
    client._build_messages = MagicMock(  # type: ignore[method-assign]
        return_value=[{"role": "user", "content": [{"text": "1"}]}]
    )
    return client


@patch("app.infrastructure.aws.bedrock_client.get_tool_calls", return_value={})
def test_validate_response_rejects_empty_response(_: MagicMock) -> None:
    client = _make_client()

    result = client._validate_response("   ")

    assert result == {
        "valid": False,
        "reason": "Model returned empty response",
        "action_type": "empty",
    }


@patch("app.infrastructure.aws.bedrock_client.get_tool_calls", return_value={})
@patch("app.infrastructure.aws.bedrock_client.configure_tools")
def test_invoke_agent_retries_after_empty_response(
    _: MagicMock, __: MagicMock
) -> None:
    client = _make_client()
    first_agent = FakeAgent("")
    second_agent = FakeAgent("Respuesta final")
    client._create_agent = MagicMock(side_effect=[first_agent, second_agent])  # type: ignore[method-assign]

    response = client._invoke_agent("1", [], "user123")

    assert response == "Respuesta final"
    assert first_agent.received_message == "1"
    assert second_agent.received_message is not None
    assert "Tu respuesta anterior quedó vacía" in second_agent.received_message
