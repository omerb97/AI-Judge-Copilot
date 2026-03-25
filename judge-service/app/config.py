"""Judge service configuration."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    azure_storage_connection_string: str = ""
    azure_ai_endpoint: str = ""       # Azure AI Foundry endpoint
    azure_ai_key: str = ""            # Azure AI Foundry API key
    azure_ai_model: str = "gpt-4o"    # Default model deployment
    debates_container: str = "debates"
    rules_service_url: str = "http://localhost:8001"
    poll_interval_seconds: int = 5
    num_judges: int = 5
    port: int = 8003

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
