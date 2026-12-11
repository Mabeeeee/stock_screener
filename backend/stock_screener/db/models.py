"""Modèles SQLModel, miroir de `migrations/*.sql`.

Le schéma est défini par les scripts SQL (jamais par `create_all`) ; ces classes servent à
lire et écrire. Un test vérifie que les deux restent alignés.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlmodel import Field, SQLModel

from stock_screener.db.types import DecimalText, EnumText, UTCDateTime, utc_now
from stock_screener.domain.announcements import Category
from stock_screener.domain.enums import (
    AccountKind,
    BarInterval,
    DrawingKind,
    InstrumentKind,
    ListingSource,
    Source,
    TradeKind,
)


class Account(SQLModel, table=True):
    __tablename__ = "account"

    id: int | None = Field(default=None, primary_key=True)
    broker: str
    number: str
    kind: AccountKind = Field(sa_type=EnumText(AccountKind))
    label: str


class Instrument(SQLModel, table=True):
    __tablename__ = "instrument"

    id: int | None = Field(default=None, primary_key=True)
    isin: str | None = Field(default=None, unique=True)  # inconnu si trouvée par nom sur Yahoo
    name: str
    kind: InstrumentKind = Field(default=InstrumentKind.STOCK, sa_type=EnumText(InstrumentKind))
    country: str | None = None
    search_name: str = ""  # nom normalisé, voir referential/normalize.py


class Listing(SQLModel, table=True):
    __tablename__ = "listing"

    id: int | None = Field(default=None, primary_key=True)
    instrument_id: int = Field(foreign_key="instrument.id")
    mic: str
    ticker: str | None = None
    currency: str
    is_pricing: bool = False
    market: str | None = None  # libellé lisible : "Euronext Growth Paris", "NASDAQ"…
    source: ListingSource = Field(default=ListingSource.MANUAL, sa_type=EnumText(ListingSource))


class Trade(SQLModel, table=True):
    __tablename__ = "trade"

    id: int | None = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="account.id")
    instrument_id: int = Field(foreign_key="instrument.id")
    listing_id: int | None = Field(default=None, foreign_key="listing.id")
    kind: TradeKind = Field(sa_type=EnumText(TradeKind))
    executed_at: datetime = Field(sa_type=UTCDateTime)
    time_known: bool = True
    date_known: bool = True  # False : ouverture saisie sans date (entre au cours du marché)
    quantity: Decimal = Field(sa_type=DecimalText)
    price: Decimal = Field(sa_type=DecimalText)
    currency: str
    fx_rate: Decimal | None = Field(default=None, sa_type=DecimalText)
    gross_eur: Decimal = Field(sa_type=DecimalText)
    fees_eur: Decimal = Field(default=Decimal(0), sa_type=DecimalText)
    net_eur: Decimal = Field(sa_type=DecimalText)
    source: Source = Field(sa_type=EnumText(Source))
    source_ref: str | None = None
    note: str | None = None
    created_at: datetime = Field(default_factory=utc_now, sa_type=UTCDateTime)


class Ttf(SQLModel, table=True):
    __tablename__ = "ttf"

    id: int | None = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="account.id")
    instrument_id: int = Field(foreign_key="instrument.id")
    trade_date: date
    quantity: Decimal = Field(sa_type=DecimalText)
    base_eur: Decimal = Field(sa_type=DecimalText)
    rate: Decimal = Field(sa_type=DecimalText)
    amount_eur: Decimal = Field(sa_type=DecimalText)
    source: Source = Field(sa_type=EnumText(Source))
    created_at: datetime = Field(default_factory=utc_now, sa_type=UTCDateTime)


class Pocket(SQLModel, table=True):
    __tablename__ = "pocket"

    id: int | None = Field(default=None, primary_key=True)
    name: str
    sort_order: int = 0
    created_at: datetime = Field(default_factory=utc_now, sa_type=UTCDateTime)


class PocketMember(SQLModel, table=True):
    __tablename__ = "pocket_member"

    pocket_id: int = Field(foreign_key="pocket.id", primary_key=True)
    instrument_id: int = Field(foreign_key="instrument.id", primary_key=True)


class RecentView(SQLModel, table=True):
    """Valeur consultée dans l'Analyse : une ligne par valeur, la dernière consultation."""

    __tablename__ = "recent_view"

    instrument_id: int = Field(foreign_key="instrument.id", primary_key=True)
    viewed_at: datetime = Field(sa_type=UTCDateTime)


class Drawing(SQLModel, table=True):
    """Tracé du graphique de l'Analyse (voir migrations/0006_drawing.sql)."""

    __tablename__ = "drawing"

    id: int | None = Field(default=None, primary_key=True)
    instrument_id: int = Field(foreign_key="instrument.id")
    kind: DrawingKind = Field(sa_type=EnumText(DrawingKind))
    t1: int | None = None  # secondes UTC
    p1: float
    t2: int | None = None
    p2: float | None = None
    created_at: datetime = Field(default_factory=utc_now, sa_type=UTCDateTime)


