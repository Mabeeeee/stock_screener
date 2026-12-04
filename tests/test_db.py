import sqlite3
from datetime import UTC, date, datetime
from decimal import Decimal as D

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, select

from stock_screener.db import migrate, open_database
from stock_screener.db.migrate import Migration, bundled_migrations
from stock_screener.db.models import Account, Instrument, Listing, Trade, Ttf
from stock_screener.domain.enums import AccountKind, Source, TradeKind
from stock_screener.domain.positions import PARIS


@pytest.fixture
def engine(tmp_path):
    return open_database(tmp_path / "test.sqlite")


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


def seed(session) -> tuple[Account, Instrument, Listing]:
    account = Account(broker="fortuneo", number="000", kind=AccountKind.PEA, label="PEA")
    instrument = Instrument(isin="FR0000121667", name="ESSILORLUXOTTICA", country="FR")
    session.add_all([account, instrument])
    session.flush()
    listing = Listing(
        instrument_id=instrument.id, mic="XPAR", ticker="EL.PA", currency="EUR", is_pricing=True
    )
    session.add(listing)
    session.commit()
    return account, instrument, listing


def make_trade(account, instrument, **overrides) -> Trade:
    values = dict(
        account_id=account.id,
        instrument_id=instrument.id,
        kind=TradeKind.BUY,
        executed_at=datetime(2026, 11, 20, 16, 49, 47, tzinfo=PARIS),
        quantity=D(6),
        price=D("175.10"),
        currency="EUR",
        gross_eur=D("1050.60"),
        fees_eur=D("3.68"),
        net_eur=D("1054.28"),
        source=Source.FORTUNEO_PDF,
        source_ref="00F2300326970101",
    )
    values.update(overrides)
    return Trade(**values)


def test_fresh_database_is_at_latest_version(tmp_path):
    path = tmp_path / "db.sqlite"
    assert migrate(path) == bundled_migrations()[-1].version
    assert migrate(path) == bundled_migrations()[-1].version  # idempotent
    assert not (tmp_path / "backups").exists()  # rien à sauvegarder pour une base neuve


