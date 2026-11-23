import datetime as dt
from typing import Literal, Self

from pydantic import Field, model_validator

from app.schemas.common import Instant, StrictModel
from app.schemas.portfolio import (
    MAX_QUANTITY,
    MAX_TRANSACTIONS,
    PositionInput,
    TransactionInput,
    TransactionKind,
)

BACKUP_MAX_ITEMS = 500


class BackupPosition(PositionInput):
    symbol: str = Field(min_length=3, max_length=32)


class BackupTransaction(TransactionInput):
    """What was entered and the position it started from; the rest is computed again."""

    executed_on: dt.date = Field(ge=dt.date(1970, 1, 1))
    currency: str = Field(min_length=1, max_length=8)
    quantity_before: float | None = Field(
        default=None, gt=0, le=MAX_QUANTITY, allow_inf_nan=False, description="Null: no position."
    )
    average_cost_before: float | None = Field(default=None, ge=0, le=1e9, allow_inf_nan=False)
    created_at: Instant = Field(description="Time of the entry; part of its identity.")

    @model_validator(mode="after")
    def _position_before(self) -> Self:
        if (self.quantity_before is None) != (self.average_cost_before is None):
            raise ValueError("quantity_before and average_cost_before belong together")
        if self.kind is TransactionKind.SELL and self.quantity_before is None:
            raise ValueError("a sell needs a position")
        return self


class Backup(StrictModel):
    """File format of an export. `version` changes when an older app could not read it."""

    format: Literal["finance-app-backup"]
    version: Literal[1]
    exported_at: Instant
    watchlist: list[str] = Field(max_length=BACKUP_MAX_ITEMS, description="Newest first.")
    positions: list[BackupPosition] = Field(
        max_length=BACKUP_MAX_ITEMS, description="Newest first."
    )
    transactions: list[BackupTransaction] = Field(
        default=[],
        max_length=MAX_TRANSACTIONS,
        description="Newest first. Missing in files of older versions.",
    )


class RestoreResult(StrictModel):
    """Nothing is deleted: other items stay, positions of the same asset are replaced."""

    watchlist_added: int
    watchlist_kept: int = Field(description="Were on the watchlist already.")
    positions_added: int
    positions_replaced: int
    transactions_added: int
    transactions_kept: int = Field(description="Were in the log already.")
