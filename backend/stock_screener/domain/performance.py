"""Performance sur une période, avec neutralisation des achats et des ventes.

Voir docs/calculs.md. Pour chaque pas de temps k (du point k-1 au point k) :

    Entrées_k = achats et ouvertures du pas (net, frais inclus) + TTF du pas
    Sorties_k = ventes du pas (net encaissé)
    rendement_k = (V_k + Sorties_k) / (V_{k-1} + Entrées_k) - 1
    gain_k      =  V_k + Sorties_k  -  V_{k-1} - Entrées_k

Achats comptés en début de pas, ventes en fin de pas. En % : rendements enchaînés
(pondéré par le temps) ; en € : somme des gains (le vrai gain, flux neutralisés).
Une position d'ouverture saisie **sans date** entre au cours du marché (sa valeur au point
où elle apparaît), pas à son PRU : sinon l'écart PRU / cours passerait pour un gain du jour.
"""

import calendar
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import StrEnum

from stock_screener.domain.bars import session_ts
from stock_screener.domain.enums import TradeKind
from stock_screener.domain.positions import PARIS, paris_date
from stock_screener.domain.valuation import (
    AccountEvents,
    PriceSource,
    holdings_at,
    position_value,
    price_at,
)

_DAY = timedelta(days=1)
WEEK_SLOT = timedelta(minutes=30)


class Period(StrEnum):
    DAY = "1D"
    WEEK = "1W"
    MONTH = "1M"
    QUARTER = "3M"
    HALF = "6M"
    YTD = "YTD"
    THREE_YEARS = "3Y"
    FIVE_YEARS = "5Y"


@dataclass(frozen=True)
class Point:
    instant: datetime  # tout ce qui est disponible / exécuté jusqu'à cet instant compte
    label: int | str  # pour Lightweight Charts : secondes UTC (intraday) ou YYYY-MM-DD


