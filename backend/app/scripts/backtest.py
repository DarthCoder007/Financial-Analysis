"""Backtests scenario probabilities on live historical prices and writes a Markdown report.

Usage (from backend/, network required, takes a few minutes):
    uv run python -m app.scripts.backtest [--out ../docs/backtest/report.md]
"""

import argparse
import asyncio
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import structlog

from app.analysis.backtest import (
    SCENARIO_V1,
    bucket_table,
    drift_adjusted_gain,
    evaluate,
    fit,
    frequencies,
    hit_rate,
    probabilities,
    rank_ic,
    score_history,
    with_outcomes,
)
from app.analysis.scoring import (
    SCENARIO_MEDIUM,
    SCENARIO_SHORT,
    SCORING_VERSION,
    ScenarioParams,
)
from app.core.config import Settings
from app.domain.symbols import parse_symbol
from app.providers.http import build_http_client
from app.providers.registry import build_registry
from app.schemas.common import Interval

log = structlog.get_logger(__name__)

SYMBOLS = (
    *("BIST:THYAO", "BIST:GARAN", "BIST:ASELS", "BIST:EREGL"),
    *("BIST:TUPRS", "BIST:KCHOL", "BIST:BIMAS", "BIST:SISE"),
    *("NASDAQ:AAPL", "NASDAQ:MSFT", "NASDAQ:NVDA", "NASDAQ:INTC"),
    *("NYSE:KO", "NYSE:JPM", "NYSE:XOM", "NYSE:BA"),
)
MIN_SCORE = 0.2  # |T| above this counts as a directional signal in the hit rate


@dataclass(frozen=True, slots=True)
class Study:
    title: str
    interval: Interval
    start: date
    warmup: int
    vol_window: int
    horizons: tuple[int, ...]
    unit: str
    split: str  # first test date; training rows end `gap_days` earlier (no overlap)
    gap_days: int
    published: ScenarioParams


STUDIES = (
    Study(
        title="Kısa vade (`short`, günlük bar)",
        interval=Interval.D1,
        start=date(2013, 1, 1),
        warmup=650,
        vol_window=60,
        horizons=(5, 10),
        unit="işlem günü",
        split="2022-01-01",
        gap_days=15,
        published=SCENARIO_SHORT,
    ),
    Study(
        title="Orta vade (`medium`, haftalık bar)",
        interval=Interval.W1,
        start=date(2003, 1, 1),
        warmup=260,
        vol_window=52,
        horizons=(4, 13),
        unit="hafta",
        split="2020-01-01",
        gap_days=100,
        published=SCENARIO_MEDIUM,
    ),
)


def _rows(args: tuple[str, Study, pd.DataFrame]) -> pd.DataFrame:
    """Scored bars of one asset for every horizon of the study (runs in a worker process)."""
    symbol, study, bars = args
    scored = score_history(bars, warmup=study.warmup, vol_window=study.vol_window)
    parts = [
        with_outcomes(scored, bars["close"], h).assign(horizon=h, symbol=symbol)
        for h in study.horizons
    ]
    return pd.concat(parts)


async def _fetch(study: Study, end: date) -> list[tuple[str, Study, pd.DataFrame]]:
    settings = Settings(
        _env_file=None, primary_market_provider="yfinance"
    )  # public price data only: no secrets needed
    jobs = []
    async with build_http_client(settings) as http:
        registry = build_registry(settings, http)
        for name in SYMBOLS:
            symbol = parse_symbol(name)
            provider = registry.price_provider_for(symbol, study.interval)
            frame = await provider.get_bars(symbol, study.interval, study.start, end)
            bars = frame.bars[frame.bars["close"] > 0]
            log.info("backtest_bars", symbol=name, bars=len(bars))
            jobs.append((name, study, bars))
    return jobs


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(r) + " |" for r in lines)


def _params(p: ScenarioParams) -> str:
    return f"gain {p.gain:.3f}, base {p.base:.3f}, U {p.uncertainty_gain:+.3f}"


def _triple(values: np.ndarray) -> str:
    return " / ".join(f"{x:.3f}" for x in values)


