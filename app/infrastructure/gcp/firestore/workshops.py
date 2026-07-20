"""Workshop repository for Firestore operations."""

import logging

from app.infrastructure.gcp.firestore.client import FirestoreClient
from app.infrastructure.ports.database import WorkshopRepositoryPort
from app.models.workshop import Workshop

logger = logging.getLogger(__name__)

COLLECTION_NAME = "workshops"


class WorkshopRepository(WorkshopRepositoryPort):
    """Repository for workshop CRUD operations."""

    def __init__(self, client: FirestoreClient) -> None:
        """Initialize repository with Firestore client."""
        logger.info("init START - Initializing repository")
        self.client = client
        logger.info("init END - Repository initialized")

    async def get_by_id(self, workshop_id: str) -> Workshop | None:
        """
        Get workshop by ID.

        Args:
            workshop_id: Workshop ID

        Returns:
            Workshop or None if not found
        """
        logger.info("get_by_id START - workshop_id=%s", workshop_id)
        try:
            data = await self.client.get_document(COLLECTION_NAME, workshop_id)
            if data:
                workshop = Workshop.from_dict(data)
                logger.info(
                    "get_by_id END - Found workshop: %s, calendar_id=%s",
                    workshop.name,
                    workshop.google_calendar_id[:20] + "..."
                    if workshop.google_calendar_id
                    else "NONE",
                )
                return workshop
            logger.info("get_by_id END - Workshop not found")
            return None
        except Exception as e:
            logger.exception("get_by_id ERROR - %s", e)
            raise

    async def get_all_active(self) -> list[Workshop]:
        """Get all active workshops."""
        logger.info("get_all_active START")
        try:
            results = await self.client.query_documents(
                COLLECTION_NAME,
                filters=[("active", "==", True)],
            )
            workshops = [Workshop.from_dict(data) for data in results]
            logger.info(
                "get_all_active END - Found %d active workshops: %s",
                len(workshops),
                [w.id for w in workshops],
            )
            return workshops
        except Exception as e:
            logger.exception("get_all_active ERROR - %s", e)
            raise

    async def create(self, workshop: Workshop) -> Workshop:
        """
        Create a new workshop.

        Args:
            workshop: Workshop to create

        Returns:
            Created workshop
        """
        logger.info(
            "create START - workshop_id=%s, name=%s",
            workshop.id,
            workshop.name,
        )
        try:
            await self.client.set_document(
                COLLECTION_NAME,
                workshop.id,
                workshop.to_dict(),
            )
            logger.info("create END - Created workshop: %s", workshop.id)
            return workshop
        except Exception as e:
            logger.exception("create ERROR - %s", e)
            raise

    async def update(self, workshop: Workshop) -> Workshop:
        """
        Update an existing workshop.

        Args:
            workshop: Workshop with updated data

        Returns:
            Updated workshop
        """
        logger.info("update START - workshop_id=%s", workshop.id)
        try:
            await self.client.set_document(
                COLLECTION_NAME,
                workshop.id,
                workshop.to_dict(),
                merge=True,
            )
            logger.info("update END - Updated workshop: %s", workshop.id)
            return workshop
        except Exception as e:
            logger.exception("update ERROR - %s", e)
            raise

    async def delete(self, workshop_id: str) -> None:
        """
        Delete a workshop.

        Args:
            workshop_id: Workshop ID to delete
        """
        logger.info("delete START - workshop_id=%s", workshop_id)
        try:
            await self.client.delete_document(COLLECTION_NAME, workshop_id)
            logger.info("delete END - Deleted workshop: %s", workshop_id)
        except Exception as e:
            logger.exception("delete ERROR - %s", e)
            raise
