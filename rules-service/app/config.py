"""Configuration for the rules service."""

import os
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    azure_storage_connection_string: str = ""
    rules_container_name: str = "rules"
    rules_blob_path: str = "bp_rules.md"
    local_rules_path: str = os.path.join(os.path.dirname(__file__), "..", "rules", "bp_rules.md")
    use_local_rules: bool = True  # Start with local file, switch to blob in production
    port: int = 8001

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
