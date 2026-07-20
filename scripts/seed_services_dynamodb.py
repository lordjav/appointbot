"""Seed script to create services in DynamoDB."""

import json
import logging

import boto3

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

TABLE_NAME = "appointbot-staging"
AWS_PROFILE = "example-services"
AWS_REGION = "us-east-1"

SERVICES = [
    # Revisiones por kilometraje
    # Revisión 500 km – 60 min
    {
        "id": "review_500",
        "name": "Revisión 500 km",
        "description": "Revisión inicial de los primeros 500 km",
        "type": "revision",
        "duration_default": 60,
        "exceptions": [],
        "active": True,
    },
    # Revisiones preventivas (200 min)
    {
        "id": "review_5000",
        "name": "Revisión 5.000 km",
        "description": "Revisión preventiva de 5.000 km",
        "type": "revision",
        "duration_default": 200,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "review_15000",
        "name": "Revisión 15.000 km",
        "description": "Revisión preventiva de 15.000 km",
        "type": "revision",
        "duration_default": 200,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "review_25000",
        "name": "Revisión 25.000 km",
        "description": "Revisión preventiva de 25.000 km",
        "type": "revision",
        "duration_default": 200,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "review_35000",
        "name": "Revisión 35.000 km",
        "description": "Revisión preventiva de 35.000 km",
        "type": "revision",
        "duration_default": 200,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "review_45000",
        "name": "Revisión 45.000 km",
        "description": "Revisión preventiva de 45.000 km",
        "type": "revision",
        "duration_default": 200,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "review_55000",
        "name": "Revisión 55.000 km",
        "description": "Revisión preventiva de 55.000 km",
        "type": "revision",
        "duration_default": 200,
        "exceptions": [],
        "active": True,
    },
    # Revisiones mayores (360 min)
    {
        "id": "review_10000",
        "name": "Revisión 10.000 km",
        "description": "Revisión mayor de 10.000 km",
        "type": "revision",
        "duration_default": 360,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "review_30000",
        "name": "Revisión 30.000 km",
        "description": "Revisión mayor de 30.000 km",
        "type": "revision",
        "duration_default": 360,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "review_50000",
        "name": "Revisión 50.000 km",
        "description": "Revisión mayor de 50.000 km",
        "type": "revision",
        "duration_default": 360,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "review_70000",
        "name": "Revisión 70.000 km",
        "description": "Revisión mayor de 70.000 km",
        "type": "revision",
        "duration_default": 360,
        "exceptions": [],
        "active": True,
    },
    # Revisiones tipo 20 (480 min)
    {
        "id": "review_20000",
        "name": "Revisión 20.000 km",
        "description": "Revisión tipo 20 de 20.000 km",
        "type": "revision",
        "duration_default": 480,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "review_40000",
        "name": "Revisión 40.000 km",
        "description": "Revisión tipo 20 de 40.000 km",
        "type": "revision",
        "duration_default": 480,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "review_60000",
        "name": "Revisión 60.000 km",
        "description": "Revisión tipo 20 de 60.000 km",
        "type": "revision",
        "duration_default": 480,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "review_80000",
        "name": "Revisión 80.000 km",
        "description": "Revisión tipo 20 de 80.000 km",
        "type": "revision",
        "duration_default": 480,
        "exceptions": [],
        "active": True,
    },
    # Servicios adicionales
    {
        "id": "warranty_inspection",
        "name": "Inspección por garantía",
        "description": "Inspección de la motocicleta por garantía del fabricante",
        "type": "inspection",
        "duration_default": 60,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "travel_inspection",
        "name": "Inspección de viaje",
        "description": "Inspección pre-viaje de la motocicleta",
        "type": "inspection",
        "duration_default": 90,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "preventive_maintenance",
        "name": "Mantenimiento preventivo",
        "description": "Mantenimiento preventivo general de la motocicleta",
        "type": "maintenance",
        "duration_default": 200,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "general_service",
        "name": "Servicio general",
        "description": "Servicio general completo de la motocicleta",
        "type": "maintenance",
        "duration_default": 480,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "diagnosis",
        "name": "Diagnóstico",
        "description": "Diagnóstico de fallas o novedades de la motocicleta",
        "type": "diagnosis",
        "duration_default": 60,
        "exceptions": [],
        "active": True,
    },
    # Servicios rápidos (90 min)
    {
        "id": "battery_replacement",
        "name": "Cambio de batería",
        "description": "Cambio de batería de la motocicleta",
        "type": "quick",
        "duration_default": 90,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "drive_kit_replacement",
        "name": "Cambio de kit de arrastre",
        "description": "Cambio del kit de arrastre de la motocicleta",
        "type": "quick",
        "duration_default": 90,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "steering_bearings_replacement",
        "name": "Cambio de cuñas de dirección",
        "description": "Cambio de las cuñas de dirección de la motocicleta",
        "type": "quick",
        "duration_default": 90,
        "exceptions": [],
        "active": True,
    },
    {
        "id": "accessories_installation",
        "name": "Instalación de accesorios",
        "description": "Instalación de accesorios en la motocicleta",
        "type": "quick",
        "duration_default": 90,
        "exceptions": [],
        "active": True,
    },
    # Cambio de llantas – solo en Riverside
    {
        "id": "tire_replacement",
        "name": "Cambio de llantas",
        "description": "Cambio de llantas de la motocicleta. Solo disponible en Riverside.",
        "type": "quick",
        "duration_default": 90,
        "exceptions": [
            {"workshop_id": "laureles", "available": False},
            {"workshop_id": "oriente", "available": False},
        ],
        "active": True,
    },
]


def main() -> None:
    """Seed services into DynamoDB."""
    logger.info("🚀 Starting DynamoDB service seed...")
    logger.info("   Table: %s", TABLE_NAME)
    logger.info("   Profile: %s", AWS_PROFILE)

    session = boto3.Session(profile_name=AWS_PROFILE, region_name=AWS_REGION)
    dynamodb = session.resource("dynamodb")
    table = dynamodb.Table(TABLE_NAME)

    logger.info("   Connected to DynamoDB\n")

    for svc in SERVICES:
        item = dict(svc)
        item["PK"] = "SERVICE"
        item["SK"] = svc["id"]

        table.put_item(Item=item)

        exc_info = ""
        if svc.get("exceptions"):
            exc_info = (
                f" ⚠️  (no disponible en: {', '.join(e['workshop_id'] for e in svc['exceptions'])})"
            )

        logger.info(
            "✅ %s | %d min | tipo=%s%s",
            svc["name"],
            svc["duration_default"],
            svc["type"],
            exc_info,
        )

    # Also save the JSON file for reference
    all_items = []
    for svc in SERVICES:
        item = dict(svc)
        item["PK"] = "SERVICE"
        item["SK"] = svc["id"]
        all_items.append(item)

    with open("services_dynamodb_items.json", "w") as f:
        json.dump(all_items, f, indent=2, ensure_ascii=False)

    logger.info("\n✅ Seed complete! %d services created.", len(SERVICES))


if __name__ == "__main__":
    main()
