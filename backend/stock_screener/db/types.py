"""Types de colonnes : montants exacts et horodatages UTC dans SQLite.

SQLite n'a ni type décimal ni type date : on stocke du texte, dans un format choisi pour
rester exact (Decimal) et triable (dates ISO en UTC).
"""

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import String
from sqlalchemy.types import TypeDecorator

UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class DecimalText(TypeDecorator[Decimal]):
    """Decimal stocké en texte : aucune perte (pas de 176,40999999)."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, float):
            raise TypeError("Montant en float refusé : utiliser Decimal (ou une chaîne)")
        return str(Decimal(value))

    def process_result_value(self, value, dialect):
        return None if value is None else Decimal(value)


class UTCDateTime(TypeDecorator[datetime]):
    """Horodatage stocké en UTC, format `YYYY-MM-DDTHH:MM:SSZ` (triable en texte).

    N'accepte que des datetime avec fuseau ; relu avec `tzinfo=UTC`. Précision : la seconde.
    """

    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError(f"Horodatage sans fuseau refusé : {value!r}")
        return value.astimezone(UTC).strftime(UTC_FORMAT)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return datetime.strptime(value, UTC_FORMAT).replace(tzinfo=UTC)


class EnumText(TypeDecorator[StrEnum]):
    """StrEnum stocké par sa valeur, relu comme membre de l'énumération."""

    impl = String
    cache_ok = True

    def __init__(self, enum_cls: type[StrEnum]):
        super().__init__()
        self.enum_cls = enum_cls

    def process_bind_param(self, value, dialect):
        return None if value is None else self.enum_cls(value).value

    def process_result_value(self, value, dialect):
        return None if value is None else self.enum_cls(value)


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)
