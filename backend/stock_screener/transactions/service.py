"""Écriture dans le journal : une seule porte d'entrée pour la saisie et l'import.

Le journal fait foi : quantités, PRU et performances en sont toujours recalculés.
Règles (voir docs/import.md) :
- quantité > 0, valeur existante avec une cotation de référence ;
- montant net : calculé (cours x quantité ÷ taux ± frais) ou celui de l'avis, qui fait foi ;
  un écart de plus d'un centime avec le calcul est signalé ;
- une vente de plus de titres que détenus est signalée, pas bloquée (historique incomplet) ;
- une transaction importée d'un avis ne se modifie pas : on la supprime et on réimporte.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlmodel import Session, col, select

from stock_screener.db.models import Account, Instrument, Listing, Trade
from stock_screener.db.types import utc_now
from stock_screener.domain.currency import major_currency
from stock_screener.domain.enums import AccountKind, Source, TradeKind
from stock_screener.domain.positions import TradeEvent, compute_positions, paris_start_of_day

CENT = Decimal("0.01")
BROKER = "fortuneo"


class TransactionError(ValueError):
    """Saisie refusée (message lisible, affiché tel quel)."""


# --- Comptes ---------------------------------------------------------------------------


def list_accounts(session: Session) -> list[Account]:
    return list(session.exec(select(Account).order_by(col(Account.id))).all())


def create_account(session: Session, number: str, kind: AccountKind, label: str = "") -> Account:
    number = number.strip()
    if not number:
        raise TransactionError("Numéro de compte obligatoire (il figure sur tes avis)")
    existing = find_account(session, number)
    if existing is not None:
        raise TransactionError(f"Le compte {number} existe déjà")
    account = Account(broker=BROKER, number=number, kind=kind, label=label.strip() or kind.value)
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


def find_account(session: Session, number: str) -> Account | None:
    return session.exec(
        select(Account).where(Account.broker == BROKER, Account.number == number.strip())
    ).first()


# --- Saisie ----------------------------------------------------------------------------


@dataclass
class Written:
    trade: Trade
    warnings: list[str] = field(default_factory=list)


def _round(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def _pricing_listing(session: Session, instrument_id: int) -> Listing:
    if session.get(Instrument, instrument_id) is None:
        raise TransactionError(f"Valeur {instrument_id} inconnue")
    listing = session.exec(
        select(Listing).where(
            Listing.instrument_id == instrument_id, col(Listing.is_pricing).is_(True)
        )
    ).first()
    if listing is None:
        raise TransactionError("Cette valeur n'a pas de cotation de référence")
    return listing


def _account(session: Session, account_id: int) -> Account:
    account = session.get(Account, account_id)
    if account is None:
        raise TransactionError(f"Compte {account_id} inconnu")
    return account


def _positive(quantity: Decimal, label: str = "Quantité") -> None:
    if quantity <= 0:
        raise TransactionError(f"{label} : doit être positive")


def create_opening(
    session: Session,
    account_id: int,
    instrument_id: int,
    quantity: Decimal,
    pru_eur: Decimal,
    opened_on: date | None = None,
    note: str | None = None,
    now: datetime | None = None,
) -> Written:
    """Position d'ouverture (reprise de l'historique) : quantité x PRU frais inclus.

    Avec une date : à 00:00 heure de Paris ce jour-là. Sans date : au moment de la saisie,
    et elle entrera dans les performances au cours du marché (`date_known = False`).
    """
    _account(session, account_id)
    _pricing_listing(session, instrument_id)
    _positive(quantity)
    _positive(pru_eur, "PRU")
    now = now or utc_now()
    if opened_on is not None and opened_on > now.date():
        raise TransactionError("La date d'ouverture est dans le futur")
    amount = _round(quantity * pru_eur)
    trade = Trade(
        account_id=account_id,
        instrument_id=instrument_id,
        kind=TradeKind.OPENING,
        executed_at=paris_start_of_day(opened_on) if opened_on else now,
        time_known=False,
        date_known=opened_on is not None,
        quantity=quantity,
        price=pru_eur,
        currency="EUR",  # le PRU est en euros, frais inclus
        gross_eur=amount,
        fees_eur=Decimal(0),
        net_eur=amount,
        source=Source.MANUAL,
        note=note,
    )
    return _save(session, trade)


def create_trade(
    session: Session,
    account_id: int,
    instrument_id: int,
    kind: TradeKind,
    executed_at: datetime,
    quantity: Decimal,
    price: Decimal,
    fees_eur: Decimal = Decimal(0),
    fx_rate: Decimal | None = None,
    net_eur: Decimal | None = None,
    note: str | None = None,
    source: Source = Source.MANUAL,
    source_ref: str | None = None,
    listing_id: int | None = None,
    currency: str | None = None,
    gross_eur: Decimal | None = None,
    commit: bool = True,
) -> Written:
    """Achat ou vente. `price` en devise de cotation, `fx_rate` = unités de devise pour 1 €.

    Le net calculé est `brut + frais` (achat) ou `brut - frais` (vente) ; un net fourni (celui
    de l'avis) fait foi.
    """
    if kind is TradeKind.OPENING:
        raise TransactionError("Utiliser create_opening pour une position d'ouverture")
    _account(session, account_id)
    listing = _pricing_listing(session, instrument_id)
    _positive(quantity)
    _positive(price, "Cours")
    if fees_eur < 0:
        raise TransactionError("Frais : ne peuvent pas être négatifs")
    if executed_at.tzinfo is None:
        raise TransactionError("Heure d'exécution sans fuseau")
    currency = currency or listing.currency
    main, divisor = major_currency(currency)
    if main != "EUR" and not fx_rate:
        raise TransactionError(f"Taux de change obligatoire pour une valeur en {main}")
    rate = fx_rate if main != "EUR" else None
    if rate is not None and rate <= 0:
        raise TransactionError("Taux de change : doit être positif")

    computed_gross = _round(quantity * price / divisor / (rate or 1))
    gross = gross_eur if gross_eur is not None else computed_gross
    computed_net = gross + fees_eur if kind is TradeKind.BUY else gross - fees_eur
    warnings = []
    if gross_eur is not None and abs(gross_eur - computed_gross) > CENT:
        warnings.append(f"Montant brut de {gross_eur} € différent du calcul ({computed_gross} €)")
    if net_eur is not None and abs(net_eur - computed_net) > CENT:
        warnings.append(
            f"Montant net de {net_eur} € différent du calcul ({computed_net} €) : "
            "le montant saisi fait foi"
        )
    trade = Trade(
        account_id=account_id,
        instrument_id=instrument_id,
        listing_id=listing_id,
        kind=kind,
        executed_at=executed_at,
        time_known=True,
        quantity=quantity,
        price=price,
        currency=currency,
        fx_rate=rate,
        gross_eur=gross,
        fees_eur=fees_eur,
        net_eur=net_eur if net_eur is not None else computed_net,
        source=source,
        source_ref=source_ref,
        note=note,
    )
    if kind is TradeKind.SELL:
        held = held_before(session, account_id, instrument_id, executed_at)
        if quantity > held:
            warnings.append(
                f"Vente de {quantity} titres pour {held} détenus à cette date : "
                "historique incomplet (saisir une position d'ouverture ?)"
            )
    return _save(session, trade, warnings, commit)


def held_before(session: Session, account_id: int, instrument_id: int, moment: datetime) -> Decimal:
    trades = session.exec(
        select(Trade).where(Trade.account_id == account_id, Trade.instrument_id == instrument_id)
    ).all()
    events = [
        TradeEvent(
            t.id, t.instrument_id, t.kind, t.executed_at, t.quantity, t.net_eur, t.source_ref
        )
        for t in trades
        if t.executed_at < moment
    ]
    position = compute_positions(events).get(instrument_id)
    return position.quantity if position else Decimal(0)


def _save(
    session: Session, trade: Trade, warnings: list[str] | None = None, commit: bool = True
) -> Written:
    session.add(trade)
    if commit:
        session.commit()
        session.refresh(trade)
    else:
        session.flush()
    return Written(trade, warnings or [])


# --- Lecture, modification, suppression ------------------------------------------------


def list_trades(
    session: Session, instrument_id: int | None = None, account_id: int | None = None
) -> list[Trade]:
    query = select(Trade)
    if instrument_id is not None:
        query = query.where(Trade.instrument_id == instrument_id)
    if account_id is not None:
        query = query.where(Trade.account_id == account_id)
    return list(session.exec(query.order_by(col(Trade.executed_at).desc())).all())


def delete_trade(session: Session, trade_id: int) -> None:
    trade = session.get(Trade, trade_id)
    if trade is None:
        raise TransactionError(f"Transaction {trade_id} inconnue")
    session.delete(trade)
    session.commit()


def update_note(session: Session, trade_id: int, note: str | None) -> Trade:
    """Seule la note d'une transaction se modifie ; pour le reste : supprimer et ressaisir."""
    trade = session.get(Trade, trade_id)
    if trade is None:
        raise TransactionError(f"Transaction {trade_id} inconnue")
    trade.note = note
    session.add(trade)
    session.commit()
    session.refresh(trade)
    return trade
