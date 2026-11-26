"""Request language: header parsing, the context helpers and the language of deterministic text."""

from datetime import UTC, date, datetime

import pytest

from app.analysis.facts import fday, fnum, fpct, fsigned
from app.analysis.invalidation import invalidation
from app.analysis.narrative import prompt_version
from app.core.disclaimer import DISCLAIMERS, get_disclaimer
from app.core.language import (
    Lang,
    Localized,
    both,
    current_lang,
    parse_accept_language,
    pick,
    use_lang,
)
from app.domain.fund_allocation import LABELS, AssetKind
from app.llm.guards import predictions, unsupported_structures
from app.llm.templates import load_prompt
from app.news import daily_summary


@pytest.mark.parametrize(
    ("header", "lang"),
    [
        (None, Lang.TR),
        ("", Lang.TR),
        ("tr", Lang.TR),
        ("tr-TR,tr;q=0.9,en;q=0.8", Lang.TR),
        ("en", Lang.EN),
        ("en-US,en;q=0.9", Lang.EN),
        ("de-DE,en;q=0.5", Lang.EN),  # the first language the server writes
        ("de-DE,fr", Lang.TR),
        ("*", Lang.TR),
    ],
)
def test_accept_language(header: str | None, lang: Lang) -> None:
    assert parse_accept_language(header) is lang


def test_context_helpers() -> None:
    assert current_lang() is Lang.TR  # the default for jobs and old clients
    with use_lang(Lang.EN):
        assert current_lang() is Lang.EN
        assert pick("evet", "yes") == "yes"
        assert Localized("evet", "yes").get() == "yes"
    assert pick("evet", "yes") == "evet"
    assert both(lambda: pick("bir", "one")) == Localized("bir", "one")


def test_number_formats() -> None:
    assert (fnum(1234.5), fpct(0.0423), fsigned(0.25)) == ("1.234,50", "%4,2", "+0,25")
    assert fday(date(2026, 11, 20)) == "20.11.2026"
    with use_lang(Lang.EN):
        assert (fnum(1234.5), fpct(-0.0423), fsigned(-0.25)) == ("1,234.50", "4.2%", "-0.25")
        assert fday(datetime(2026, 11, 20, 18, 0, tzinfo=UTC)) == "20 Nov 2026"


def _condition(**values: object) -> str:
    defaults: dict[str, object] = {
        "close": 100.0,
        "atr": 2.0,
        "support": [99.5, 97.0],
        "resistance": [103.0],
        "bullish": 0.4,
        "bearish": 0.2,
        "decimals": 2,
        "currency": "TRY",
    }
    got = invalidation(**(defaults | values))  # type: ignore[arg-type]
    assert got is not None
    return got.condition


def test_invalidation_in_english() -> None:
    with use_lang(Lang.EN):
        assert _condition() == "A daily close below ₺96.50 invalidates the bullish scenario"
        assert _condition(bullish=0.2, bearish=0.4, currency="USD", weekly=True) == (
            "A weekly close above $103.50 invalidates the bearish scenario"
        )
        assert _condition(close=0.859138, atr=0.004, decimals=6, nav=True, support=[]) == (
            "A published daily price below ₺0.851138 invalidates the bullish scenario"
        )
    assert _condition() == "96,50 ₺ altında günlük kapanış yükseliş senaryosunu geçersiz kılar"


def test_disclaimer_follows_the_request() -> None:
    assert get_disclaimer() == DISCLAIMERS[Lang.TR]
    with use_lang(Lang.EN):
        assert get_disclaimer() == DISCLAIMERS[Lang.EN]
        assert get_disclaimer(Lang.TR) == DISCLAIMERS[Lang.TR]  # an explicit choice wins


def test_prompts_per_language() -> None:
    assert prompt_version() == "analysis.v5"
    assert daily_summary.prompt_version() == "watchlist_summary.v1"
    with use_lang(Lang.EN):
        assert prompt_version() == "analysis.v5.en"
        assert daily_summary.prompt_version() == "watchlist_summary.v1.en"
        analysis = load_prompt(prompt_version()).text
        summary = load_prompt(daily_summary.prompt_version()).text
    assert "neutral English" in analysis
    assert "all text in English" in analysis
    assert "English bullets" in summary
    # The same rules: only the language and the examples differ.
    tr = load_prompt("analysis.v5").text
    assert analysis.count("\n") == tr.count("\n")
    assert analysis.count("Hard rules") == tr.count("Hard rules") == 1


def test_english_guards() -> None:
    assert predictions("THYAO will rise after the contract.") == ["will rise"]
    assert predictions("A clear opportunity for AAPL.") == ["opportunity"]
    assert predictions("ASELS disclosed a new contract worth USD 120 million.") == []
    context = "Bullish divergence: on 20 Nov 2026 the price made a lower low."
    assert unsupported_structures("The daily chart shows a bullish RSI divergence.", context) == []
    assert unsupported_structures("A bearish divergence appeared.", context) == [
        "negatif uyumsuzluk"
    ]
    assert unsupported_structures("This can stay a relief rally.", "") == ["tepki yükselişi"]


def test_fixed_texts_in_both_languages() -> None:
    for message in (
        daily_summary.EMPTY_MESSAGE,
        daily_summary.NO_WATCHLIST_MESSAGE,
        daily_summary.FUND_NOTE,
        *LABELS.values(),
    ):
        assert message.tr
        assert message.en
        assert message.tr != message.en or message.tr == "Normal"
    with use_lang(Lang.EN):
        assert LABELS[AssetKind.GOVERNMENT_DEBT].get() == "Government debt (bonds, bills)"
