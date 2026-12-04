"""Normalisation du texte pour la recherche, et contrôle des ISIN."""

import re
import unicodedata

_NOT_ALNUM = re.compile(r"[^a-z0-9]+")
_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


def normalize(text: str) -> str:
    """Minuscules, sans accents ni ponctuation, espaces simples.

    « L'Oréal » -> « l oreal », « Société Générale » -> « societe generale ».
    """
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    return _NOT_ALNUM.sub(" ", ascii_only).strip()


def is_isin(text: str) -> bool:
    """Format et clé de contrôle d'un ISIN (ISO 6166)."""
    code = text.strip().upper()
    if not _ISIN.match(code):
        return False
    digits = "".join(str(int(c, 36)) for c in code[:-1])  # lettres -> 10..35
    total = 0
    for i, d in enumerate(reversed(digits)):  # Luhn, en partant de la droite
        n = int(d) * (2 if i % 2 == 0 else 1)
        total += n - 9 if n > 9 else n
    return (10 - total % 10) % 10 == int(code[-1])


def country_of_isin(isin: str | None) -> str | None:
    """Pays d'émission (2 premières lettres) ; None pour les codes non géographiques."""
    if not isin:
        return None
    prefix = isin[:2].upper()
    return None if prefix in {"XS", "EU", "XC"} else prefix
