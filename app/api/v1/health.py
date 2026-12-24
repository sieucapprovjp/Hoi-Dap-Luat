from fastapi import APIRouter
from pydantic import BaseModel
from app.core.config import settings

router = APIRouter(prefix="/v1", tags=["Health"])


class HealthResponse(BaseModel):
    status: str
    release: str


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """Kiểm tra trạng thái hoạt động của hệ thống."""
    return HealthResponse(
        status="ok",
        release=settings.RELEASE_ID,
    )
