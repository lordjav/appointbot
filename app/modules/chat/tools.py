"""Tool definitions for Vertex AI function calling."""

from vertexai.generative_models import FunctionDeclaration, Tool

# Tool declarations for booking operations
get_workshops_func = FunctionDeclaration(
    name="get_workshops",
    description="Obtiene la lista de talleres disponibles con sus direcciones, teléfonos y si aceptan todas las marcas de motos.",
    parameters={
        "type": "object",
        "properties": {},
        "required": [],
    },
)

get_services_func = FunctionDeclaration(
    name="get_services",
    description="Obtiene la lista de servicios disponibles (revisiones por kilometraje, diagnóstico, cambio de llantas, etc.) con sus duraciones.",
    parameters={
        "type": "object",
        "properties": {},
        "required": [],
    },
)

get_available_days_func = FunctionDeclaration(
    name="get_available_days",
    description=(
        "Obtiene los días disponibles para agendar una cita en un taller para uno o más servicios. "
        "Retorna hasta 3 fechas disponibles con el día de la semana ya calculado. "
        "Excluye automáticamente domingos y festivos colombianos. "
        "Usa start_from_date para buscar disponibilidad a partir de una fecha específica (ej: próxima semana). "
        "IMPORTANTE: Si el cliente necesita múltiples servicios (ej: revisión + diagnóstico), pasa todos los IDs "
        "para que el sistema calcule la disponibilidad basada en la duración TOTAL. "
        "La respuesta incluye 'date' (YYYY-MM-DD) y 'formatted' (ej: 'Sábado 4 de Abril') - "
        "USA SIEMPRE el campo 'formatted' para mostrar las fechas al usuario, ya que contiene el día de la semana correcto."
    ),
    parameters={
        "type": "object",
        "properties": {
            "workshop_id": {
                "type": "string",
                "description": "ID del taller (ej: 'laureles', 'palace', 'oriente')",
            },
            "service_ids": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Lista de IDs de servicios para calcular la duración total (ej: ['review_30000', 'diagnosis'])",
            },
            "start_from_date": {
                "type": "string",
                "description": (
                    "Fecha desde la cual buscar disponibilidad (formato YYYY-MM-DD). "
                    "Usa este parámetro cuando el usuario quiera fechas de la próxima semana o más adelante. "
                    "Si no se especifica, busca desde mañana."
                ),
            },
        },
        "required": ["workshop_id", "service_ids"],
    },
)

book_appointment_func = FunctionDeclaration(
    name="book_appointment",
    description="Reserva una cita para servicios de moto. Usa esto cuando el usuario confirme que quiere agendar una cita con todos los datos necesarios.",
    parameters={
        "type": "object",
        "properties": {
            "workshop_id": {
                "type": "string",
                "description": "ID del taller donde se hará la cita",
            },
            "service_ids": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Lista de IDs de servicios a realizar",
            },
            "date": {
                "type": "string",
                "description": "Fecha de la cita en formato YYYY-MM-DD",
            },
            "user_name": {
                "type": "string",
                "description": "Nombre completo del cliente",
            },
            "user_phone": {
                "type": "string",
                "description": "Número de celular del cliente",
            },
            "user_email": {
                "type": "string",
                "description": "Correo electrónico del cliente",
            },
            "motorcycle_brand": {
                "type": "string",
                "description": "Marca de la motocicleta (ej: Royal Enfield, Honda, Yamaha)",
            },
            "motorcycle_model": {
                "type": "string",
                "description": "Modelo de la motocicleta (ej: Himalayan, Continental GT)",
            },
            "motorcycle_mileage": {
                "type": "integer",
                "description": "Kilometraje actual de la motocicleta",
            },
            "notes": {
                "type": "string",
                "description": "Novedades o fallas reportadas por el cliente (opcional)",
            },
        },
        "required": [
            "workshop_id",
            "service_ids",
            "date",
            "user_name",
            "user_phone",
            "user_email",
            "motorcycle_brand",
            "motorcycle_model",
            "motorcycle_mileage",
        ],
    },
)

get_user_appointments_func = FunctionDeclaration(
    name="get_user_appointments",
    description="Obtiene las citas pendientes del usuario. Usa esto cuando el usuario pregunte por sus citas o quiera ver su agenda.",
    parameters={
        "type": "object",
        "properties": {
            "include_past": {
                "type": "boolean",
                "description": "Si incluir citas pasadas (por defecto false)",
            },
        },
        "required": [],
    },
)

cancel_appointment_func = FunctionDeclaration(
    name="cancel_appointment",
    description=(
        "Cancela una cita existente. Solo se puede cancelar hasta el día anterior a la cita. "
        "Puedes identificar la cita por su fecha (scheduled_date) o dejar que el sistema la encuentre automáticamente "
        "si el usuario solo tiene una cita pendiente. NO pidas el ID de la cita al usuario."
    ),
    parameters={
        "type": "object",
        "properties": {
            "scheduled_date": {
                "type": "string",
                "description": "Fecha de la cita a cancelar en formato YYYY-MM-DD (opcional si el usuario solo tiene una cita)",
            },
        },
        "required": [],
    },
)

update_appointment_func = FunctionDeclaration(
    name="update_appointment",
    description=(
        "Actualiza una cita existente. Solo se puede modificar hasta el día anterior a la cita. "
        "Permite cambiar fecha, taller o servicios. Solo envía los campos que el usuario quiere cambiar. "
        "Puedes identificar la cita por su fecha actual (current_scheduled_date) o dejar que el sistema la encuentre "
        "automáticamente si el usuario solo tiene una cita pendiente. NO pidas el ID de la cita al usuario."
    ),
    parameters={
        "type": "object",
        "properties": {
            "current_scheduled_date": {
                "type": "string",
                "description": "Fecha actual de la cita a modificar en formato YYYY-MM-DD (opcional si el usuario solo tiene una cita)",
            },
            "date": {
                "type": "string",
                "description": "Nueva fecha en formato YYYY-MM-DD (opcional, solo si cambia)",
            },
            "workshop_id": {
                "type": "string",
                "description": "Nuevo ID del taller (opcional, solo si cambia)",
            },
            "service_ids": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Nueva lista de IDs de servicios (opcional, solo si cambia)",
            },
            "notes": {
                "type": "string",
                "description": "Nuevas notas adicionales (opcional, solo si cambia)",
            },
        },
        "required": [],
    },
)

# Create the Tool object with all function declarations
booking_tools = Tool(
    function_declarations=[
        get_workshops_func,
        get_services_func,
        get_available_days_func,
        book_appointment_func,
        get_user_appointments_func,
        cancel_appointment_func,
        update_appointment_func,
    ]
)
