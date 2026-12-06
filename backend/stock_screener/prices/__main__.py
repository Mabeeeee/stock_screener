"""Synchronisation des cours à la main, sur la base de l'utilisateur.

uv run python -m stock_screener.prices               # valeurs suivies
uv run python -m stock_screener.prices EL.PA NVDA    # cotations précises (référentiel)
"""

import logging
import sys

from sqlmodel import Session, col, select

from stock_screener.db import open_database
from stock_screener.db.models import Listing
from stock_screener.domain.enums import BarInterval
from stock_screener.prices import service
from stock_screener.providers.yfinance_prices import YFinanceProvider


def main(tickers: list[str]) -> int:
    logging.basicConfig(level=logging.WARNING)
    engine = open_database()
    provider = YFinanceProvider()
    with Session(engine) as session:
        if tickers:
            listings = session.exec(select(Listing).where(col(Listing.ticker).in_(tickers))).all()
            unknown = set(tickers) - {listing.ticker for listing in listings}
            for ticker in sorted(unknown):
                print(f"{ticker} : absent du référentiel (l'ajouter via la recherche)")
            report = service.sync_listings(session, provider, list(listings))
        else:
            listings, _ = service.pricing_listings(session, service.tracked_instrument_ids(session))
            report = service.sync_tracked(session, provider)

        print(f"Barres écrites : {report.bars_written} cours, {report.fx_bars_written} change")
        print(f"Barres 5 min purgées : {report.purged}")
        for ticker in report.reloaded:
            print(f"Historique rechargé (division ?) : {ticker}")
        for ticker, message in sorted(report.failures.items()):
            print(f"Échec {ticker} : {message}")
        if report.unpriced:
            print(f"Valeurs suivies sans ticker de cotation : {report.unpriced}")
        for listing in listings:
            daily = service.load_bars(session, listing.id, BarInterval.D1)
            intraday = service.load_bars(session, listing.id, BarInterval.M5)
            if daily:
                last = intraday[-1] if intraday else daily[-1]
                print(
                    f"{listing.ticker:<10} {len(daily):>5} j  {len(intraday):>4} barres 5 min  "
                    f"dernier {last.close:.3f} {listing.currency} ({last.ts:%Y-%m-%d %H:%M} UTC)"
                )
        print(f"Cours au : {service.quotes_as_of(session)}")
    return 1 if report.failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