def _models_section(rows: pd.DataFrame, study: Study) -> list[str]:
    cut = pd.Timestamp(study.split, tz="UTC")
    train = rows[rows.index < cut - pd.Timedelta(days=study.gap_days)]
    test = rows[rows.index >= cut]
    train_outcome = train["outcome"].to_numpy()
    fitted = fit(train["score"].to_numpy(), train["uncertainty"].to_numpy(), train_outcome)
    gain, drift = drift_adjusted_gain(train["score"].to_numpy(), train_outcome)
    outcome = test["outcome"].to_numpy()
    score, unc = test["score"].to_numpy(), test["uncertainty"].to_numpy()
    candidates = [
        ("composite.v1", probabilities(score, unc, SCENARIO_V1)),
        ("Eşit olasılık (1/3)", np.full((len(test), 3), 1 / 3)),
        (
            "Eğitim sıklıkları (yukarı eğilim dahil)",
            np.tile(frequencies(train_outcome), (len(test), 1)),
        ),
        ("Eğitimde bulunan en iyi katsayılar", probabilities(score, unc, fitted)),
        (f"**{SCORING_VERSION}** (yayımlanan)", probabilities(score, unc, study.published)),
    ]
    body = []
    for name, probs in candidates:
        e = evaluate(probs, outcome)
        body.append([name, f"{e.log_loss:.4f}", f"{e.brier:.4f}", _triple(e.mean)])
    return [
        f"Eğitim: {len(train):,} satır (< {study.split}, {study.gap_days} gün boşluk) · "
        f"Test: {len(test):,} satır (≥ {study.split}).",
        f"Eğitimde bulunan katsayılar: {_params(fitted)}. Yayımlanan: {_params(study.published)}.",
        f"Yukarı eğilim ayrı parametre olarak tahmin edilirse: gain {gain:.3f}, eğilim "
        f"{drift:+.3f} (skorun eğilimden arındırılmış yön bilgisi).",
        "",
        _table(
            [
                "Model (test dönemi)",
                "Log-loss ↓",
                "Brier ↓",
                "Ort. tahmin: yükseliş / dengeli / düşüş",
            ],
            body,
        ),
        "",
        f"Test döneminde gerçekleşen: {_triple(frequencies(outcome))}.",
    ]


def _symbol_row(name: str, d: pd.DataFrame) -> list[str]:
    return [
        name,
        f"{len(d):,}",
        f"{rank_ic(d['score'], d['ret']):+.3f}",
        f"{(d['ret'] > 0).mean():.3f}",
        f"{hit_rate(d['score'], d['ret'], min_score=MIN_SCORE):.3f}",
    ]


def _horizon_section(rows: pd.DataFrame, study: Study, horizon: int) -> list[str]:
    data = rows[rows["horizon"] == horizon]
    table = bucket_table(data, [SCENARIO_V1, study.published])
    buckets = [
        [
            str(index).replace("-1.001", "-1.0"),
            f"{int(r['n']):,}",
            *(f"{r[c]:.3f}" for c in ("up", "bullish", "base", "bearish")),
            *(f"{r[f'p{i}_bullish']:.3f} / {r[f'p{i}_bearish']:.3f}" for i in (0, 1)),
        ]
        for index, r in table.iterrows()
    ]
    per_symbol = [_symbol_row(str(s), d) for s, d in data.groupby("symbol", sort=False)]
    return [
        f"### {horizon} {study.unit} sonrası",
        "",
        _table(
            [
                "Teknik skor T",
                "n",
                "Getiri > 0",
                "Yükseliş",
                "Dengeli",
                "Düşüş",
                "v1 tahmin yükseliş / düşüş",
                "v2 tahmin yükseliş / düşüş",
            ],
            buckets,
        ),
        "",
        _table(
            ["Varlık", "n", "Rank IC", "Getiri > 0", f"Yön isabeti (mutlak T > {MIN_SCORE})"],
            [*per_symbol, _symbol_row("**Toplam**", data)],
        ),
        "",
    ]


def render(results: list[tuple[Study, pd.DataFrame]], end: date) -> str:
    out = [
        f"# Backtest — {SCORING_VERSION}",
        "",
        f"Veri sonu: {end.isoformat()} · Üretim: `uv run python -m app.scripts.backtest`",
        "",
        "Her bar, yalnızca o ana kadarki veriyle üretim `technical_score` fonksiyonundan",
        "geçirilir. Haber geçmişi saklanmadığı için birleşik skor = teknik skordur; haber",
        "bileşeni bu testte **ölçülmemiştir**. Sınıf eşiği: log getiri ±0,5 · oynaklık · √bar.",
        "Pencereler örtüştüğü ve varlıklar birlikte hareket ettiği için n bağımsız gözlem sayısı",
        "değildir. Örneklem bugün hâlâ işlem gören büyük şirketlerdir (hayatta kalma yanlılığı).",
        "Geçmiş performans geleceğin göstergesi değildir; bu rapor yatırım tavsiyesi içermez.",
        "",
        f"Varlıklar ({len(SYMBOLS)}): {', '.join(SYMBOLS)}",
        "",
    ]
    for study, rows in results:
        out += [f"## {study.title}", "", *_models_section(rows, study), ""]
        for horizon in study.horizons:
            out += _horizon_section(rows, study, horizon)
    return "\n".join(out).rstrip() + "\n"


def main() -> None:
    end = datetime.now(UTC).date()
    default_dir = Path(__file__).resolve().parents[3] / "docs" / "backtest"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=default_dir / f"{end.isoformat()}-{SCORING_VERSION}.md"
    )
    out: Path = parser.parse_args().out
    results = []
    for study in STUDIES:
        jobs = asyncio.run(_fetch(study, end))
        with ProcessPoolExecutor() as pool:
            results.append((study, pd.concat(pool.map(_rows, jobs))))
        log.info("backtest_study_done", study=study.interval.value, rows=len(results[-1][1]))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(results, end), encoding="utf-8", newline="\n")
    log.info("backtest_report_written", path=str(out))


if __name__ == "__main__":
    main()
