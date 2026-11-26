"""Single source of truth for the legal disclaimer shown with every analytical output."""

from app.core.language import Lang, current_lang

__all__ = ["DISCLAIMERS", "DISCLAIMER_VERSION", "FORBIDDEN_PHRASES_TR", "Lang", "get_disclaimer"]


DISCLAIMER_VERSION = "2026-11-22.v1"

DISCLAIMERS: dict[Lang, str] = {
    Lang.TR: (
        "Bu içerik algoritmik ve istatistiksel modeller tarafından otomatik üretilmiştir; "
        "yatırım danışmanlığı kapsamında değildir ve kesin alım-satım tavsiyesi niteliği taşımaz. "
        "Geçmiş performans gelecekteki sonuçların göstergesi değildir. Yatırım kararlarınızı kendi "
        "araştırmanıza ve yetkili kurumların danışmanlığına dayanarak veriniz."
    ),
    Lang.EN: (
        "This content is generated automatically by algorithmic and statistical models; it is not "
        "investment advice and does not constitute a recommendation to buy or sell. Past "
        "performance is not indicative of future results. Base your investment decisions on your "
        "own research and on advice from licensed professionals."
    ),
}

# Phrases that must never appear in user-facing analytical text (enforced by LLM guards later).
FORBIDDEN_PHRASES_TR: tuple[str, ...] = (
    "tavsiye ederiz",
    "tavsiye ediyoruz",
    "kesinlikle alın",
    "kesinlikle satın",
    "mutlaka alın",
    "mutlaka satın",
    "garanti kazanç",
    "garantili",
    "kesin kazanç",
)


def get_disclaimer(lang: Lang | None = None) -> str:
    """The disclaimer in ``lang``, or in the language of the current request."""
    return DISCLAIMERS[lang or current_lang()]
