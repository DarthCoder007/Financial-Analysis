from typing import Literal

from pydantic import Field

from app.schemas.common import Instant, StrictModel
from app.schemas.portfolio import PositionInput

BACKUP_MAX_ITEMS = 500


class BackupPosition(PositionInput):
    symbol: str = Field(min_length=3, max_length=32)


class Backup(StrictModel):
    """File format of an export. `version` changes when an older app could not read it."""

    format: Literal["finance-app-backup"]
    version: Literal[1]
    exported_at: Instant
    watchlist: list[str] = Field(max_length=BACKUP_MAX_ITEMS, description="Newest first.")
    positions: list[BackupPosition] = Field(
        max_length=BACKUP_MAX_ITEMS, description="Newest first."
    )


class RestoreResult(StrictModel):
    """Nothing is deleted: other items stay, positions of the same asset are replaced."""

    watchlist_added: int
    watchlist_kept: int = Field(description="Were on the watchlist already.")
    positions_added: int
    positions_replaced: int
