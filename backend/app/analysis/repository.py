"""Persistent AnalysisReport store (table analysis_reports).

Every generated report is appended, so the table doubles as a history for later calibration.
`expires_at` decides whether a row may still be served as the current report.
"""

from collections.abc import Sequence
from datetime import datetime

import structlog
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.language import Lang
from app.db.models import AnalysisReportRow
from app.schemas.analysis import AnalysisReport, Horizon

log = structlog.get_logger(__name__)


class AnalysisRepository:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def add(
        self, report: AnalysisReport, *, lang: Lang = Lang.TR, expires_at: datetime
    ) -> None:
        row = AnalysisReportRow(
            symbol=report.symbol,
            horizon=report.horizon.value,
            lang=lang.value,
            generated_at=report.generated_at,
            expires_at=expires_at,
            data_as_of=report.data_as_of,
            last_price=report.last_price,
            dominant_scenario=report.dominant_scenario,
            confidence=report.confidence,
            mode=report.mode,
            fallback_reason=report.fallback_reason,
            llm_model=report.model.llm,
            prompt_version=report.model.prompt_version,
            scoring_version=report.model.scoring_version,
            disclaimer_version=report.disclaimer_version,
            payload=report.model_dump(mode="json"),
        )
        async with self._sessionmaker() as session, session.begin():
            session.add(row)

    async def current(
        self,
        symbols: Sequence[str],
        horizon: Horizon,
        *,
        now: datetime,
        lang: Lang = Lang.TR,
        scoring_version: str,
        disclaimer_version: str,
    ) -> dict[str, AnalysisReport]:
        """Newest unexpired report per symbol in the language. Rows from another scoring or
        disclaimer version, or whose payload no longer matches the schema, are ignored (the
        report is rebuilt)."""
        if not symbols:
            return {}
        stmt = (
            select(AnalysisReportRow)
            .where(
                AnalysisReportRow.symbol.in_(symbols),
                AnalysisReportRow.horizon == horizon.value,
                AnalysisReportRow.lang == lang.value,
                AnalysisReportRow.expires_at > now,
                AnalysisReportRow.scoring_version == scoring_version,
                AnalysisReportRow.disclaimer_version == disclaimer_version,
            )
            .order_by(AnalysisReportRow.generated_at.desc(), AnalysisReportRow.id.desc())
        )
        async with self._sessionmaker() as session:
            rows = (await session.scalars(stmt)).all()
        newest: dict[str, AnalysisReportRow] = {}
        for row in rows:
            newest.setdefault(row.symbol, row)
        reports: dict[str, AnalysisReport] = {}
        for symbol, row in newest.items():
            try:
                reports[symbol] = AnalysisReport.model_validate(row.payload)
            except ValidationError:
                log.warning("analysis_payload_invalid", symbol=symbol, report_id=row.id)
        return reports

    async def prune(self, older_than: datetime) -> int:
        async with self._sessionmaker() as session, session.begin():
            result = await session.execute(
                delete(AnalysisReportRow).where(AnalysisReportRow.generated_at < older_than)
            )
            return int(getattr(result, "rowcount", 0) or 0)
