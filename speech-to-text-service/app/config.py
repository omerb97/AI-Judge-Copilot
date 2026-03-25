"""Configuration for the Speech-to-Text service."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    azure_storage_connection_string: str = ""
    azure_speech_key: str = ""
    azure_speech_region: str = "eastus"
    debates_container: str = "debates"
    poll_interval_seconds: int = 5
    port: int = 8002

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
