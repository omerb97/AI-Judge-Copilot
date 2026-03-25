from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    azure_storage_connection_string: str = ""
    debates_container: str = "debates"
    port: int = 8000
    rules_service_url: str = "http://localhost:8001"

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
