"""Service repository with fallback logic for Firestore operations."""

import logging

from app.infrastructure.gcp.firestore.client import FirestoreClient
from app.infrastructure.ports.database import ServiceRepositoryPort
from app.models.service import Service

logger = logging.getLogger(__name__)

COLLECTION_NAME = "services"


class ServiceRepository(ServiceRepositoryPort):
    """Repository for service CRUD operations with fallback logic."""

    def __init__(self, client: FirestoreClient) -> None:
        """Initialize repository with Firestore client."""
        self.client = client

    async def get_by_id(self, service_id: str) -> Service | None:
        """
        Get service by ID.

        Args:
            service_id: Service ID

        Returns:
            Service or None if not found
        """
        data = await self.client.get_document(COLLECTION_NAME, service_id)
        if data:
            return Service.from_dict(data)
        return None

    async def get_all_active(self) -> list[Service]:
        """Get all active services."""
        results = await self.client.query_documents(
            COLLECTION_NAME,
            filters=[("active", "==", True)],
        )
        return [Service.from_dict(data) for data in results]

    async def get_by_type(self, service_type: str) -> list[Service]:
        """
        Get services by type.

        Args:
            service_type: Service type (maintenance, repair, etc.)

        Returns:
            List of services of this type
        """
        results = await self.client.query_documents(
            COLLECTION_NAME,
            filters=[
                ("active", "==", True),
                ("type", "==", service_type),
            ],
        )
        return [Service.from_dict(data) for data in results]

    async def get_duration_for_workshop(
        self,
        service_id: str,
        workshop_id: str,
    ) -> int | None:
        """
        Get service duration for a specific workshop.

        Args:
            service_id: Service ID
            workshop_id: Workshop ID

        Returns:
            Duration in minutes or None if service not found
        """
        service = await self.get_by_id(service_id)
        if service:
            return service.get_duration_for_workshop(workshop_id)
        return None

    async def is_available_at_workshop(
        self,
        service_id: str,
        workshop_id: str,
    ) -> bool:
        """
        Check if service is available at a specific workshop.

        Args:
            service_id: Service ID
            workshop_id: Workshop ID

        Returns:
            True if available, False otherwise
        """
        service = await self.get_by_id(service_id)
        if service:
            return service.is_available_at_workshop(workshop_id)
        return False

    async def create(self, service: Service) -> Service:
        """
        Create a new service.

        Args:
            service: Service to create

        Returns:
            Created service
        """
        await self.client.set_document(
            COLLECTION_NAME,
            service.id,
            service.to_dict(),
        )
        logger.info("Created service: %s", service.id)
        return service

    async def update(self, service: Service) -> Service:
        """
        Update an existing service.

        Args:
            service: Service with updated data

        Returns:
            Updated service
        """
        await self.client.set_document(
            COLLECTION_NAME,
            service.id,
            service.to_dict(),
            merge=True,
        )
        logger.info("Updated service: %s", service.id)
        return service

    async def delete(self, service_id: str) -> None:
        """
        Delete a service.

        Args:
            service_id: Service ID to delete
        """
        await self.client.delete_document(COLLECTION_NAME, service_id)
        logger.info("Deleted service: %s", service_id)