class PriceBar(SQLModel, table=True):
    __tablename__ = "price_bar"

    listing_id: int = Field(foreign_key="listing.id", primary_key=True)
    interval: BarInterval = Field(sa_type=EnumText(BarInterval), primary_key=True)
    ts: datetime = Field(sa_type=UTCDateTime, primary_key=True)
    open: float
    high: float
    low: float
    close: float
    volume: int | None = None


class FxBar(SQLModel, table=True):
    """Taux de change : unités de `currency` pour 1 € (cache, comme `price_bar`)."""

    __tablename__ = "fx_bar"

    currency: str = Field(primary_key=True)
    interval: BarInterval = Field(sa_type=EnumText(BarInterval), primary_key=True)
    ts: datetime = Field(sa_type=UTCDateTime, primary_key=True)
    close: float


class AppMeta(SQLModel, table=True):
    """Réglages et horodatages internes (clé / valeur)."""

    __tablename__ = "app_meta"

    key: str = Field(primary_key=True)
    value: str


class FundamentalsFetch(SQLModel, table=True):
    """Dernière lecture des comptes annuels d'une valeur (voir migrations/0007_fundamentals.sql)."""

    __tablename__ = "fundamentals_fetch"

    instrument_id: int = Field(foreign_key="instrument.id", primary_key=True)
    ticker: str
    source: str
    currency: str | None = None
    sector: str | None = None
    industry: str | None = None
    fetched_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    attempted_at: datetime = Field(sa_type=UTCDateTime)
    error: str | None = None


class FundamentalValue(SQLModel, table=True):
    """Un poste d'un exercice (montant brut, devise des comptes)."""

    __tablename__ = "fundamental_value"

    instrument_id: int = Field(foreign_key="instrument.id", primary_key=True)
    period_end: date = Field(primary_key=True)
    metric: str = Field(primary_key=True)
    value: float
    estimated: bool = False


class Announcement(SQLModel, table=True):
    """Annonce d'une valeur (voir migrations/0008_announcements.sql)."""

    __tablename__ = "announcement"

    id: int | None = Field(default=None, primary_key=True)
    instrument_id: int = Field(foreign_key="instrument.id")
    source: str  # INFO_FINANCIERE | GOOGLE_NEWS | YAHOO | AMF
    external_id: str
    published_at: datetime = Field(sa_type=UTCDateTime)
    category: Category = Field(sa_type=EnumText(Category))
    subtype: str | None = None
    title: str
    publisher: str | None = None
    url: str | None = None
    alt_url: str | None = None
    language: str | None = None
    pending: bool = False


class InsiderTradeRow(SQLModel, table=True):
    """Transaction d'une déclaration de dirigeant."""

    __tablename__ = "insider_trade"

    announcement_id: int = Field(foreign_key="announcement.id", primary_key=True)
    seq: int = Field(primary_key=True)
    person: str | None = None
    nature: str
    trade_date: date | None = None
    price: float | None = None
    volume: float | None = None
    currency: str | None = None
    instrument: str | None = None
    plan: bool | None = None


class AnnouncementFetch(SQLModel, table=True):
    __tablename__ = "announcement_fetch"

    instrument_id: int = Field(foreign_key="instrument.id", primary_key=True)
    source: str = Field(primary_key=True)
    fetched_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    attempted_at: datetime = Field(sa_type=UTCDateTime)
    error: str | None = None


class AnnouncementSettings(SQLModel, table=True):
    __tablename__ = "announcement_settings"

    instrument_id: int = Field(foreign_key="instrument.id", primary_key=True)
    press_name: str | None = None  # None : nom déduit de celui de la valeur
    amf_issuer_id: str | None = None  # « jeton » AMF ; None : pas (encore) trouvé
    amf_issuer_name: str | None = None
    amf_checked_at: datetime | None = Field(default=None, sa_type=UTCDateTime)


class DocumentText(SQLModel, table=True):
    """Texte extrait d'un document, par URL (voir migrations/0009_ai.sql)."""

    __tablename__ = "document_text"

    url: str = Field(primary_key=True)
    fetched_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    attempted_at: datetime = Field(sa_type=UTCDateTime)
    pages: int | None = None  # pages lues
    text: str | None = None
    error: str | None = None


class AiSummary(SQLModel, table=True):
    """Dernière synthèse IA d'une valeur."""

    __tablename__ = "ai_summary"

    instrument_id: int = Field(foreign_key="instrument.id", primary_key=True)
    dossier_hash: str
    model: str
    created_at: datetime = Field(sa_type=UTCDateTime)
    content: str
