"""Seed script to create workshops in DynamoDB."""

import asyncio
import logging
import sys
from datetime import time
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.infrastructure.aws.dynamodb.client import DynamoDBClient
from app.infrastructure.aws.dynamodb.repos import WorkshopRepository
from app.models.workshop import Workshop, WorkshopSchedule

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# Workshop definitions
# ──────────────────────────────────────────────
WORKSHOPS = ["laureles", "palace", "oriente"]
WORKSHOP_NAMES = {
    "laureles": "Example Services Downtown",
    "palace": "Example Services Riverside",
    "oriente": "Example Services Uptown",
}


def prompt_calendar_ids() -> dict[str, str]:
    """Prompt user for Google Calendar IDs for each workshop."""
    print("\n" + "=" * 60)
    print("📅 Ingresa los Google Calendar IDs para cada taller")
    print("   (Puedes encontrarlos en Google Calendar > Configuración del calendario)")
    print("=" * 60 + "\n")

    calendar_ids = {}
    for workshop_id in WORKSHOPS:
        workshop_name = WORKSHOP_NAMES[workshop_id]
        while True:
            calendar_id = input(f"  {workshop_name} ({workshop_id}): ").strip()
            if calendar_id:
                if "@group.calendar.google.com" not in calendar_id:
                    print("    ⚠️  El ID debe terminar en @group.calendar.google.com")
                    continue
                calendar_ids[workshop_id] = calendar_id
                break
            else:
                print("    ⚠️  El Calendar ID es requerido")

    print()
    return calendar_ids


def _schedule_laureles() -> list[WorkshopSchedule]:
    """
    Horarios Downtown:
      L-V: 7:10 AM – 5:30 PM, trabajo mecánico 8:00 AM, recepción 7:10-7:30
      Sáb: 8:10 AM – 1:00 PM (jornada continua), recepción 8:10-8:30
      Dom: Cerrado
    """
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday"]
    schedule: list[WorkshopSchedule] = []

    for day in weekdays:
        schedule.append(
            WorkshopSchedule(
                day=day,
                open_time=time(7, 10),
                close_time=time(17, 30),
                is_closed=False,
                work_start=time(8, 0),
                reception_start=time(7, 10),
                reception_end=time(7, 30),
            )
        )

    # Sábado – jornada continua (sin almuerzo)
    schedule.append(
        WorkshopSchedule(
            day="saturday",
            open_time=time(8, 10),
            close_time=time(13, 0),
            is_closed=False,
            work_start=time(8, 0),
            reception_start=time(8, 10),
            reception_end=time(8, 30),
        )
    )

    # Domingo – cerrado
    schedule.append(
        WorkshopSchedule(
            day="sunday",
            open_time=time(0, 0),
            close_time=time(0, 0),
            is_closed=True,
        )
    )

    return schedule


def _schedule_palace() -> list[WorkshopSchedule]:
    """
    Horarios Riverside:
      L-V: 7:30 AM – 5:30 PM, trabajo mecánico 8:00 AM, recepción 7:30-8:30
      Sáb: 8:00 AM – 1:00 PM (jornada continua), recepción 8:00-9:00
      Dom: Cerrado
    """
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday"]
    schedule: list[WorkshopSchedule] = []

    for day in weekdays:
        schedule.append(
            WorkshopSchedule(
                day=day,
                open_time=time(7, 30),
                close_time=time(17, 30),
                is_closed=False,
                work_start=time(8, 0),
                reception_start=time(7, 30),
                reception_end=time(8, 30),
            )
        )

    # Sábado – jornada continua (sin almuerzo)
    schedule.append(
        WorkshopSchedule(
            day="saturday",
            open_time=time(8, 0),
            close_time=time(13, 0),
            is_closed=False,
            work_start=time(8, 0),
            reception_start=time(8, 0),
            reception_end=time(9, 0),
        )
    )

    # Domingo – cerrado
    schedule.append(
        WorkshopSchedule(
            day="sunday",
            open_time=time(0, 0),
            close_time=time(0, 0),
            is_closed=True,
        )
    )

    return schedule


