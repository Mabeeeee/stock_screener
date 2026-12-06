"""Horaires de séance des places, pour savoir quand rafraîchir les cours.

Une place est **active** de l'ouverture jusqu'à 30 minutes après la clôture : le temps du
fixing de clôture et du différé de Yahoo (≈ 15 min), pour récupérer la vraie clôture du jour.
Jours de semaine seulement ; les jours fériés ne sont pas gérés (une synchronisation un jour
férié ne trouve rien de nouveau, elle ne coûte qu'un appel).
Les fuseaux (`zoneinfo`) gèrent les changements d'heure, décalés entre l'Europe et les
États-Unis.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

ACTIVE_AFTER_CLOSE = timedelta(minutes=30)


@dataclass(frozen=True)
class TradingHours:
    tz: ZoneInfo
    open: time
    close: time


def _hours(tz: str, open_: str, close: str) -> TradingHours:
    return TradingHours(ZoneInfo(tz), time.fromisoformat(open_), time.fromisoformat(close))


_PARIS = _hours("Europe/Paris", "09:00", "17:30")
_AMSTERDAM = _hours("Europe/Amsterdam", "09:00", "17:30")
_BRUSSELS = _hours("Europe/Brussels", "09:00", "17:30")
_LISBON = _hours("Europe/Lisbon", "08:00", "16:30")
_DUBLIN = _hours("Europe/Dublin", "08:00", "16:30")
_MILAN = _hours("Europe/Rome", "09:00", "17:30")
_OSLO = _hours("Europe/Oslo", "09:00", "16:20")
_GERMAN_FLOOR = _hours("Europe/Berlin", "08:00", "22:00")  # Francfort, Munich, Stuttgart
_NEW_YORK = _hours("America/New_York", "09:30", "16:00")

# Code MIC (voir referential/markets.py) -> horaires.
HOURS: dict[str, TradingHours] = {
    # Euronext
    "XPAR": _PARIS, "ALXP": _PARIS, "XMLI": _PARIS,
    "XAMS": _AMSTERDAM,
    "XBRU": _BRUSSELS, "ALXB": _BRUSSELS, "MLXB": _BRUSSELS,
    "XLIS": _LISBON, "ALXL": _LISBON, "ENXL": _LISBON,
    "XMSM": _DUBLIN, "XESM": _DUBLIN,
    "MTAA": _MILAN, "EXGM": _MILAN,
    "XOSL": _OSLO, "XOAS": _OSLO, "MERK": _OSLO,
    # Autres places européennes
    "XETR": _hours("Europe/Berlin", "09:00", "17:30"),
    "XFRA": _GERMAN_FLOOR, "XMUN": _GERMAN_FLOOR, "XSTU": _GERMAN_FLOOR,
    "XLON": _hours("Europe/London", "08:00", "16:30"),
    "XSWX": _hours("Europe/Zurich", "09:00", "17:30"),
    "XMAD": _hours("Europe/Madrid", "09:00", "17:30"),
    "XWBO": _hours("Europe/Vienna", "09:00", "17:30"),
    "XSTO": _hours("Europe/Stockholm", "09:00", "17:30"),
    "XCSE": _hours("Europe/Copenhagen", "09:00", "17:00"),
    "XHEL": _hours("Europe/Helsinki", "10:00", "18:30"),
    # Amérique du Nord
    "XNAS": _NEW_YORK, "XNYS": _NEW_YORK, "XASE": _NEW_YORK,
    "ARCX": _NEW_YORK, "BATS": _NEW_YORK, "OTCM": _NEW_YORK,
    "XTSE": _hours("America/Toronto", "09:30", "16:00"),
}  # fmt: skip

# Place inconnue (« YH:xxx ») : large, mais sans risque.
DEFAULT_HOURS = _hours("Europe/Paris", "08:00", "22:00")


def hours_for(mic: str) -> TradingHours:
    return HOURS.get(mic, DEFAULT_HOURS)


def is_active(mic: str, now: datetime) -> bool:
    """La place est-elle en séance (ou dans les 30 minutes qui suivent la clôture) ?"""
    hours = hours_for(mic)
    local = now.astimezone(hours.tz)
    if local.weekday() >= 5:
        return False
    start = datetime.combine(local.date(), hours.open, tzinfo=hours.tz)
    end = datetime.combine(local.date(), hours.close, tzinfo=hours.tz) + ACTIVE_AFTER_CLOSE
    return start <= local < end


# Un cours est « ancien » si sa place est en séance et qu'il a plus de 40 minutes :
# différé Yahoo (≈ 15 min) + barre de 5 min + cycle de 5 min, avec de la marge.
STALE_AFTER = timedelta(minutes=40)


def is_stale(mic: str, ticker: str | None, as_of: datetime | None, now: datetime) -> bool:
    """Place en séance et cours absent ou trop vieux ; jamais pour une valeur sans ticker."""
    if not ticker or not is_active(mic, now):
        return False
    return as_of is None or now - as_of > STALE_AFTER
