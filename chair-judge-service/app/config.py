"""Configuration for the Chair Judge service."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    azure_storage_connection_string: str = ""
    azure_ai_endpoint: str = ""
    azure_ai_key: str = ""
    azure_ai_model: str = "gpt-4o"  # Can use a stronger model for the chair
    debates_container: str = "debates"
    rules_service_url: str = "http://localhost:8001"
    poll_interval_seconds: int = 5
    port: int = 8004

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
