from fastapi import APIRouter

from app.api.deps import AlertServiceDep, OwnerKey
from app.api.v1.responses import DATA_ERRORS
from app.schemas.alerts import AlertPage

router = APIRouter(tags=["alerts"])


@router.get(
    "/alerts",
    response_model=AlertPage,
    summary="Alerts of the device's assets for local notifications (last 24 hours)",
    responses=DATA_ERRORS,
)
async def alerts(owner: OwnerKey, service: AlertServiceDep) -> AlertPage:
    return await service.page(owner)
