"""Strands @tool definitions for the Bedrock Agent.

These tools bridge the Strands Agent SDK with the existing FunctionExecutor
so that the model can call real functions instead of simulating them as text.

The tools run synchronously (Strands tools are sync) and use a module-level
reference to the FunctionExecutor + user_id that must be set before each
agent invocation.
"""

import asyncio
import json
import logging
from typing import Any

from strands import tool

logger = logging.getLogger(__name__)

# Module-level state set before each agent invocation
_executor: Any = None
_user_id: str = ""
_event_loop: asyncio.AbstractEventLoop | None = None

# Tool call tracking state - tracks which tools were called during agent execution
_tool_calls: dict[str, bool] = {
    "book_appointment": False,
    "cancel_appointment": False,
    "update_appointment": False,
    "get_user_appointments": False,
    "get_available_days": False,
    "get_workshops": False,
    "get_services": False,
}


def configure_tools(executor: Any, user_id: str, loop: asyncio.AbstractEventLoop) -> None:
    """Set the executor and user context for tool execution.

    Must be called before every agent invocation.
    """
    global _executor, _user_id, _event_loop, _tool_calls
    _executor = executor
    _user_id = user_id
    _event_loop = loop
    # Reset tool call tracking for this invocation
    _tool_calls = {key: False for key in _tool_calls}


def get_tool_calls() -> dict[str, bool]:
    """Get the current tool call tracking state.

    Returns a copy of the tool calls dict showing which tools were called.
    """
    return _tool_calls.copy()


def was_tool_called(tool_name: str) -> bool:
    """Check if a specific tool was called during the current agent execution."""
    return _tool_calls.get(tool_name, False)


def _run_async(coro: Any) -> Any:
    """Run an async coroutine from within a sync Strands tool.

    Uses the event loop passed via configure_tools.
    """
    global _event_loop
    if _event_loop is None or _event_loop.is_closed():
        _event_loop = asyncio.new_event_loop()
    return _event_loop.run_until_complete(coro)


@tool
def get_workshops() -> str:
    """Obtener la lista de talleres disponibles con su información.

    Returns:
        JSON con la lista de talleres, incluyendo id, nombre, dirección y si es multimarca.
    """
    logger.info("get_workshops tool called")
    result = _run_async(_executor.execute("get_workshops", {}, _user_id))
    return json.dumps(result, ensure_ascii=False)


@tool
def get_services() -> str:
    """Obtener la lista de servicios de mantenimiento disponibles con sus duraciones.

    Returns:
        JSON con la lista de servicios incluyendo id, nombre, tipo y duración.
    """
    logger.info("get_services tool called")
    result = _run_async(_executor.execute("get_services", {}, _user_id))
    return json.dumps(result, ensure_ascii=False)


@tool
def get_available_days(workshop_id: str, service_ids: list[str]) -> str:
    """Consultar los días disponibles para uno o más servicios en un taller específico. Retorna máximo 3 fechas con el día de la semana ya calculado.

    IMPORTANTE: Si el cliente necesita múltiples servicios (ej: revisión + diagnóstico), pasa todos los IDs
    para que el sistema calcule la disponibilidad basada en la duración TOTAL.

    Args:
        workshop_id: ID del taller (laureles, palace, oriente)
        service_ids: Lista de IDs de servicios (ej: ["review_30000", "diagnosis"])

    Returns:
        JSON con lista de objetos que incluyen 'date' (YYYY-MM-DD) y 'formatted' (ej: 'Sábado 4 de Abril').
        USA SIEMPRE el campo 'formatted' para mostrar las fechas al usuario porque contiene el día de la semana correcto.
    """
    logger.info(
        "get_available_days tool called - workshop=%s, services=%s", workshop_id, service_ids
    )
    result = _run_async(
        _executor.execute(
            "get_available_days",
            {"workshop_id": workshop_id, "service_ids": service_ids},
            _user_id,
        )
    )
    return json.dumps(result, ensure_ascii=False)