def _minus_months(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def period_start(period: Period, today: date) -> date:
    """Premier jour de la période (les périodes intraday ont leur propre règle)."""
    match period:
        case Period.WEEK:
            return today - timedelta(days=6)
        case Period.MONTH:
            return _minus_months(today, 1)
        case Period.QUARTER:
            return _minus_months(today, 3)
        case Period.HALF:
            return _minus_months(today, 6)
        case Period.YTD:
            return date(today.year, 1, 1)
        case Period.THREE_YEARS:
            return _minus_months(today, 36)
        case Period.FIVE_YEARS:
            return _minus_months(today, 60)
    return today


def _daily_point(day: date) -> Point:
    return Point(session_ts(day) + _DAY, day.isoformat())


def _intraday_point(instant: datetime) -> Point:
    return Point(instant, int(instant.timestamp()))


def build_points(
    period: Period,
    now: datetime,
    daily_dates: Iterable[date],
    intraday_instants: Iterable[datetime],
    flow_dates: Iterable[date] = (),
) -> list[Point]:
    """Points de la courbe ; le premier est la référence (clôture d'avant la période).

    `daily_dates` : séances qui ont un cours (et jours de transactions) ;
    `intraday_instants` : heures de disponibilité des cours intraday (`availability`) ;
    `flow_dates` : jours de transactions. En hebdomadaire, ils gardent leur point, ainsi que
    la séance qui les précède : le rendement pondéré par le temps n'est exact que si l'on
    valorise juste avant et juste après chaque flux.
    """
    dates = sorted(set(daily_dates))
    today = now.astimezone(PARIS).date()
    instants = sorted(i for i in set(intraday_instants) if i <= now)

    if period is Period.DAY:
        if not instants:  # pas de 5 min en cache : les deux dernières séances
            return [_daily_point(d) for d in dates[-2:]]
        last_day = instants[-1].date()
        points = [_intraday_point(i) for i in instants if i.date() == last_day]
        # Référence : clôture de la séance précédente, affichée 5 min avant le premier point.
        return [Point(session_ts(last_day), points[0].label - 300), *points]

    start = period_start(period, today)
    if period is Period.WEEK and instants:
        window = [i for i in instants if i.date() >= start]
        if window:
            slots = sorted({_ceil(i, WEEK_SLOT) for i in window})
            slots[-1] = min(slots[-1], window[-1])  # pas de point dans le futur
            points = [_intraday_point(s) for s in slots]
            reference = Point(session_ts(window[0].date()), points[0].label - 1800)
            return [reference, *points]

    in_period = [d for d in dates if start <= d <= today]
    before = [d for d in dates if d < start]
    if period in (Period.THREE_YEARS, Period.FIVE_YEARS):
        keep = set(_last_of_each_week(in_period))
        for day in flow_dates:
            if start <= day <= today:
                keep.add(day)
                previous = [d for d in in_period if d < day]
                if previous:
                    keep.add(previous[-1])
        in_period = sorted(keep)
    # Référence : dernière séance avant la période, sinon la veille de son premier jour.
    reference = _daily_point(before[-1] if before else start - _DAY)
    return [reference, *(_daily_point(d) for d in in_period)]


def _ceil(instant: datetime, step: timedelta) -> datetime:
    epoch = datetime(1970, 1, 1, tzinfo=instant.tzinfo)
    slots = -(-(instant - epoch) // step)
    return epoch + slots * step


def _last_of_each_week(days: list[date]) -> list[date]:
    by_week: dict[tuple[int, int], date] = {}
    for day in days:
        by_week[day.isocalendar()[:2]] = day  # triés : le dernier gagne
    return sorted(by_week.values())


# --- Calcul ----------------------------------------------------------------------------


@dataclass(frozen=True)
class PerfPoint:
    label: int | str
    value_eur: float
    gain_eur: float  # gain cumulé depuis la référence, flux neutralisés
    return_pct: float  # rendement cumulé (ratio), pondéré par le temps


@dataclass
class Contribution:
    """Ce qu'une valeur a apporté sur la période (pour la perf d'une ligne)."""

    start_eur: float = 0.0
    end_eur: float = 0.0
    inflow_eur: float = 0.0
    outflow_eur: float = 0.0

    @property
    def gain_eur(self) -> float:
        return self.end_eur + self.outflow_eur - self.start_eur - self.inflow_eur

    @property
    def return_pct(self) -> float | None:
        base = self.start_eur + self.inflow_eur
        return (self.end_eur + self.outflow_eur) / base - 1 if base > 0 else None


@dataclass
class Performance:
    points: list[PerfPoint]
    contributions: dict[int, Contribution] = field(default_factory=dict)

    @property
    def start_value_eur(self) -> float:
        return self.points[0].value_eur if self.points else 0.0

    @property
    def end_value_eur(self) -> float:
        return self.points[-1].value_eur if self.points else 0.0

    @property
    def gain_eur(self) -> float:
        return self.points[-1].gain_eur if self.points else 0.0

    @property
    def return_pct(self) -> float:
        return self.points[-1].return_pct if self.points else 0.0


@dataclass(frozen=True)
class _Flow:
    instant: datetime
    instrument_id: int
    inflow: float
    outflow: float
    at_market: float | None = None  # quantité d'une ouverture sans date (entre au cours)


def _flows(accounts: Mapping[int, AccountEvents]) -> list[_Flow]:
    flows = []
    for events in accounts.values():
        first_buy: dict[tuple[int, date], datetime] = {}
        for t in events.trades:
            if t.kind is TradeKind.SELL:
                flows.append(_Flow(t.executed_at, t.instrument_id, 0.0, float(t.net_eur)))
            elif t.kind is TradeKind.OPENING and not t.date_known:
                flows.append(
                    _Flow(t.executed_at, t.instrument_id, float(t.net_eur), 0.0, float(t.quantity))
                )
            else:
                flows.append(_Flow(t.executed_at, t.instrument_id, float(t.net_eur), 0.0))
                key = (t.instrument_id, paris_date(t.executed_at))
                if key not in first_buy or t.executed_at < first_buy[key]:
                    first_buy[key] = t.executed_at
        for ttf in events.ttfs:
            # Comptée avec le premier achat du jour (comme dans le PRU), sinon en début de journée.
            moment = first_buy.get(
                (ttf.instrument_id, ttf.trade_date),
                datetime.combine(ttf.trade_date, time.min, tzinfo=PARIS),
            )
            flows.append(_Flow(moment, ttf.instrument_id, float(ttf.amount_eur), 0.0))
    flows.sort(key=lambda f: f.instant)
    return flows


def evaluate(
    points: list[Point],
    accounts: Mapping[int, AccountEvents],
    sources: Mapping[int, PriceSource],
) -> Performance:
    """Valeur, gain et rendement cumulés à chaque point ; `points[0]` est la référence."""
    if not points:
        return Performance([])
    instants = [p.instant for p in points]
    priced = {iid: price_at(source, instants).eur for iid, source in sources.items()}
    flows = _flows(accounts)

    values: list[dict[int, float]] = []
    for k, instant in enumerate(instants):
        held = holdings_at(accounts, instant)
        values.append(
            {
                iid: position_value(
                    h.quantity, h.cost_eur, priced.get(iid, [None] * len(instants))[k]
                )
                for iid, h in held.items()
                if h.quantity
            }
        )

    contributions: dict[int, Contribution] = defaultdict(Contribution)
    for iid, v in values[0].items():
        contributions[iid].start_eur = v
    for iid, v in values[-1].items():
        contributions[iid].end_eur = v

    result = [PerfPoint(points[0].label, sum(values[0].values()), 0.0, 0.0)]
    gain, growth, f = 0.0, 1.0, 0
    while f < len(flows) and flows[f].instant <= instants[0]:
        f += 1  # déjà dans la valeur de référence
    for k in range(1, len(points)):
        inflow = outflow = 0.0
        while f < len(flows) and flows[f].instant <= instants[k]:
            flow = flows[f]
            amount = flow.inflow
            if flow.at_market is not None:
                price = priced.get(flow.instrument_id, [None] * len(instants))[k]
                amount = flow.at_market * price if price is not None else flow.inflow
            inflow += amount
            outflow += flow.outflow
            contributions[flow.instrument_id].inflow_eur += amount
            contributions[flow.instrument_id].outflow_eur += flow.outflow
            f += 1
        before, after = result[-1].value_eur, sum(values[k].values())
        base = before + inflow
        if base > 0:
            growth *= (after + outflow) / base
        gain += after + outflow - before - inflow
        result.append(PerfPoint(points[k].label, after, gain, growth - 1))
    return Performance(_trim_leading(result), dict(contributions))


def _trim_leading(points: list[PerfPoint]) -> list[PerfPoint]:
    """Portefeuille créé en cours de période : la courbe part de la veille du premier achat."""
    first = next((k for k, p in enumerate(points) if p.value_eur or p.gain_eur), None)
    if first is None or first <= 1:
        return points
    return points[first - 1 :]
