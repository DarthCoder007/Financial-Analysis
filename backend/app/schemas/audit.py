"""Self-audit of past signals (GET /radar/performance)."""

import datetime as dt
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.analysis import ScenarioKind
from app.schemas.common import StrictModel
from app.schemas.radar import RadarSetup

AuditRegime = Literal["bull", "sideways", "bear_volatile", "unknown"]


class AuditStats(StrictModel):
    samples: int = Field(ge=0, description="Evaluated signals.")
    hits: int = Field(ge=0)
    hit_rate: float | None = Field(ge=0, le=1, description="hits / samples; null without samples.")
    average_return: float | None = Field(
        description="Mean return of the close over the horizon (ratio). Radar: in the direction of "
        "the signal, so a fall after a bearish signal is positive. Reports: as it was."
    )
    sufficient: bool = Field(
        description="At least `min_samples` signals. Smaller groups are not to be shown as a rate."
    )


class SetupStats(StrictModel):
    """A signal with several setups counts in each of them."""

    setup: RadarSetup
    stats: AuditStats


class RegimeStats(StrictModel):
    """Regime of the market's benchmark when the signal appeared; 'unknown': funds or no data."""

    regime: AuditRegime
    stats: AuditStats


class ScenarioStats(StrictModel):
    scenario: ScenarioKind
    stats: AuditStats


class AuditHorizon(StrictModel):
    """Radar signals. Hit: the close moved in the direction of the signal."""

    sessions: int = Field(description="Trading days between reference and outcome close.")
    overall: AuditStats
    by_setup: list[SetupStats]
    by_regime: list[RegimeStats]


class ReportAudit(StrictModel):
    """Short-horizon reports, the first per asset and session. Hit: the dominant scenario happened
    ('base': the move stayed within half a standard deviation, as in the backtest)."""

    sessions: int
    overall: AuditStats
    by_scenario: list[ScenarioStats]
    by_regime: list[RegimeStats]


class RadarPerformance(StrictModel):
    """What happened after past signals. A record, not a promise: samples are few and overlap."""

    horizons: list[AuditHorizon] = Field(description="5 and 10 trading days.")
    reports: list[ReportAudit] = Field(description="5 and 10 trading days.")
    pending_signals: int = Field(
        ge=0, description="Directional radar signals whose first 5 trading days are not over."
    )
    pending_reports: int = Field(ge=0)
    next_result_on: dt.date | None = Field(
        description="Earliest date the next radar outcome can exist on (holidays are not known)."
    )
    since: datetime | None = Field(description="Oldest evaluated radar signal.")
    evaluated_at: datetime | None = Field(description="Last audit run; null before the first one.")
    min_samples: int
    disclaimer: str = Field(min_length=1)
