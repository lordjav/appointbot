#!/usr/bin/env python3
"""Run guided WhatsApp webhook simulations against the development Lambda."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx


@dataclass(frozen=True)
class Settings:
    function_name: str
    function_url: str
    aws_profile: str
    aws_region: str
    graph_api_base: str
    tunnel_api_base: str
    meta_phone_number_id: str
    waba_id: str
    display_phone_number: str
    fake_number_prefix: str
    conversation_count: int
    max_user_messages: int


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'")
        if key and key not in os.environ:
            os.environ[key] = value


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def env_int(name: str, default: int) -> int:
    raw_value = os.getenv(name, str(default)).strip()
    try:
        return int(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer, got: {raw_value}") from exc


def load_settings() -> Settings:
    load_dotenv(Path.cwd() / ".env")

    return Settings(
        function_name=require_env("APPOINTBOT_TEST_FUNCTION_NAME"),
        function_url=require_env("APPOINTBOT_TEST_FUNCTION_URL"),
        aws_profile=require_env("APPOINTBOT_TEST_AWS_PROFILE"),
        aws_region=require_env("APPOINTBOT_TEST_AWS_REGION"),
        graph_api_base=require_env("APPOINTBOT_TEST_GRAPH_API_BASE"),
        tunnel_api_base=require_env("APPOINTBOT_TEST_TUNNEL_API_BASE"),
        meta_phone_number_id=require_env("APPOINTBOT_TEST_META_PHONE_NUMBER_ID"),
        waba_id=require_env("APPOINTBOT_TEST_WABA_ID"),
        display_phone_number=require_env("APPOINTBOT_TEST_DISPLAY_PHONE_NUMBER"),
        fake_number_prefix=require_env("APPOINTBOT_TEST_FAKE_NUMBER_PREFIX"),
        conversation_count=env_int("APPOINTBOT_TEST_CONVERSATION_COUNT", 6),
        max_user_messages=env_int("APPOINTBOT_TEST_MAX_USER_MESSAGES", 12),
    )


@dataclass(frozen=True)
class Profile:
    number: str
    objective: str
    style: str
    workshop: str
    service_kind: str
    service_label: str
    name: str
    email: str
    brand: str
    model: str
    mileage: int
    issue: str = ""


@dataclass
class ConversationState:
    profile: Profile
    phase: str
    user_messages_sent: int = 0
    completed: bool = False
    setup_completed: bool = False
    reformulations: int = 0
    incomplete_details_sent: bool = False
    last_user_message: str = ""


@dataclass
class MockMetaMessage:
    to: str
    body: str
    payload: dict[str, Any]
    path: str


class MockMetaState:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._messages: list[MockMetaMessage] = []

    def add(self, message: MockMetaMessage) -> None:
        with self._condition:
            self._messages.append(message)
            self._condition.notify_all()

    def wait_for(
        self, to: str, start_index: int, timeout_seconds: float
    ) -> tuple[int, MockMetaMessage]:
        deadline = time.monotonic() + timeout_seconds
        with self._condition:
            while True:
                for index in range(start_index, len(self._messages)):
                    message = self._messages[index]
                    if message.to == to:
                        return index + 1, message

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"No outbound WhatsApp message received for {to}")
                self._condition.wait(remaining)


def make_mock_handler(state: MockMetaState) -> type[BaseHTTPRequestHandler]:
    class MockMetaHandler(BaseHTTPRequestHandler):
        server_version = "MockMeta/1.0"

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            length = int(self.headers.get("content-length", "0"))
            raw_body = self.rfile.read(length).decode("utf-8")
            try:
                payload = json.loads(raw_body) if raw_body else {}
            except json.JSONDecodeError:
                self._send_json(400, {"error": {"message": "Invalid JSON"}})
                return

            recipient = payload.get("to", "")
            body = ""
            if payload.get("type") == "text":
                body = payload.get("text", {}).get("body", "")

            if recipient and body:
                state.add(
                    MockMetaMessage(
                        to=recipient,
                        body=body,
                        payload=payload,
                        path=self.path,
                    )
                )
                print(f"\nBOT -> {recipient}: {body}\n", flush=True)
            else:
                print(f"\nMOCK META <- {self.path}: {raw_body}\n", flush=True)

            message_id = f"wamid.mock.{uuid.uuid4().hex}"
            self._send_json(
                200,
                {
                    "messaging_product": "whatsapp",
                    "contacts": [{"input": recipient, "wa_id": recipient}],
                    "messages": [{"id": message_id}],
                },
            )

        def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return MockMetaHandler


def aws_json(args: list[str], settings: Settings) -> dict[str, Any]:
    completed = subprocess.run(
        [
            "aws",
            *args,
            "--profile",
            settings.aws_profile,
            "--region",
            settings.aws_region,
            "--output",
            "json",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def get_lambda_configuration(settings: Settings) -> dict[str, Any]:
    return aws_json(
        ["lambda", "get-function-configuration", "--function-name", settings.function_name],
        settings,
    )


def update_lambda_environment(
    variables: dict[str, str], revision_id: str, settings: Settings
) -> None:
    subprocess.run(
        [
            "aws",
            "lambda",
            "update-function-configuration",
            "--function-name",
            settings.function_name,
            "--environment",
            json.dumps({"Variables": variables}, separators=(",", ":")),
            "--revision-id",
            revision_id,
            "--profile",
            settings.aws_profile,
            "--region",
            settings.aws_region,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    wait_for_lambda_update(settings)


def wait_for_lambda_update(settings: Settings) -> None:
    subprocess.run(
        [
            "aws",
            "lambda",
            "wait",
            "function-updated",
            "--function-name",
            settings.function_name,
            "--profile",
            settings.aws_profile,
            "--region",
            settings.aws_region,
        ],
        check=True,
    )


def start_mock_meta_server(port: int) -> tuple[ThreadingHTTPServer, MockMetaState]:
    state = MockMetaState()
    server = ThreadingHTTPServer(("0.0.0.0", port), make_mock_handler(state))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"Mock Meta escuchando en http://0.0.0.0:{port}", flush=True)
    return server, state


def sign_payload(body: str, app_secret: str) -> str:
    digest = hmac.new(app_secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def make_webhook_body(settings: Settings, profile: Profile, message_text: str) -> str:
    message_id = f"wamid.sim.{profile.number}.{int(time.time())}.{uuid.uuid4().hex}"
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": settings.waba_id,
                "changes": [
                    {
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": settings.display_phone_number,
                                "phone_number_id": settings.meta_phone_number_id,
                            },
                            "contacts": [
                                {
                                    "profile": {"name": profile.name},
                                    "wa_id": profile.number,
                                    "user_id": f"SIM.{profile.number}",
                                }
                            ],
                            "messages": [
                                {
                                    "from": profile.number,
                                    "from_user_id": f"SIM.{profile.number}",
                                    "id": message_id,
                                    "timestamp": str(int(time.time())),
                                    "text": {"body": message_text},
                                    "type": "text",
                                }
                            ],
                        },
                        "field": "messages",
                    }
                ],
            }
        ],
    }
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def send_user_message(
    client: httpx.Client,
    settings: Settings,
    app_secret: str,
    state: ConversationState,
    text: str,
) -> None:
    state.user_messages_sent += 1
    state.last_user_message = text
    print(f"USER {state.profile.number} -> BOT: {text}", flush=True)

    body = make_webhook_body(settings, state.profile, text)
    response = client.post(
        settings.function_url,
        content=body,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "facebookexternalua",
            "Accept": "*/*",
            "X-Hub-Signature-256": sign_payload(body, app_secret),
        },
    )
    print(f"Lambda HTTP {response.status_code}: {response.text}", flush=True)
    response.raise_for_status()


def contains_any(text: str, patterns: list[str]) -> bool:
    lowered = text.lower()
    return any(pattern in lowered for pattern in patterns)


def includes_date_option(text: str) -> bool:
    lowered = text.lower()
    has_availability_phrase = contains_any(
        lowered,
        ["días disponibles", "dias disponibles", "fechas disponibles", "días que puedes elegir"],
    )
    has_day_name = contains_any(
        lowered,
        ["lunes", "martes", "miércoles", "miercoles", "jueves", "viernes", "sábado", "sabado"],
    )
    asks_for_choice = contains_any(
        lowered,
        [
            "cuál",
            "cual",
            "prefieres",
            "elige",
            "conviene",
            "opción",
            "opcion",
            "dime cuál",
            "dime cual",
        ],
    )
    return has_day_name and (has_availability_phrase or asks_for_choice)


def is_success(state: ConversationState, bot_text: str) -> bool:
    text = bot_text.lower()
    if state.phase == "booking" and state.profile.objective == "schedule":
        return contains_any(
            text,
            [
                "cita ha sido agendada",
                "cita fue agendada",
                "he agendado",
                "cita ha sido confirmada",
                "confirmada exitosamente",
                "tu cita está confirmada",
            ],
        )
    if state.phase == "edit":
        return contains_any(
            text,
            [
                "cita ha sido reagendada",
                "cita fue reagendada",
                "cita ha sido reprogramada",
                "cita fue reprogramada",
                "cita ha sido modificada",
                "cita fue modificada",
                "he cambiado tu cita",
                "he reagendado tu cita",
                "he reprogramado tu cita",
            ],
        )
    if state.phase == "cancel":
        return contains_any(
            text,
            [
                "cita ha sido cancelada",
                "cita fue cancelada",
                "cancelada exitosamente",
                "he cancelado tu cita",
                "tu cita está cancelada",
            ],
        )
    return False


def booking_is_complete(bot_text: str) -> bool:
    return contains_any(
        bot_text,
        [
            "cita ha sido agendada",
            "cita fue agendada",
            "he agendado",
            "cita ha sido confirmada",
            "confirmada exitosamente",
            "tu cita está confirmada",
        ],
    )


def initial_message(profile: Profile) -> str:
    if profile.objective == "schedule":
        if profile.style == "cooperativo":
            return "Hola, quiero agendar una cita para mi moto."
        return "Hola, necesito una cita, pero no tengo claro qué datos necesitas."

    if profile.objective == "edit":
        return "Hola, quiero agendar una cita para luego cambiar la fecha si es necesario."

    return "Hola, quiero agendar una cita para luego cancelarla si no puedo asistir."


def workshop_name(workshop_id: str) -> str:
    return {
        "laureles": "Downtown",
        "palace": "Riverside",
        "oriente": "Oriente",
    }[workshop_id]


def full_details(profile: Profile) -> str:
    issue_line = (
        f"La novedad es: {profile.issue}."
        if profile.issue
        else "No tiene novedades ni fallas adicionales."
    )
    return (
        f"La moto es {profile.brand} {profile.model}, tiene {profile.mileage} km. "
        f"{issue_line} Mi nombre es {profile.name}, mi celular es {profile.number} "
        f"y mi correo es {profile.email}."
    )


def incomplete_details(profile: Profile) -> str:
    if profile.service_kind == "warranty":
        return (
            f"Es una {profile.brand} {profile.model}. Tiene una falla: {profile.issue}. "
            f"Mi nombre es {profile.name}."
        )
    return (
        f"Es una {profile.brand} {profile.model}. Tiene {profile.mileage} km. "
        f"Mi nombre es {profile.name}."
    )


def choose_next_user_message(state: ConversationState, bot_text: str) -> str | None:
    profile = state.profile
    text = bot_text.lower()

    if (
        booking_is_complete(bot_text)
        and state.phase == "booking"
        and profile.objective != "schedule"
    ):
        state.setup_completed = True
        state.phase = "edit" if profile.objective == "edit" else "cancel"
        if state.phase == "edit":
            if profile.style == "cooperativo":
                return "Quiero cambiar la fecha de mi cita para otra fecha disponible."
            return "Necesito cambiar mi cita."
        if profile.style == "cooperativo":
            return "Quiero cancelar mi cita."
        return "Necesito cancelar una cita."

    if state.phase == "cancel" and contains_any(text, ["responde sí", "responde si"]):
        return "Sí, cancélala."

    if "todo correcto" in text or "responde sí" in text or "responde si" in text:
        return "Sí, todo correcto."

    if includes_date_option(text):
        return "La primera opción está bien."

    if "para qué día" in text or "para que día" in text:
        return "Para la primera fecha disponible que tengas."

    if "taller" in text and contains_any(
        text,
        [
            "en cuál",
            "en cual",
            "cuál taller",
            "cual taller",
            "qué taller",
            "que taller",
        ],
    ):
        return f"Prefiero el taller {workshop_name(profile.workshop)}."

    if (
        contains_any(text, ["garantía", "garantia"])
        and "kilometraje" in text
        and not contains_any(text, ["novedad", "falla presenta"])
    ):
        if profile.service_kind == "warranty":
            return "Quiero inspección por garantía."
        return f"Quiero {profile.service_label}, no inspección por garantía."

    if contains_any(text, ["servicio", "tipo de cita", "qué necesitas", "que necesitas"]):
        if profile.issue and profile.service_kind == "mileage":
            return (
                f"Necesito {profile.service_label} y además revisar esta novedad: {profile.issue}."
            )
        return f"Necesito {profile.service_label}."

    if contains_any(
        text,
        [
            "marca",
            "modelo",
            "kilometraje actual",
            "kilómetros tiene",
            "kilometros tiene",
            "correo",
            "celular",
            "nombre",
            "datos",
            "novedad",
            "falla presenta",
            "falla",
        ],
    ):
        if profile.style == "incompleto" and not state.incomplete_details_sent:
            state.incomplete_details_sent = True
            return incomplete_details(profile)
        return full_details(profile)

    if contains_any(text, ["taller", "sede", "ubicación", "ubicacion"]):
        return f"Prefiero el taller {workshop_name(profile.workshop)}."

    if state.phase == "edit" and contains_any(text, ["citas pendientes", "cuál quieres modificar"]):
        return "La primera cita."

    if state.phase == "cancel" and contains_any(
        text, ["citas pendientes", "cuál quieres cancelar"]
    ):
        return "La primera cita."

    if contains_any(text, ["no pude", "no entend", "problema técnico", "intenta de nuevo"]):
        if state.reformulations < 2:
            state.reformulations += 1
            return state.last_user_message
        return None

    if state.reformulations < 2:
        state.reformulations += 1
        if state.phase == "edit":
            return "Quiero reagendar mi cita y escoger una fecha disponible."
        if state.phase == "cancel":
            return "Quiero cancelar mi cita pendiente."
        return full_details(profile)

    return None


def fake_number(settings: Settings, index: int) -> str:
    return f"{settings.fake_number_prefix}{index:02d}"


def build_profiles(settings: Settings) -> list[Profile]:
    profiles = [
        Profile(
            number=fake_number(settings, 1),
            objective="schedule",
            style="cooperativo",
            workshop="laureles",
            service_kind="mileage",
            service_label="revisión de 5.000 km",
            name="Usuario Agenda Uno",
            email="usuario.agenda.uno@appointbot-test.invalid",
            brand="Royal Enfield",
            model="Himalayan 450",
            mileage=5100,
        ),
        Profile(
            number=fake_number(settings, 2),
            objective="schedule",
            style="incompleto",
            workshop="palace",
            service_kind="warranty",
            service_label="inspección por garantía",
            name="Usuario Agenda Dos",
            email="usuario.agenda.dos@appointbot-test.invalid",
            brand="Yamaha",
            model="MT-03",
            mileage=3200,
            issue="el testigo de motor queda encendido después de arrancar",
        ),
        Profile(
            number=fake_number(settings, 3),
            objective="edit",
            style="cooperativo",
            workshop="oriente",
            service_kind="mileage",
            service_label="revisión de 15.000 km",
            name="Usuario Edita Uno",
            email="usuario.edita.uno@appointbot-test.invalid",
            brand="Royal Enfield",
            model="Classic 350",
            mileage=15120,
        ),
        Profile(
            number=fake_number(settings, 4),
            objective="edit",
            style="incompleto",
            workshop="laureles",
            service_kind="warranty",
            service_label="inspección por garantía",
            name="Usuario Edita Dos",
            email="usuario.edita.dos@appointbot-test.invalid",
            brand="Royal Enfield",
            model="Meteor 350",
            mileage=7400,
            issue="se escucha un golpe seco en la suspensión delantera",
        ),
        Profile(
            number=fake_number(settings, 5),
            objective="cancel",
            style="cooperativo",
            workshop="palace",
            service_kind="mileage",
            service_label="revisión de 30.000 km",
            name="Usuario Cancela Uno",
            email="usuario.cancela.uno@appointbot-test.invalid",
            brand="Bajaj",
            model="Dominar 400",
            mileage=30200,
            issue="la moto hace ruido al frenar",
        ),
        Profile(
            number=fake_number(settings, 6),
            objective="cancel",
            style="incompleto",
            workshop="oriente",
            service_kind="warranty",
            service_label="inspección por garantía",
            name="Usuario Cancela Dos",
            email="usuario.cancela.dos@appointbot-test.invalid",
            brand="Royal Enfield",
            model="Interceptor 650",
            mileage=8800,
            issue="pierde aceite debajo del motor",
        ),
    ]
    if settings.conversation_count < 1 or settings.conversation_count > len(profiles):
        raise RuntimeError(
            f"APPOINTBOT_TEST_CONVERSATION_COUNT must be between 1 and {len(profiles)}"
        )
    return profiles[: settings.conversation_count]


def run_conversation(
    client: httpx.Client,
    settings: Settings,
    app_secret: str,
    mock_state: MockMetaState,
    profile: Profile,
    outbound_timeout: float,
) -> bool:
    state = ConversationState(profile=profile, phase="booking")
    cursor = 0
    print(
        f"\n=== Conversación {profile.number}: {profile.objective} / {profile.style} ===",
        flush=True,
    )

    next_message: str | None = initial_message(profile)
    while next_message and state.user_messages_sent < settings.max_user_messages:
        send_user_message(client, settings, app_secret, state, next_message)
        cursor, outbound = mock_state.wait_for(profile.number, cursor, outbound_timeout)

        if is_success(state, outbound.body):
            state.completed = True
            break

        next_message = choose_next_user_message(state, outbound.body)

    if not state.completed:
        print(f"Resultado {profile.number}: INCOMPLETO", flush=True)
        return False

    print(f"Resultado {profile.number}: COMPLETADO", flush=True)
    return True


def install_signal_handlers(stop_event: threading.Event) -> None:
    def _handler(signum: int, _frame: Any) -> None:
        print(f"\nSeñal recibida ({signum}); restaurando configuración...", flush=True)
        stop_event.set()
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, _handler)
    signal.signal(signal.SIGTERM, _handler)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--tunnel-api-base")
    parser.add_argument("--conversation-count", type=int)
    parser.add_argument("--outbound-timeout", type=float, default=180.0)
    parser.add_argument(
        "--dry-run", action="store_true", help="Do not update Lambda or send webhooks."
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = load_settings()
    if args.tunnel_api_base:
        settings = replace(settings, tunnel_api_base=args.tunnel_api_base)
    if args.conversation_count:
        settings = replace(settings, conversation_count=args.conversation_count)
    profiles = build_profiles(settings)

    if args.dry_run:
        print("Dry run: perfiles configurados:")
        for profile in profiles:
            print(f"- {profile.number}: {profile.objective} / {profile.style}")
        return 0

    stop_event = threading.Event()
    install_signal_handlers(stop_event)

    server: ThreadingHTTPServer | None = None
    original_env: dict[str, str] | None = None
    original_meta_base: str | None = None
    changed_lambda = False
    completed_numbers: list[str] = []
    failed_numbers: list[str] = []

    try:
        server, mock_state = start_mock_meta_server(args.port)

        configuration = get_lambda_configuration(settings)
        original_env = dict(configuration.get("Environment", {}).get("Variables", {}))
        revision_id = configuration["RevisionId"]
        original_meta_base = original_env.get("META_WHATSAPP_API_BASE", "")
        app_secret = original_env.get("META_APP_SECRET", "")

        if not app_secret:
            raise RuntimeError("META_APP_SECRET is missing from Lambda environment")

        if original_meta_base.rstrip("/") != settings.graph_api_base.rstrip("/"):
            raise RuntimeError(
                "META_WHATSAPP_API_BASE is not pointing to Graph real. "
                f"Current value: {original_meta_base}"
            )

        print(f"Actualizando META_WHATSAPP_API_BASE -> {settings.tunnel_api_base}", flush=True)
        updated_env = dict(original_env)
        updated_env["META_WHATSAPP_API_BASE"] = settings.tunnel_api_base.rstrip("/")
        update_lambda_environment(updated_env, revision_id, settings)
        changed_lambda = True

        with httpx.Client(timeout=180.0) as client:
            for profile in profiles:
                try:
                    ok = run_conversation(
                        client=client,
                        settings=settings,
                        app_secret=app_secret,
                        mock_state=mock_state,
                        profile=profile,
                        outbound_timeout=args.outbound_timeout,
                    )
                    if ok:
                        completed_numbers.append(profile.number)
                    else:
                        failed_numbers.append(profile.number)
                except Exception as exc:
                    failed_numbers.append(profile.number)
                    print(f"Resultado {profile.number}: ERROR - {exc}", flush=True)

        return 0 if not failed_numbers else 2

    finally:
        if changed_lambda and original_env is not None:
            try:
                print(f"Restaurando META_WHATSAPP_API_BASE -> {original_meta_base}", flush=True)
                latest = get_lambda_configuration(settings)
                update_lambda_environment(original_env, latest["RevisionId"], settings)
                print("Lambda restaurada.", flush=True)
            except Exception as exc:
                print(f"ERROR restaurando Lambda: {exc}", file=sys.stderr, flush=True)

        if server is not None:
            server.shutdown()
            server.server_close()
            print("Mock Meta apagado.", flush=True)

        print("\nNúmeros fake usados:")
        for profile in profiles:
            print(profile.number)


if __name__ == "__main__":
    raise SystemExit(main())
