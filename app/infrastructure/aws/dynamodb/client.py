"""DynamoDB client with connection management."""

import logging
from typing import Any

import boto3

from app.config import get_settings

logger = logging.getLogger(__name__)


class DynamoDBClient:
    """DynamoDB client wrapper for single-table design."""

    def __init__(self) -> None:
        """Initialize DynamoDB resource and table."""
        logger.info("init START - Creating DynamoDB client")
        settings = get_settings()

        self.region = settings.aws_region
        self.table_name = settings.aws_dynamodb_table

        self.resource = boto3.resource("dynamodb", region_name=self.region)
        self.table = self.resource.Table(self.table_name)

        logger.info("init END - Connected to table %s", self.table_name)

    def put_item(self, item: dict[str, Any]) -> None:
        """Put item into the table."""
        self.table.put_item(Item=item)

    def get_item(self, pk: str, sk: str) -> dict[str, Any] | None:
        """Get an item by PK and SK."""
        response = self.table.get_item(Key={"PK": pk, "SK": sk})
        return response.get("Item")

    def query_by_pk(self, pk: str) -> list[dict[str, Any]]:
        """Query items by Partition Key."""
        from boto3.dynamodb.conditions import Key

        response = self.table.query(KeyConditionExpression=Key("PK").eq(pk))
        return response.get("Items", [])

    def query_with_sk_begins_with(
        self, pk: str, sk_prefix: str, descending: bool = False
    ) -> list[dict[str, Any]]:
        """Query items by PK and SK prefix."""
        from boto3.dynamodb.conditions import Key

        response = self.table.query(
            KeyConditionExpression=Key("PK").eq(pk) & Key("SK").begins_with(sk_prefix),
            ScanIndexForward=not descending,
        )
        return response.get("Items", [])

    def query_gsi1(self, pk: str, sk_prefix: str | None = None) -> list[dict[str, Any]]:
        """Query using GSI1."""
        from boto3.dynamodb.conditions import Key

        if sk_prefix:
            expression = Key("GSI1PK").eq(pk) & Key("GSI1SK").begins_with(sk_prefix)
        else:
            expression = Key("GSI1PK").eq(pk)

        response = self.table.query(IndexName="GSI1", KeyConditionExpression=expression)
        return response.get("Items", [])

    def query_gsi1_between(self, pk: str, start: str, end: str) -> list[dict[str, Any]]:
        """Query GSI1 with SK between two string values (timestamps)."""
        from boto3.dynamodb.conditions import Key

        response = self.table.query(
            IndexName="GSI1",
            KeyConditionExpression=Key("GSI1PK").eq(pk) & Key("GSI1SK").between(start, end),
        )
        return response.get("Items", [])

    def update_item(self, pk: str, sk: str, updates: dict[str, Any]) -> None:
        """Update an item in the table."""
        if not updates:
            return

        update_expr_parts = []
        expr_attr_names = {}
        expr_attr_values = {}

        for i, (k, v) in enumerate(updates.items()):
            attr_k = f"#K{i}"
            attr_v = f":V{i}"
            update_expr_parts.append(f"{attr_k} = {attr_v}")
            expr_attr_names[attr_k] = k
            expr_attr_values[attr_v] = v

        update_expr = "SET " + ", ".join(update_expr_parts)

        self.table.update_item(
            Key={"PK": pk, "SK": sk},
            UpdateExpression=update_expr,
            ExpressionAttributeNames=expr_attr_names,
            ExpressionAttributeValues=expr_attr_values,
        )

    def delete_item(self, pk: str, sk: str) -> None:
        """Delete an item."""
        self.table.delete_item(Key={"PK": pk, "SK": sk})