@tool
def book_appointment(
    workshop_id: str,
    service_ids: list[str],
    date: str,
    user_name: str,
    user_phone: str,
    user_email: str,
    motorcycle_brand: str,
    motorcycle_model: str,
    motorcycle_mileage: int,
    notes: str = "",
) -> str:
    """Agendar una cita en el sistema. Solo llamar cuando el usuario haya confirmado todos los datos.

    Args:
        workshop_id: ID del taller (laureles, palace, oriente)
        service_ids: Lista de IDs de servicios a realizar
        date: Fecha en formato YYYY-MM-DD
        user_name: Nombre completo del cliente
        user_phone: Número de celular del cliente
        user_email: Correo electrónico del cliente
        motorcycle_brand: Marca de la motocicleta
        motorcycle_model: Modelo de la motocicleta
        motorcycle_mileage: Kilometraje actual de la moto
        notes: Novedades o fallas reportadas por el cliente (opcional)

    Returns:
        JSON con los detalles de la cita creada o mensaje de error.
    """
    global _tool_calls
    logger.info("book_appointment tool called - workshop=%s, date=%s", workshop_id, date)
    result = _run_async(
        _executor.execute(
            "book_appointment",
            {
                "workshop_id": workshop_id,
                "service_ids": service_ids,
                "date": date,
                "user_name": user_name,
                "user_phone": user_phone,
                "user_email": user_email,
                "motorcycle_brand": motorcycle_brand,
                "motorcycle_model": motorcycle_model,
                "motorcycle_mileage": motorcycle_mileage,
                "notes": notes,
            },
            _user_id,
        )
    )
    # Mark that book_appointment was actually called
    _tool_calls["book_appointment"] = True
    logger.info("book_appointment tool completed - success=%s", result.get("success", False))
    return json.dumps(result, ensure_ascii=False)


@tool
def get_user_appointments(include_past: bool = False) -> str:
    """Consultar las citas del usuario actual.

    Args:
        include_past: Si es True, incluye también citas pasadas. Por defecto False.

    Returns:
        JSON con la lista de citas del usuario.
    """
    logger.info("get_user_appointments tool called")
    result = _run_async(
        _executor.execute(
            "get_user_appointments",
            {"include_past": include_past},
            _user_id,
        )
    )
    return json.dumps(result, ensure_ascii=False)


@tool
def cancel_appointment(scheduled_date: str = "") -> str:
    """Cancelar o eliminar una cita existente. DEBES llamar esta herramienta cuando el usuario quiera cancelar, eliminar, borrar o quitar una cita.

    Solo se puede cancelar hasta el día anterior a la cita.
    Si el usuario tiene una sola cita, no es necesario especificar la fecha.
    Si tiene varias citas, se debe indicar la fecha de la cita a cancelar en formato YYYY-MM-DD.

    Args:
        scheduled_date: Fecha de la cita a cancelar en formato YYYY-MM-DD (opcional si el usuario solo tiene una cita)

    Returns:
        JSON indicando si la cancelación fue exitosa.
    """
    global _tool_calls
    logger.info("cancel_appointment tool called - scheduled_date=%s", scheduled_date)
    args = {}
    if scheduled_date:
        args["scheduled_date"] = scheduled_date
    result = _run_async(
        _executor.execute(
            "cancel_appointment",
            args,
            _user_id,
        )
    )
    # Mark that cancel_appointment was actually called
    _tool_calls["cancel_appointment"] = True
    logger.info("cancel_appointment tool completed - success=%s", result.get("success", False))
    return json.dumps(result, ensure_ascii=False)


@tool
def update_appointment(
    current_scheduled_date: str = "",
    date: str = "",
    workshop_id: str = "",
    service_ids: list[str] | None = None,
    notes: str = "",
) -> str:
    """Modificar una cita existente. Solo se puede modificar hasta el día anterior a la cita.

    Si el usuario tiene una sola cita, no es necesario especificar current_scheduled_date.
    Si tiene varias citas, se debe indicar la fecha actual de la cita a modificar.
    Solo envía los campos que el usuario quiere cambiar.

    Args:
        current_scheduled_date: Fecha actual de la cita a modificar en formato YYYY-MM-DD (opcional si el usuario solo tiene una cita)
        date: Nueva fecha en formato YYYY-MM-DD (opcional, solo si cambia)
        workshop_id: Nuevo ID de taller (opcional, solo si cambia)
        service_ids: Nueva lista de IDs de servicios (opcional, solo si cambia)
        notes: Nuevas notas o novedades (opcional, solo si cambia)

    Returns:
        JSON con los detalles de la cita actualizada.
    """
    global _tool_calls
    logger.info(
        "update_appointment tool called - current_date=%s, new_date=%s",
        current_scheduled_date,
        date,
    )
    args: dict[str, Any] = {}
    if current_scheduled_date:
        args["current_scheduled_date"] = current_scheduled_date
    if date:
        args["date"] = date
    if workshop_id:
        args["workshop_id"] = workshop_id
    if service_ids:
        args["service_ids"] = service_ids
    if notes:
        args["notes"] = notes

    result = _run_async(_executor.execute("update_appointment", args, _user_id))
    # Mark that update_appointment was actually called
    _tool_calls["update_appointment"] = True
    logger.info("update_appointment tool completed - success=%s", result.get("success", False))
    return json.dumps(result, ensure_ascii=False)
