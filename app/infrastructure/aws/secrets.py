"""AWS Secrets Manager client."""

import json
import logging
from typing import Any

import boto3
from botocore.exceptions import ClientError

from app.config import get_settings

logger = logging.getLogger(__name__)


def get_secret(secret_name: str) -> dict[str, Any] | str:
    """
    Fetch a secret from AWS Secrets Manager.

    Args:
        secret_name: The name or ARN of the secret

    Returns:
        The secret parsed as JSON dict if possible, else the raw string.
    """
    settings = get_settings()
    logger.info("get_secret START - Fetching secret: %s", secret_name)

    # Create a Secrets Manager client
    session = boto3.session.Session()
    client = session.client(service_name="secretsmanager", region_name=settings.aws_region)

    try:
        get_secret_value_response = client.get_secret_value(SecretId=secret_name)
    except ClientError as e:
        logger.error("get_secret ERROR - Failed to fetch secret %s: %s", secret_name, e)
        raise e

    # Decrypts secret using the associated KMS key.
    secret = get_secret_value_response.get("SecretString")

    if not secret:
        msg = f"Secret {secret_name} has no string value"
        logger.error(msg)
        raise ValueError(msg)

    logger.info("get_secret END - Successfully fetched secret")

    try:
        return json.loads(secret)
    except json.JSONDecodeError:
        return secret
