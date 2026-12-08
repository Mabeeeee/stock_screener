-- 0007 — comptes annuels de la Recherche avancée (cache de la source, comme price_bar).
--   * fundamentals_fetch : une ligne par valeur. fetched_at = dernière lecture réussie
--     (NULL tant qu'aucune n'a réussi) ; attempted_at = dernière tentative ; error = message
--     de la dernière tentative en échec (NULL si elle a réussi).
--   * fundamental_value : un poste d'un exercice, montant brut dans la devise des comptes
--     (`currency` de fundamentals_fetch). REAL : donnée de source, pas comptable.
--     estimated = 1 si le poste a été recalculé (dette nette, free cash-flow).
CREATE TABLE fundamentals_fetch (
    instrument_id  INTEGER PRIMARY KEY REFERENCES instrument (id) ON DELETE CASCADE,
    ticker         TEXT NOT NULL,
    source         TEXT NOT NULL,
    currency       TEXT,
    sector         TEXT,
    industry       TEXT,
    fetched_at     TEXT,
    attempted_at   TEXT NOT NULL,
    error          TEXT
);

CREATE TABLE fundamental_value (
    instrument_id  INTEGER NOT NULL REFERENCES instrument (id) ON DELETE CASCADE,
    period_end     TEXT NOT NULL,
    metric         TEXT NOT NULL,
    value          REAL NOT NULL,
    estimated      INTEGER NOT NULL DEFAULT 0 CHECK (estimated IN (0, 1)),
    PRIMARY KEY (instrument_id, period_end, metric)
);
