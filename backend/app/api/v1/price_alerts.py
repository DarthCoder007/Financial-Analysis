from typing import Annotated

from fastapi import APIRouter, Path

from app.api.deps import OwnerKey, PriceAlertServiceDep
from app.api.v1.responses import DATA_ERRORS
from app.schemas.price_alerts import PriceAlertInput, PriceAlertList

router = APIRouter(prefix="/price-alerts", tags=["price-alerts"])


@router.get(
    "",
    response_model=PriceAlertList,
    summary="Price and RSI alerts of the device",
    responses=DATA_ERRORS,
)
async def get_price_alerts(owner: OwnerKey, service: PriceAlertServiceDep) -> PriceAlertList:
    return await service.get(owner)


@router.post(
    "",
    response_model=PriceAlertList,
    summary="Set an alert (idempotent; 422 when the condition is met already)",
    responses=DATA_ERRORS,
)
async def add_price_alert(
    body: PriceAlertInput, owner: OwnerKey, service: PriceAlertServiceDep
) -> PriceAlertList:
    return await service.add(owner, body)


@router.delete(
    "/{alert_id}",
    response_model=PriceAlertList,
    summary="Delete an alert (idempotent)",
    responses=DATA_ERRORS,
)
async def remove_price_alert(
    alert_id: Annotated[int, Path(ge=1, le=2**31 - 1)],
    owner: OwnerKey,
    service: PriceAlertServiceDep,
) -> PriceAlertList:
    return await service.remove(owner, alert_id)
