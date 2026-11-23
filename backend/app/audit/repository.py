"""Signals to audit and their outcomes (table signal_outcomes)."""

from collections.abc import Sequence
from datetime import datetime

import structlog
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.audit.rules import AUDIT_VERSION, CLAIMS, Outcome, Sample, first_per_session
from app.db.models import AnalysisReportRow, RadarSignalRow, SignalOutcomeRow
from app.domain.symbols import parse_symbol
from app.regime.rules import RegimeKind
from app.schemas.analysis import Horizon
from app.schemas.radar import RadarSetup

log = structlog.get_logger(__name__)


class _Regime(BaseModel):
    kind: RegimeKind


class _StoredReport(BaseModel):
    """What the audit reads of a stored payload (older versions have no regime)."""

    market_regime: _Regime | None = None


class AuditRepository:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def samples(self, since: datetime) -> list[Sample]:
        """Directional radar signals and short-horizon reports, oldest first. Disclosures without a
        direction claim nothing; medium reports look further ahead than the audit does."""
        async with self._sessionmaker() as session:
            signals = (
                await session.scalars(
                    select(RadarSignalRow)
                    .where(
                        RadarSignalRow.detected_at >= since, RadarSignalRow.direction != "neutral"
                    )
                    .order_by(RadarSignalRow.detected_at, RadarSignalRow.id)
                )
            ).all()
            reports = (
                await session.scalars(
                    select(AnalysisReportRow)
                    .where(
                        AnalysisReportRow.generated_at >= since,
                        AnalysisReportRow.horizon == Horizon.SHORT.value,
                        AnalysisReportRow.data_as_of.is_not(None),  # no prices: no claim
                    )
                    .order_by(AnalysisReportRow.generated_at, AnalysisReportRow.id)
                )
            ).all()
        return [_signal(r) for r in signals] + first_per_session(_report(r) for r in reports)

    async def evaluated(self) -> set[tuple[str, int, datetime, int]]:
        """(source, source id, time of the signal, horizon) of every stored outcome. The time,
        because SQLite may give the id of a pruned row to a new one."""
        row = SignalOutcomeRow
        stmt = select(row.source, row.source_id, row.signal_at, row.horizon)
        async with self._sessionmaker() as session:
            return {(s, i, at, h) for s, i, at, h in (await session.execute(stmt)).all()}

    async def add(self, outcomes: Sequence[Outcome], at: datetime) -> None:
        if not outcomes:
            return
        async with self._sessionmaker() as session, session.begin():
            session.add_all(_row(o, at) for o in outcomes)

    async def outcomes(self) -> list[SignalOutcomeRow]:
        async with self._sessionmaker() as session:
            return list((await session.scalars(select(SignalOutcomeRow))).all())

    async def last_evaluated_at(self) -> datetime | None:
        async with self._sessionmaker() as session:
            value: datetime | None = await session.scalar(
                select(func.max(SignalOutcomeRow.evaluated_at))
            )
            return value


def _signal(row: RadarSignalRow) -> Sample:
    # Signals stored before the column existed only know their current setups.
    setups = row.detected_setups
    if setups is None:
        setups = [s.value for s in RadarSetup if getattr(row, s.value)]
    symbol = parse_symbol(row.symbol)
    return Sample(
        source="radar",
        source_id=row.id,
        symbol=symbol.canonical,
        market=symbol.market,
        claim=CLAIMS[row.direction],
        setups=tuple(setups),
        regime=None,
        version=row.rules_version,
        at=row.detected_at,
    )


def _report(row: AnalysisReportRow) -> Sample:
    try:
        regime = _StoredReport.model_validate(row.payload).market_regime
    except ValidationError:
        log.warning("audit_payload_invalid", report_id=row.id)
        regime = None
    symbol = parse_symbol(row.symbol)
    return Sample(
        source="report",
        source_id=row.id,
        symbol=symbol.canonical,
        market=symbol.market,
        claim=CLAIMS[row.dominant_scenario],
        setups=(),
        regime=regime.kind if regime else None,
        version=row.scoring_version,
        at=row.generated_at,
    )


def _row(o: Outcome, at: datetime) -> SignalOutcomeRow:
    s = o.sample
    return SignalOutcomeRow(
        source=s.source,
        source_id=s.source_id,
        horizon=o.horizon,
        symbol=s.symbol,
        market=s.market.value,
        claim=s.claim,
        setups=list(s.setups),
        regime=o.regime,
        rules_version=s.version,
        audit_version=AUDIT_VERSION,
        signal_at=s.at,
        entry_date=o.entry_date,
        entry_close=o.entry_close,
        exit_date=o.exit_date,
        exit_close=o.exit_close,
        return_ratio=o.return_ratio,
        threshold=o.threshold,
        hit=o.hit,
        evaluated_at=at,
    )