def test_models_match_sql_schema(engine):
    """Les modèles SQLModel et les scripts SQL décrivent les mêmes colonnes."""
    with engine.connect() as conn:
        raw = conn.connection.dbapi_connection
        tables = {
            r[0]
            for r in raw.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        assert tables == set(SQLModel.metadata.tables)
        for name, table in SQLModel.metadata.tables.items():
            columns = {r[1] for r in raw.execute(f"PRAGMA table_info({name})")}
            assert columns == set(table.columns.keys()), name


def test_round_trip_is_exact(session):
    account, instrument, _ = seed(session)
    session.add(make_trade(account, instrument))
    session.add(
        Ttf(
            account_id=account.id,
            instrument_id=instrument.id,
            trade_date=date(2026, 11, 20),
            quantity=D(6),
            base_eur=D("1050.60"),
            rate=D("0.004"),
            amount_eur=D("4.20"),
            source=Source.FORTUNEO_PDF,
        )
    )
    session.commit()
    session.expire_all()

    stored = session.exec(select(Trade)).one()
    assert stored.net_eur == D("1054.28")
    assert isinstance(stored.net_eur, D)
    assert stored.kind is TradeKind.BUY
    assert stored.executed_at == datetime(2026, 11, 20, 15, 49, 47, tzinfo=UTC)
    assert session.exec(select(Ttf)).one().rate == D("0.004")


def test_floats_and_naive_datetimes_are_refused(session):
    account, instrument, _ = seed(session)
    session.add(make_trade(account, instrument, net_eur=1054.28))
    with pytest.raises(Exception, match="float"):
        session.commit()
    session.rollback()
    session.add(make_trade(account, instrument, executed_at=datetime(2026, 11, 20, 16, 49)))
    with pytest.raises(Exception, match="fuseau"):
        session.commit()


def test_same_reference_cannot_be_imported_twice(session):
    account, instrument, _ = seed(session)
    session.add(make_trade(account, instrument))
    session.commit()
    session.add(make_trade(account, instrument))
    with pytest.raises(IntegrityError):
        session.commit()


def test_manual_trades_without_reference_are_allowed(session):
    account, instrument, _ = seed(session)
    for _ in range(2):
        session.add(make_trade(account, instrument, source=Source.MANUAL, source_ref=None))
    session.commit()


def test_foreign_keys_are_enforced(session):
    account, _, _ = seed(session)
    session.add(make_trade(account, Instrument(id=999, isin="X" * 12, name="?")))
    with pytest.raises(IntegrityError):
        session.commit()


def test_single_pricing_listing_per_instrument(session):
    _, instrument, _ = seed(session)
    session.add(Listing(instrument_id=instrument.id, mic="XETR", currency="EUR", is_pricing=True))
    with pytest.raises(IntegrityError):
        session.commit()


def test_existing_database_is_backed_up_before_migrating(tmp_path):
    path = tmp_path / "db.sqlite"
    bundled = bundled_migrations()
    migrate(path, bundled)
    last = bundled[-1].version
    extra = Migration(last + 1, "9999_test.sql", "ALTER TABLE pocket ADD COLUMN color TEXT;")
    assert migrate(path, [*bundled, extra]) == last + 1
    assert len(list((tmp_path / "backups").glob(f"db-v{last}-*.sqlite"))) == 1


def test_failed_migration_is_rolled_back(tmp_path):
    path = tmp_path / "db.sqlite"
    bundled = bundled_migrations()
    migrate(path, bundled)
    last = bundled[-1].version
    broken = Migration(last + 1, "0099_broken.sql", "CREATE TABLE ok (x);\nNOT SQL;")
    with pytest.raises(RuntimeError, match="0099_broken"):
        migrate(path, [*bundled, broken])
    conn = sqlite3.connect(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == last
    assert conn.execute("SELECT name FROM sqlite_master WHERE name='ok'").fetchone() is None


def test_broken_foreign_keys_abort_the_migration(tmp_path):
    path = tmp_path / "db.sqlite"
    bundled = bundled_migrations()
    migrate(path, bundled)
    orphan = Migration(
        bundled[-1].version + 1,
        "0099_orphan.sql",
        "INSERT INTO listing (instrument_id, mic, currency) VALUES (42, 'XPAR', 'EUR');",
    )
    with pytest.raises(RuntimeError, match="clés étrangères"):
        migrate(path, [*bundled, orphan])


def test_migration_0002_keeps_v1_data(tmp_path):
    """Base en version 1 avec des données : la reconstruction de `instrument` les conserve."""
    path = tmp_path / "db.sqlite"
    v1, v2 = bundled_migrations()[:2]
    migrate(path, [v1])
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO instrument (id, isin, name) VALUES (7, 'FR0000121667', 'ESSILOR')")
    conn.execute("INSERT INTO listing (instrument_id, mic, currency) VALUES (7, 'XPAR', 'EUR')")
    conn.commit()
    conn.close()

    migrate(path, [v1, v2])

    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    assert conn.execute("SELECT isin, search_name FROM instrument WHERE id = 7").fetchone() == (
        "FR0000121667",
        "essilor",
    )
    assert conn.execute("SELECT source FROM listing").fetchone() == ("MANUAL",)
    conn.execute("INSERT INTO instrument (name) VALUES ('SANS ISIN')")  # ISIN désormais facultatif
    with pytest.raises(sqlite3.IntegrityError):  # la clé étrangère pointe bien la nouvelle table
        conn.execute("INSERT INTO listing (instrument_id, mic, currency) VALUES (99, 'X', 'EUR')")


def test_newer_database_is_refused(tmp_path):
    path = tmp_path / "db.sqlite"
    migrate(path)
    sqlite3.connect(path).execute("PRAGMA user_version = 99")
    with pytest.raises(RuntimeError, match="plus récente"):
        migrate(path)
