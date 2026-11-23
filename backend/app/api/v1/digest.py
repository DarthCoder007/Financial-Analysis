from fastapi import APIRouter

from app.api.deps import DeviceId, DigestServiceDep
from app.api.v1.responses import DATA_ERRORS
from app.schemas.digest import DigestPage

router = APIRouter(tags=["digest"])


@router.get(
    "/digest",
    response_model=DigestPage,
    summary="Newest morning digest of the device",
    responses=DATA_ERRORS,
)
async def get_digest(device_id: DeviceId, service: DigestServiceDep) -> DigestPage:
    return await service.page(device_id)
