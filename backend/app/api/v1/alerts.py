from fastapi import APIRouter

from app.api.deps import AlertServiceDep, DeviceId
from app.api.v1.responses import DATA_ERRORS
from app.schemas.alerts import AlertPage

router = APIRouter(tags=["alerts"])


@router.get(
    "/alerts",
    response_model=AlertPage,
    summary="Alerts of the device's assets for local notifications (last 24 hours)",
    responses=DATA_ERRORS,
)
async def alerts(device_id: DeviceId, service: AlertServiceDep) -> AlertPage:
    return await service.page(device_id)
