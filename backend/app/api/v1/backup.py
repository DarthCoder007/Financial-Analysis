from fastapi import APIRouter

from app.api.deps import BackupServiceDep, DeviceId
from app.api.v1.responses import DATA_ERRORS
from app.schemas.backup import Backup, RestoreResult

router = APIRouter(prefix="/backup", tags=["backup"])


@router.get(
    "",
    response_model=Backup,
    summary="Watchlist, positions and transaction log of the device as a portable document",
    responses=DATA_ERRORS,
)
async def export_backup(device_id: DeviceId, service: BackupServiceDep) -> Backup:
    return await service.export(device_id)


@router.post(
    "/restore",
    response_model=RestoreResult,
    summary="Merge a backup into the device's lists (all or nothing, deletes nothing)",
    responses=DATA_ERRORS,
)
async def restore_backup(
    body: Backup, device_id: DeviceId, service: BackupServiceDep
) -> RestoreResult:
    return await service.restore(device_id, body)
