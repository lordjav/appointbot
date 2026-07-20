"""Application configuration using Pydantic Settings."""

import json
from functools import lru_cache
from typing import Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or Secret Manager."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Cloud Provider Config
    cloud_provider: str = Field(default="AWS", description="Cloud provider to use (AWS or GCP)")

    # AWS Configuration
    aws_region: str = Field(default="us-east-1", description="AWS Region")
    aws_dynamodb_table: str = Field(
        default="appointbot-demo-production", description="DynamoDB table name"
    )

    # EventBridge Scheduler (for appointment reminders)
    reminder_lambda_arn: str = Field(default="", description="ARN of the reminder Lambda function")
    scheduler_role_arn: str = Field(
        default="", description="ARN of the IAM role for EventBridge Scheduler"
    )

    # GCP Configuration
    gcp_project_id: str = Field(default="", description="Google Cloud Project ID")
    gcp_region: str = Field(default="us-central1", description="GCP Region")

    # WhatsApp Business API
    meta_whatsapp_token: str = Field(..., description="WhatsApp Business API Token")
    meta_app_secret: str = Field(
        ..., description="Meta App Secret for webhook signature verification"
    )
    meta_verify_token: str = Field(..., description="Webhook verification token")
    meta_phone_number_id: str = Field(..., description="WhatsApp Phone Number ID")
    meta_whatsapp_api_base: str = Field(
        default="https://graph.facebook.com/v18.0",
        description="WhatsApp Graph API base URL",
    )

    # Google Calendar - can be path to JSON file or base64 encoded JSON
    google_calendar_credentials: str = Field(
        ..., description="Google Calendar service account credentials"
    )
    # Optional: set when calendars belong to a Google Workspace domain (enables domain-wide delegation)
    google_calendar_subject: str | None = Field(
        default=None, description="Workspace user email to impersonate via domain-wide delegation"
    )

    # Application
    app_env: str = Field(default="production", description="Deployment environment")
    log_level: str = Field(default="INFO", description="Logging level")

    # Constants
    timezone: str = Field(default="America/Bogota", description="IANA application timezone")
    memory_window_hours: int = Field(default=24, description="Memory window in hours")
    max_context_messages: int = Field(default=16, description="Max messages in context")
    max_retry_attempts: int = Field(default=3, description="Max retry attempts for API calls")
    max_user_messages_per_15min: int = Field(
        default=20,
        description="Maximum user messages allowed per conversation rate window",
    )
    conversation_rate_window_minutes: int = Field(
        default=15,
        description="Conversation rate window duration in minutes",
    )
    max_user_messages_per_day: int = Field(
        default=80,
        description="Maximum user messages allowed per day",
    )
    conversation_cooldown_minutes: int = Field(
        default=15,
        description="Cooldown before sending another conversation limit notice",
    )

    @field_validator("google_calendar_credentials")
    @classmethod
    def parse_calendar_credentials(cls, v: str) -> str:
        """Validate and return credentials as JSON string."""
        # If it's a file path, read the file
        if v.endswith(".json"):
            try:
                with open(v, encoding="utf-8") as f:
                    return f.read()
            except FileNotFoundError as err:
                msg = f"Credentials file not found: {v}"
                raise ValueError(msg) from err

        # Try to parse as JSON to validate, otherwise assume it's an AWS Secret Name/ARN
        try:
            json.loads(v)
            return v
        except json.JSONDecodeError:
            return v

    @property
    def calendar_credentials_dict(self) -> dict[str, Any]:
        """Return calendar credentials as dictionary if they are JSON."""
        try:
            return json.loads(self.google_calendar_credentials)
        except json.JSONDecodeError:
            # If not JSON, it's likely a secret Name/ARN to be fetched at runtime
            return {}

    @property
    def is_production(self) -> bool:
        """Check if running in production environment."""
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
