"""Dernier cours et variation du jour, à partir des barres en cache.

- Dernier cours : la barre quotidienne de la séance la plus récente. Yahoo la met à jour
  en direct pendant la séance, et c'est la seule à contenir la **clôture officielle** (fixing
  de 17:35 à Paris, après la dernière barre 5 min de 17:25).
  La dernière barre 5 min donne l'heure du cours ; elle donne aussi le prix quand Yahoo n'a
  pas encore créé la barre quotidienne de la séance (lundi matin…).
- Référence de la variation : la clôture quotidienne de la séance **précédente**.
  Le lundi, c'est donc la clôture du vendredi ; avant l'ouverture, on affiche la séance
  de la veille et sa variation.
"""

from dataclasses import dataclass
from datetime import date, datetime

from stock_screener.domain.bars import Bar


@dataclass(frozen=True)
class Quote:
    price: float
    as_of: datetime  # début de la dernière barre 5 min de la séance, sinon date de séance
    session: date  # séance du cours
    previous_close: float | None
    change: float | None  # en devise de cotation
    change_pct: float | None  # ratio : 0.0215 pour +2,15 %


def compute_quote(daily: list[Bar], intraday: list[Bar]) -> Quote | None:
    """`daily` et `intraday` triés par date ; None si aucun cours."""
    if not daily and not intraday:
        return None
    last_daily = daily[-1] if daily else None
    last_intraday = intraday[-1] if intraday else None
    if last_intraday and (last_daily is None or last_intraday.ts.date() > last_daily.ts.date()):
        # séance sans barre quotidienne encore : le prix vient du 5 min
        price, as_of, session = last_intraday.close, last_intraday.ts, last_intraday.ts.date()
    else:
        price, session = last_daily.close, last_daily.ts.date()
        same_session = last_intraday and last_intraday.ts.date() == session
        as_of = last_intraday.ts if same_session else last_daily.ts

    previous = next((b for b in reversed(daily) if b.ts.date() < session), None)
    if previous is None or not previous.close:
        return Quote(price, as_of, session, None, None, None)
    change = price - previous.close
    return Quote(price, as_of, session, previous.close, change, change / previous.close)