def _schedule_oriente() -> list[WorkshopSchedule]:
    """
    Horarios Uptown:
      L-V: 9:00 AM – 5:30 PM, trabajo mecánico 9:00 AM, recepción 9:00-9:30
      Sáb: 9:00 AM – 2:00 PM (jornada continua), recepción 9:00-9:30
      Dom: Cerrado
    """
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday"]
    schedule: list[WorkshopSchedule] = []

    for day in weekdays:
        schedule.append(
            WorkshopSchedule(
                day=day,
                open_time=time(9, 0),
                close_time=time(17, 30),
                is_closed=False,
                work_start=time(9, 0),
                reception_start=time(9, 0),
                reception_end=time(9, 30),
            )
        )

    # Sábado – jornada continua (sin almuerzo)
    schedule.append(
        WorkshopSchedule(
            day="saturday",
            open_time=time(9, 0),
            close_time=time(14, 0),
            is_closed=False,
            work_start=time(9, 0),
            reception_start=time(9, 0),
            reception_end=time(9, 30),
        )
    )

    # Domingo – cerrado
    schedule.append(
        WorkshopSchedule(
            day="sunday",
            open_time=time(0, 0),
            close_time=time(0, 0),
            is_closed=True,
        )
    )

    return schedule


def create_workshops(calendar_ids: dict[str, str]) -> list[Workshop]:
    """Create the three Example Services workshops with real data."""
    return [
        Workshop(
            id="laureles",
            name="Example Services Downtown",
            google_calendar_id=calendar_ids["laureles"],
            address="Calle 33 #74E-100, Example City, Example Region",
            phone="3226848233",
            mechanics=5,
            multibrand_allowed=False,
            schedule=_schedule_laureles(),
            max_concurrent_appointments=5,
            active=True,
        ),
        Workshop(
            id="palace",
            name="Example Services Riverside",
            google_calendar_id=calendar_ids["palace"],
            address="Cra. 50 #36-08, Example City, Example Region",
            phone="3017170066",
            mechanics=3,
            multibrand_allowed=True,
            schedule=_schedule_palace(),
            max_concurrent_appointments=3,
            active=True,
        ),
        Workshop(
            id="oriente",
            name="Example Services Uptown",
            google_calendar_id=calendar_ids["oriente"],
            address="Km 0 +200 metros vía Don Diego - Llanogrande, Mall Kilometro Zero local 105, Example City",
            phone="3052817830",
            mechanics=1,
            multibrand_allowed=False,
            schedule=_schedule_oriente(),
            max_concurrent_appointments=1,
            active=True,
        ),
    ]


async def seed_workshops(repo: WorkshopRepository, workshops: list[Workshop]) -> None:
    """Seed workshops into DynamoDB."""
    for workshop in workshops:
        await repo.create(workshop)
        logger.info(
            "✅ Created workshop: %s (id=%s, mechanics=%d, multibrand=%s)",
            workshop.name,
            workshop.id,
            workshop.mechanics,
            workshop.multibrand_allowed,
        )


async def main() -> None:
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Seed workshops into DynamoDB")
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Clear existing workshop data before seeding",
    )
    args = parser.parse_args()

    logger.info("🚀 Starting DynamoDB workshop seed...")

    # Initialize DynamoDB client and repository
    client = DynamoDBClient()
    repo = WorkshopRepository(client)

    logger.info("Connected to DynamoDB table: %s", client.table_name)

    # Prompt for calendar IDs
    calendar_ids = prompt_calendar_ids()

    # Clear existing workshops if requested
    if args.clear:
        logger.info("🗑️  Clearing existing workshops...")
        for wid in WORKSHOPS:
            try:
                await repo.delete(wid)
                logger.info("   Deleted workshop: %s", wid)
            except Exception:
                logger.info("   Workshop %s not found (skipping)", wid)
        logger.info("   Done clearing.")

    # Create and seed workshops
    workshops = create_workshops(calendar_ids)
    await seed_workshops(repo, workshops)

    # Summary
    logger.info("\n" + "=" * 50)
    logger.info("📍 Workshop seed complete! Created %d workshops:", len(workshops))
    for w in workshops:
        logger.info(
            "   • %s | %d mecánicos | multimarca=%s | calendar=%s...",
            w.name,
            w.mechanics,
            w.multibrand_allowed,
            w.google_calendar_id[:30],
        )
    logger.info("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())
