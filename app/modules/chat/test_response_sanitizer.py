"""Tests for assistant response sanitization."""

from app.modules.chat.response_sanitizer import sanitize_response_for_whatsapp


def test_sanitize_response_for_whatsapp_collapses_double_asterisks() -> None:
    message = "La **Inspección por garantía** no es una **Revisión por kilometraje**."

    result = sanitize_response_for_whatsapp(message)

    assert result == "La *Inspección por garantía* no es una *Revisión por kilometraje*."


def test_sanitize_response_for_whatsapp_leaves_single_asterisks() -> None:
    message = "La *Inspección por garantía* está confirmada."

    result = sanitize_response_for_whatsapp(message)

    assert result == message


def test_sanitize_response_for_whatsapp_collapses_long_asterisk_runs() -> None:
    message = "Servicio: ***Inspección por garantía***"

    result = sanitize_response_for_whatsapp(message)

    assert result == "Servicio: *Inspección por garantía*"
