"""When a short company name in a Turkish text really means the listed company. Pure functions.

A title root ("Kontrolmatik" for "KONTROLMATİK TEKNOLOJİ ENERJİ VE MÜHENDİSLİK A.Ş.") is a weak
alias: many roots are everyday words, personal names, places, or brands of unlisted groups. A weak
alias counts only when
  - it is written like a proper name (word boundaries, capital letter),
  - a business word stands close to it, and
  - the text is not about sports.
Roots that mean something else too (AMBIGUOUS) are never an alias on their own.
"""

import re
from collections.abc import Sequence

from app.news.normalize import fold

NEAR = 8  # words before and after the name
_WORD = re.compile(r"[^\W_]+")


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Stems, matched at the beginning of a folded word.
_BUSINESS_STEMS = (
    *("hisse", "borsa", "temettu", "bilanco", "ciro", "hasilat", "sirket", "sermaye", "ihale"),
    *("sozlesme", "fabrika", "ihrac", "tahvil", "ortaklig", "yatirimci", "halka arz", "satin al"),
    *("siparis", "kredi", "fiyat", "teklif", "tesis", "kapasite", "devral", "birlesme", "santral"),
    *("bedelsiz", "bedelli", "geri alim", "genel mudur", "yonetim kurulu", "net kar", "faaliyet"),
    *("uretim", "yatirim", "holding", "analist", "araci kurum", "finansman", "spk"),
)
# Whole folded words.
_BUSINESS_WORDS = frozenset(
    {"bist", "kap", "ceo", "cfo", "milyon", "milyar", "tl", "dolar", "euro", "lot", "pay", "payi"}
    | {"paylari", "zarar", "kari", "favok", "ebitda", "anonim"}
)
_SPORT_STEMS = (
    *("futbol", "basketbol", "voleybol", "hentbol", "sampiyona", "sampiyonlar lig", "deplasman"),
    *("fikstur", "hakem", "kaleci", "golcu", "antrenman", "taraftar", "stadyum", "turnuva"),
    *("maratonu", "derbi", "forvet", "galibiyet", "maglub", "beraberlik", "sporcu", "play off"),
    *("super lig", "milli takim", "euroleague", "final four", "yari final", "ceyrek final"),
)
_SPORT_WORDS = frozenset({"mac", "maci", "macta", "macin", "gol", "golu", "lig", "ligi", "ligde"})
# Words that only finance texts use; they outweigh sports words (a club's balance sheet).
_FINANCE_STEMS = (
    *("hisse", "borsa", "temettu", "bilanco", "ciro", "hasilat", "sermaye", "tahvil", "halka arz"),
    *("sponsorluk gelir", "net kar", "bedelli", "bedelsiz", "kap a", "kap aciklama", "yatirimci"),
)

