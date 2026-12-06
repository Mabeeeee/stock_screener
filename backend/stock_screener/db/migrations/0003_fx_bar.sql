-- 0003 — cache des taux de change, pour valoriser en euros les valeurs cotées en devise.
--   * currency : devise principale (USD, GBP…) ; les sous-unités (GBp) sont converties au calcul.
--   * close : unités de devise pour 1 € (même convention que trade.fx_rate), ticker Yahoo EURUSD=X.
--   * mêmes conventions d'horodatage que price_bar ; pas d'hebdo, calculé si besoin.
CREATE TABLE fx_bar (
    currency  TEXT NOT NULL CHECK (length(currency) = 3 AND currency <> 'EUR'),
    interval  TEXT NOT NULL CHECK (interval IN ('5m', '1d')),
    ts        TEXT NOT NULL,                     -- UTC, début de la barre
    close     REAL NOT NULL,
    PRIMARY KEY (currency, interval, ts)
) WITHOUT ROWID;
