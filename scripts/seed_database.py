"""Database seed script for initializing Firestore with workshops and services."""

import asyncio
import json
import logging
import sys
from datetime import time
from decimal import Decimal
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.config import get_settings
from app.models.service import Service
from app.models.workshop import Mechanic, Workshop, WorkshopSchedule
from app.modules.database.client import FirestoreClient
from app.modules.database.services import ServiceRepository
from app.modules.database.workshops import WorkshopRepository

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def load_calendars() -> dict[str, str]:
    """Load calendar IDs from calendars-dev.json."""
    calendars_file = Path(__file__).parent.parent / "calendars-dev.json"

    if not calendars_file.exists():
        logger.error("calendars-dev.json not found at %s", calendars_file)
        sys.exit(1)

    with open(calendars_file) as f:
        data = json.load(f)

    # Convert list of dicts to single dict
    calendars = {}
    for item in data.get("calendars", []):
        calendars.update(item)

    logger.info("Loaded %d calendars from calendars-dev.json", len(calendars))
    return calendars


def get_default_schedule() -> list[WorkshopSchedule]:
    """Get default weekly schedule (Mon-Sat, 8am-6pm, lunch 12-1pm)."""
    days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]
    schedule = []

    for day in days:
        schedule.append(
            WorkshopSchedule(
                day=day,
                open_time=time(8, 0),
                close_time=time(18, 0),
                lunch_start=time(12, 0),
                lunch_end=time(13, 0),
                is_closed=False,
            )
        )

    # Sunday closed
    schedule.append(
        WorkshopSchedule(
            day="sunday",
            open_time=time(8, 0),
            close_time=time(18, 0),
            is_closed=True,
        )
    )

    return schedule


def create_workshops(calendars: dict[str, str]) -> list[Workshop]:
    """Create workshop entities using calendar IDs."""
    workshops = []

    # Example Services Downtown
    if "laureles" in calendars:
        workshops.append(
            Workshop(
                id="laureles",
                name="Example Services Downtown",
                google_calendar_id=calendars["laureles"],
                address="Calle 33 #76-50, Downtown, Example City",
                phone="+57 300 123 4567",
                mechanics=[
                    Mechanic(id="mech-lau-1", name="Carlos Gómez", specialties=["honda", "yamaha"]),
                    Mechanic(
                        id="mech-lau-2", name="Andrés López", specialties=["suzuki", "kawasaki"]
                    ),
                ],
                schedule=get_default_schedule(),
                brands=["Honda", "Yamaha", "Suzuki", "Kawasaki"],
                max_concurrent_appointments=2,
                active=True,
            )
        )

    # Example Services Riverside
    if "palace" in calendars:
        workshops.append(
            Workshop(
                id="palace",
                name="Example Services Riverside",
                google_calendar_id=calendars["palace"],
                address="Carrera 43A #1Sur-100, El Poblado, Example City",
                phone="+57 300 234 5678",
                mechanics=[
                    Mechanic(
                        id="mech-pal-1", name="Miguel Rodríguez", specialties=["bmw", "ducati"]
                    ),
                    Mechanic(id="mech-pal-2", name="Juan Martínez", specialties=["ktm", "triumph"]),
                ],
                schedule=get_default_schedule(),
                brands=["BMW", "Ducati", "KTM", "Triumph"],
                max_concurrent_appointments=2,
                active=True,
            )
        )

    # Taller Oriente
    if "oriente" in calendars:
        workshops.append(
            Workshop(
                id="oriente",
                name="Taller Oriente",
                google_calendar_id=calendars["oriente"],
                address="Calle 45 #79-23, Robledo, Example City",
                phone="+57 300 345 6789",
                mechanics=[
                    Mechanic(id="mech-ori-1", name="Pedro Sánchez", specialties=["honda", "bajaj"]),
                    Mechanic(id="mech-ori-2", name="Luis Hernández", specialties=["akt", "auteco"]),
                ],
                schedule=get_default_schedule(),
                brands=[],  # Empty = all brands
                max_concurrent_appointments=2,
                active=True,
            )
        )

    return workshops


