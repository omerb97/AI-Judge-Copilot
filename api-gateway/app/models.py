"""Request/response models specific to the API Gateway."""

from pydantic import BaseModel
from typing import Optional


class DebateUploadResponse(BaseModel):
    """Response returned after a successful debate upload."""
    debate_id: str
    status: str = "uploaded"


class DebateStatusResponse(BaseModel):
    """Response for the /debates/{debate_id}/status endpoint."""
    debate_id: str
    status: str
    motion: str
    infoslide: Optional[str] = None
    transcripts_completed: int = 0
    transcripts_total: int = 8
    judges_completed: int = 0
    judges_total: int = 5
    error_message: Optional[str] = None


class HealthResponse(BaseModel):
    """Response for the /health endpoint."""
    status: str = "healthy"
    service: str = "api-gateway"


class ErrorResponse(BaseModel):
    """Standard error response."""
    detail: str
