from fastapi import APIRouter

from app.api.deps import BackupServiceDep, OwnerKey
from app.api.v1.responses import DATA_ERRORS
from app.schemas.backup import Backup, RestoreResult

router = APIRouter(prefix="/backup", tags=["backup"])


@router.get(
    "",
    response_model=Backup,
    summary="Watchlist, positions and transaction log of the device as a portable document",
    responses=DATA_ERRORS,
)
async def export_backup(owner: OwnerKey, service: BackupServiceDep) -> Backup:
    return await service.export(owner)


@router.post(
    "/restore",
    response_model=RestoreResult,
    summary="Merge a backup into the device's lists (all or nothing, deletes nothing)",
    responses=DATA_ERRORS,
)
async def restore_backup(body: Backup, owner: OwnerKey, service: BackupServiceDep) -> RestoreResult:
    return await service.restore(owner, body)
