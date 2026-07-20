"""Regression tests for the public chat system prompt."""

from pathlib import Path

PROMPT_PATH = Path(__file__).with_name("system_prompt.md")


def test_prompt_requires_english_or_spanish_detection() -> None:
    prompt = PROMPT_PATH.read_text(encoding="utf-8")

    assert "English and Spanish" in prompt
    assert "Detect the language" in prompt
    assert "rest of the conversation" in prompt


def test_prompt_uses_configured_business_data() -> None:
    prompt = PROMPT_PATH.read_text(encoding="utf-8")

    assert "configurable" in prompt
    assert "instead of inventing business facts" in prompt
    assert "internal IDs" in prompt


def test_prompt_does_not_include_whatsapp_format_sanitizer_rules() -> None:
    prompt = PROMPT_PATH.read_text(encoding="utf-8")

    assert "## FORMATO DE MENSAJES PARA WHATSAPP" not in prompt
