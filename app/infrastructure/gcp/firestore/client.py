"""Firestore client with connection management."""

import logging
from typing import Any

from google.cloud import firestore

logger = logging.getLogger(__name__)


class FirestoreClient:
    """Firestore client wrapper with connection management."""

    def __init__(self, project_id: str) -> None:
        """
        Initialize Firestore client.

        Args:
            project_id: Google Cloud project ID
        """
        logger.info("init START - project_id=%s", project_id)
        self.project_id = project_id
        self._client: firestore.Client | None = None
        logger.info("init END - Client initialized (lazy)")

    @property
    def client(self) -> firestore.Client:
        """Get or create Firestore client (lazy initialization)."""
        if self._client is None:
            logger.info("client START - Creating Firestore client for project: %s", self.project_id)
            try:
                self._client = firestore.Client(project=self.project_id)
                logger.info("client END - Firestore client created successfully")
            except Exception as e:
                logger.exception("client ERROR - Failed to create client: %s", e)
                raise
        return self._client

    def collection(self, name: str) -> firestore.CollectionReference:
        """Get a collection reference."""
        return self.client.collection(name)

    def document(self, collection: str, doc_id: str) -> firestore.DocumentReference:
        """Get a document reference."""
        return self.client.collection(collection).document(doc_id)

    async def get_document(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        """
        Get a document by ID.

        Args:
            collection: Collection name
            doc_id: Document ID

        Returns:
            Document data or None if not found
        """
        logger.info("get_document START - collection=%s, doc_id=%s", collection, doc_id)
        try:
            doc_ref = self.document(collection, doc_id)
            doc = doc_ref.get()
            if doc.exists:
                data = doc.to_dict()
                if data is not None:
                    data["id"] = doc.id
                logger.info(
                    "get_document END - Document found, keys=%s",
                    list(data.keys()) if data else "NONE",
                )
                return data
            logger.info("get_document END - Document not found")
            return None
        except Exception as e:
            logger.exception("get_document ERROR - %s", e)
            raise

    async def set_document(
        self,
        collection: str,
        doc_id: str,
        data: dict[str, Any],
        merge: bool = False,
    ) -> None:
        """
        Set document data.

        Args:
            collection: Collection name
            doc_id: Document ID
            data: Document data
            merge: Whether to merge with existing data
        """
        logger.info(
            "set_document START - collection=%s, doc_id=%s, merge=%s, keys=%s",
            collection,
            doc_id,
            merge,
            list(data.keys()),
        )
        try:
            doc_ref = self.document(collection, doc_id)
            doc_ref.set(data, merge=merge)
            logger.info("set_document END - Document set successfully")
        except Exception as e:
            logger.exception("set_document ERROR - %s", e)
            raise

    async def update_document(
        self,
        collection: str,
        doc_id: str,
        data: dict[str, Any],
    ) -> None:
        """
        Update document fields.

        Args:
            collection: Collection name
            doc_id: Document ID
            data: Fields to update
        """
        logger.info(
            "update_document START - collection=%s, doc_id=%s, keys=%s",
            collection,
            doc_id,
            list(data.keys()),
        )
        try:
            doc_ref = self.document(collection, doc_id)
            doc_ref.update(data)
            logger.info("update_document END - Document updated successfully")
        except Exception as e:
            logger.exception("update_document ERROR - %s", e)
            raise

    async def delete_document(self, collection: str, doc_id: str) -> None:
        """
        Delete a document.

        Args:
            collection: Collection name
            doc_id: Document ID
        """
        logger.info("delete_document START - collection=%s, doc_id=%s", collection, doc_id)
        try:
            doc_ref = self.document(collection, doc_id)
            doc_ref.delete()
            logger.info("delete_document END - Document deleted successfully")
        except Exception as e:
            logger.exception("delete_document ERROR - %s", e)
            raise

    async def query_documents(
        self,
        collection: str,
        filters: list[tuple[str, str, Any]] | None = None,
        order_by: str | None = None,
        order_direction: str = "ASCENDING",
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        Query documents with filters.

        Args:
            collection: Collection name
            filters: List of (field, operator, value) tuples
            order_by: Field to order by
            order_direction: ASCENDING or DESCENDING
            limit: Maximum number of results

        Returns:
            List of document data
        """
        logger.info(
            "query_documents START - collection=%s, filters=%s, order_by=%s, limit=%s",
            collection,
            filters,
            order_by,
            limit,
        )
        try:
            query = self.collection(collection)

            if filters:
                for field, operator, value in filters:
                    query = query.where(field, operator, value)

            if order_by:
                direction = (
                    firestore.Query.DESCENDING
                    if order_direction == "DESCENDING"
                    else firestore.Query.ASCENDING
                )
                query = query.order_by(order_by, direction=direction)

            if limit:
                query = query.limit(limit)

            results = []
            for doc in query.stream():
                data = doc.to_dict()
                if data is not None:
                    data["id"] = doc.id
                    results.append(data)

            logger.info("query_documents END - Found %d documents", len(results))
            return results
        except Exception as e:
            logger.exception("query_documents ERROR - %s", e)
            raise

    def transaction(self) -> firestore.Transaction:
        """Start a new transaction."""
        logger.debug("transaction Creating new transaction")
        return self.client.transaction()

    def batch(self) -> firestore.WriteBatch:
        """Create a new write batch."""
        logger.debug("batch Creating new write batch")
        return self.client.batch()
