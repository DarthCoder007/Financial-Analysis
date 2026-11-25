from fastapi import APIRouter

from app.api.deps import DigestServiceDep, OwnerKey
from app.api.v1.responses import DATA_ERRORS
from app.schemas.digest import DigestPage

router = APIRouter(tags=["digest"])


@router.get(
    "/digest",
    response_model=DigestPage,
    summary="Newest morning digest of the device",
    responses=DATA_ERRORS,
)
async def get_digest(owner: OwnerKey, service: DigestServiceDep) -> DigestPage:
    return await service.page(owner)