# Roots of listed companies that usually mean something else: everyday words, names of people and
# places, and brands whose owner is not the listed company.
AMBIGUOUS = _words(
    """
    adel adil adra ag ahlatci afyon akademi akdeniz akin akis aksu albayrak alfa alj altin altinay
    anadolu anatolia anel ard arena arf armada artemis arzum asce ata atakule atilim atlantis atlas
    avrasya avrupa aydem aytemiz bahadir bak bakirci balatacilar bantas barem baskent bati bayrak
    bera bereket besler best beta beyaz bien big bilici bilkom bin birikim birlik bizim blume bnp
    bogazici bor bosch bossa bulbuloglu burgan bursa buyuk can can2 casa cem ceo coca cosmos celebi
    cuhadaroglu dagi dap dardanel dct deger destek deva dimes dinamik ditas do dof dogan doganlar
    dogru dogu dogus doruk duran durukan e eczacibasi edip efor ege eker ekim ekinciler ekiz eko
    ekos elite emek emir empa enda ensari erciyas erciyes ersan ersu escort esen esenboga etiler
    europower eyg fade fair federal fibabanka figo fikret ford formul forte frigo fuzul galata gate
    gedik gediz gelecek gen genel gersan girisim global golden goldman goodyear gozde gokdeniz
    gubre guler gulermak gundogdu gunes guney gur haci halk hareket hat hayat hidropar hitit hoca
    horoz hub hun huner huzur hurriyet ic icbc icu idealist imas inallar indeks info ingram invest
    investco is isik isiklar istanbul iz izdemir izmir kafein kalekim kalkinma kalyon kap kapital
    karel karsu katilim kayseri kervan kervansaray kiler kirac kizilbuk koc koleksiyon konya koray
    korfez koza kristal kron kustur kutahya kuvva kuzey kuzugrup ldr lider lila limak link logo
    lokman loras luks luxera makim makina manas marbas margun marka marmara marmaris marshall mavi
    mazhar medya meka meksa menderes mercan merit merkez merko mert metro metropal mhr mia midas
    milk mint mistral misyon mlp mmc mng mogan mondi naturel nuh oba odas ofis oncu onur opet orge
    orma osmanli ostim otto oylum oyak oz ozak ozata ozden park pardus pasha pasifik pc peker
    penguen penta pera pergamon platform polisan prizma qua rainbow ral ray reeder rodrigo ronesans
    ruzy saat sa sanica sanko san saray savur say segmen selcuk selva seker servet sinpas sise smart
    soho sok soke sun sur silverline tab tam tarim tat tav tacirler tek tekno temel tf tgs tiryaki
    torunlar trabzon trend tur turk turkiye ucak ucay ufuk ulas ulaslar ulusal uluslararasi us usak
    ulker un unlu vakif vakko vera verusa viking visne volkswagen yaprak yatirim yayla yapi yeni
    yesil yibitas yigit yildiz yonga yukselen yuksel z zorlu ziraat
    """
)
# Ambiguous words that do not name a company together with a word of its trade either ("Avrupa
# Yatırım Bankası", "Türkiye Enerji Zirvesi").
PLACES = _words(
    """
    akdeniz anadolu anatolia ankara avrasya avrupa baskent bati bogazici bursa dogu ege federal
    genel global guney istanbul izmir karadeniz kayseri konya kuzey marmara merkez trabzon turk
    turkiye ulusal uluslararasi usak yeni buyuk bizim birlik milli
    """
)
# Parts of the names of foreign groups with a listed Turkish affiliate: news about the group.
FOREIGN = _words(
    """
    alcatel bnp bosch burgan carrier coca ford goldman goodyear icbc ingram marshall mondi
    volkswagen
    """
)
# Words of trades: alone or together they name no company.
TRADES = _words(
    """
    ambalaj arac beton bilgi bilgisayar bilisim boru celik cam cimento dagitim degerler demir deri
    dis doga elektrik elektronik emeklilik endustri endustriyel enerji fabrikalari faktoring
    filo finans finansal finansman gayrimenkul gaz gida girisim giyim grubu grup gubre guc gunes
    hava havacilik hayat hazir hizmetleri holding iletisim ilac imalat insaat isletmeleri kablo
    kagit kargo kimya kiralama kredi lojistik madencilik magazacilik makina maden malzemeleri medya
    menkul metal mobilya mucevher muhendislik ortakligi otel otomotiv pamuk pazarlama petrol
    plastik proje portfoy saglik sanayi savunma seramik sermayesi servis sigorta sinai sistemleri
    sut tarim tasimacilik tekstil teknik teknoloji teknolojileri telekom ticaret tohum turizm un
    uretim urunleri varlik ve yapi yatirim yatirimlar yatirimlari yazilim yem yenilenebilir
    yonetim yonetimi bankasi bank bankacilik
    """
)
# The next word says that a group is meant, not the listed company of that name.
_GROUP_NEXT = frozenset({"holding", "holdingin", "grubu", "grup", "grubunun", "ailesi", "vakfi"})
# "X Yatırım Araştırma Müdürü ... dedi": the company is where a quoted person works.
_QUOTED = ("yardimcisi", "analist", "uzman", "stratejist", "ekonomist", "arastirma", "danisman")


def cased_tokens(text: str) -> list[tuple[str, bool]]:
    """(folded word, written with a capital letter) in order; same words as normalize.tokens()."""
    found = []
    for match in _WORD.finditer(text):
        word = match.group()
        capital = word[0].isupper() or word[0].isdigit()
        found += [(t, capital) for t in fold(word).split()]
    return found


def _has_stem(words: Sequence[str], stems: Sequence[str]) -> bool:
    line = " " + " ".join(words)
    return any(f" {stem}" in line for stem in stems)


def is_sports(words: Sequence[str]) -> bool:
    """Sports wording without any finance wording (folded words of the whole text)."""
    sports = _has_stem(words, _SPORT_STEMS) or not _SPORT_WORDS.isdisjoint(words)
    return sports and not _has_stem(words, _FINANCE_STEMS)


def business_near(words: Sequence[str], start: int, length: int) -> bool:
    """A business word within NEAR words of the name at `start` (the name itself excluded)."""
    end = start + length
    before, after = words[max(0, start - NEAR) : start], words[end : end + NEAR]
    return any(
        not _BUSINESS_WORDS.isdisjoint(part) or _has_stem(part, _BUSINESS_STEMS)
        for part in (before, after)
    )


def means_other(words: Sequence[str], start: int, length: int) -> bool:
    """The name belongs to an unlisted group or to the employer of somebody who is quoted."""
    after = words[start + length : start + length + 4]
    return (bool(after) and after[0] in _GROUP_NEXT) or _has_stem(after, _QUOTED)


def weak_aliases(names: dict[str, tuple[str, ...]]) -> dict[tuple[str, ...], str]:
    """Title roots (one or two words) that belong to exactly one company: alias -> ticker.

    `names`: ticker -> company name without legal suffixes (folded).
    """
    owners: dict[tuple[str, ...], set[str]] = {}
    for ticker, name in names.items():
        for length in (1, 2):
            if len(name) > length:  # the complete name is an alias of its own
                owners.setdefault(name[:length], set()).add(ticker)
    found = {}
    for alias, tickers in owners.items():
        if len(tickers) == 1 and _distinctive(alias):
            (found[alias],) = tickers
    return found


def _distinctive(alias: tuple[str, ...]) -> bool:
    if alias[0] in FOREIGN or alias[0].isdigit():
        return False
    if len(alias) == 1:
        (word,) = alias
        return len(word) >= 4 and word not in AMBIGUOUS | TRADES | PLACES
    first, second = alias
    if len(first) < 2 or len(second) < 2 or second == "ve":
        return False
    if first in PLACES or first in TRADES:
        return second not in TRADES | AMBIGUOUS
    return True