def create_services() -> list[Service]:
    """Create default service offerings."""
    return [
        Service(
            id="mandatory-inspection",
            name="Revisión obligatoria",
            description="Revisión general periódica de la condición y funcionamiento de la motocicleta",
            type="check",
            duration_default=120,
            cost_default=Decimal("480000"),
            active=True,
        ),
        Service(
            id="quick-check",
            name="Revisión rápida",
            description="Inspección de la motocicleta con objetivo de establecer un diagnóstico preliminar",
            type="check",
            duration_default=45,
            cost_default=Decimal("120000"),
            active=True,
        ),
        Service(
            id="repair",
            name="Reparación",
            description="Reparación de uno o múltiples daños de la motocicleta",
            type="repair",
            duration_default=120,
            cost_default=Decimal("100000"),
            active=True,
        ),
        Service(
            id="warranty",
            name="Garantía",
            description="Revisión o mantenimiento incluido en la garantía del producto y asumido por el fabricante",
            type="repair",
            duration_default=60,
            cost_default=Decimal("25000"),
            active=True,
        ),
        Service(
            id="customer-paid",
            name="Particular",
            description="Revisión, mantenimiento o reparación asumida por el propietario del vehículo",
            type="repair",
            duration_default=120,
            cost_default=Decimal("100000"),
            active=True,
        ),
    ]


async def seed_workshops(repo: WorkshopRepository, workshops: list[Workshop]) -> None:
    """Seed workshops to Firestore."""
    for workshop in workshops:
        await repo.create(workshop)
        logger.info("✓ Created workshop: %s (%s)", workshop.name, workshop.id)


async def seed_services(repo: ServiceRepository, services: list[Service]) -> None:
    """Seed services to Firestore."""
    for service in services:
        await repo.create(service)
        logger.info("✓ Created service: %s (%s)", service.name, service.id)


async def clear_collection(client: FirestoreClient, collection: str) -> None:
    """Clear all documents in a collection."""
    docs = await client.query_documents(collection, filters=[])
    for doc in docs:
        if "id" in doc:
            await client.delete_document(collection, doc["id"])
            logger.info("  Deleted: %s/%s", collection, doc["id"])


async def main() -> None:
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Seed Firestore database")
    parser.add_argument("--clear", action="store_true", help="Clear existing data first")
    parser.add_argument("--workshops-only", action="store_true", help="Only seed workshops")
    parser.add_argument("--services-only", action="store_true", help="Only seed services")
    args = parser.parse_args()

    # Load settings to verify config
    settings = get_settings()
    logger.info("Using project: %s", settings.gcp_project_id)

    # Initialize Firestore client
    client = FirestoreClient(settings.gcp_project_id)
    workshop_repo = WorkshopRepository(client)
    service_repo = ServiceRepository(client)

    # Determine what to seed
    seed_all = not args.workshops_only and not args.services_only
    do_workshops = seed_all or args.workshops_only
    do_services = seed_all or args.services_only

    # Clear if requested
    if args.clear:
        logger.info("Clearing existing data...")
        if do_workshops:
            await clear_collection(client, "workshops")
        if do_services:
            await clear_collection(client, "services")
        logger.info("Cleared existing data")

    # Load calendars and create data
    calendars = load_calendars()

    # Seed workshops
    if do_workshops:
        logger.info("\n📍 Seeding workshops...")
        workshops = create_workshops(calendars)
        await seed_workshops(workshop_repo, workshops)
        logger.info("Created %d workshops", len(workshops))

    # Seed services
    if do_services:
        logger.info("\n🔧 Seeding services...")
        services = create_services()
        await seed_services(service_repo, services)
        logger.info("Created %d services", len(services))

    logger.info("\n✅ Database seeding complete!")


if __name__ == "__main__":
    asyncio.run(main())
