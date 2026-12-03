from fastapi import APIRouter, Depends

from app.dependencies import get_device_repository
from app.models import DeviceAnalytics
from app.repositories.contracts import DeviceRepository


router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/devices", response_model=DeviceAnalytics)
def get_device_analytics(
	repository: DeviceRepository = Depends(get_device_repository),
) -> DeviceAnalytics:
	return repository.get_analytics()