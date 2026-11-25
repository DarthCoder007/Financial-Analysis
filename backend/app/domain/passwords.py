"""Password policy (pure). mobile/src/lib/password.ts shows the same rules while typing: keep the
two in step. A letter is a character with case, so the rules mean the same in both languages."""

import unicodedata
from enum import StrEnum

MIN_LENGTH = 8
MAX_LENGTH = 128
DIGITS = "0123456789"


class PasswordRule(StrEnum):
    MIN_LENGTH = "min_length"
    UPPERCASE = "uppercase"
    LOWERCASE = "lowercase"
    DIGIT = "digit"
    SPECIAL = "special"


def normalize(password: str) -> str:
    """Keyboards encode the same accented letter or full-width digit differently."""
    return unicodedata.normalize("NFKC", password)


def missing_rules(password: str) -> list[PasswordRule]:
    text = normalize(password)
    met = {
        PasswordRule.MIN_LENGTH: len(text) >= MIN_LENGTH,
        PasswordRule.UPPERCASE: any(c != c.lower() for c in text),
        PasswordRule.LOWERCASE: any(c != c.upper() for c in text),
        PasswordRule.DIGIT: any(c in DIGITS for c in text),
        PasswordRule.SPECIAL: any(_is_special(c) for c in text),
    }
    return [rule for rule in PasswordRule if not met[rule]]


def _is_special(c: str) -> bool:
    letter = c.lower() != c.upper()
    return not letter and c not in DIGITS and not c.isspace() and c.isprintable()
