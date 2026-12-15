from fastapi import APIRouter, Depends

from criba_intake.api.dependencies import get_settings
from criba_intake.core.config import Settings
from criba_intake.domain.models import HealthResponse


router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(status="ok", model_mode=settings.model_mode)
