-- 0001 — schéma initial.
-- Conventions :
--   * montants, quantités, cours, taux : TEXT contenant un Decimal exact ('1054.28')
--   * horodatages : TEXT UTC 'YYYY-MM-DDTHH:MM:SSZ' ; dates seules : TEXT 'YYYY-MM-DD'
--   * booléens : INTEGER 0/1
--   * énumérations : TEXT contraint par CHECK

-- Compte titres (PEA pour l'instant).
CREATE TABLE account (
    id      INTEGER PRIMARY KEY,
    broker  TEXT NOT NULL,                       -- 'fortuneo'
    number  TEXT NOT NULL,
    kind    TEXT NOT NULL CHECK (kind IN ('PEA', 'CTO')),
    label   TEXT NOT NULL,
    UNIQUE (broker, number)
);

-- Une valeur, identifiée par son ISIN, indépendamment de la place de cotation.
CREATE TABLE instrument (
    id       INTEGER PRIMARY KEY,
    isin     TEXT NOT NULL UNIQUE CHECK (length(isin) = 12),
    name     TEXT NOT NULL,
    kind     TEXT NOT NULL DEFAULT 'STOCK' CHECK (kind IN ('STOCK', 'ETF', 'OTHER')),
    country  TEXT CHECK (country IS NULL OR length(country) = 2)  -- ISO 3166, pays de l'ISIN
);

-- Une cotation d'une valeur sur une place. Sert aussi de cache ISIN + place -> ticker.
CREATE TABLE listing (
    id             INTEGER PRIMARY KEY,
    instrument_id  INTEGER NOT NULL REFERENCES instrument (id) ON DELETE CASCADE,
    mic            TEXT NOT NULL,                -- code de place ISO 10383 : XPAR, XAMS, XNAS…
    ticker         TEXT,                         -- ticker yfinance (ASML.AS) ; NULL = non résolu
    currency       TEXT NOT NULL CHECK (length(currency) = 3),
    is_pricing     INTEGER NOT NULL DEFAULT 0 CHECK (is_pricing IN (0, 1)),
    UNIQUE (instrument_id, mic)
);
-- Au plus une cotation de référence (celle dont on prend les cours) par valeur.
CREATE UNIQUE INDEX listing_one_pricing ON listing (instrument_id) WHERE is_pricing = 1;
CREATE UNIQUE INDEX listing_ticker ON listing (ticker) WHERE ticker IS NOT NULL;

-- Journal des transactions : la seule source des quantités et des PRU.
CREATE TABLE trade (
    id             INTEGER PRIMARY KEY,
    account_id     INTEGER NOT NULL REFERENCES account (id) ON DELETE RESTRICT,
    instrument_id  INTEGER NOT NULL REFERENCES instrument (id) ON DELETE RESTRICT,
    listing_id     INTEGER REFERENCES listing (id) ON DELETE SET NULL,  -- place d'exécution
    kind           TEXT NOT NULL CHECK (kind IN ('OPENING', 'BUY', 'SELL')),
    executed_at    TEXT NOT NULL,                -- UTC
    time_known     INTEGER NOT NULL DEFAULT 1 CHECK (time_known IN (0, 1)),
    quantity       TEXT NOT NULL CHECK (CAST(quantity AS REAL) > 0),
    price          TEXT NOT NULL,                -- dans la devise de cotation
    currency       TEXT NOT NULL CHECK (length(currency) = 3),
    fx_rate        TEXT,                         -- unités de devise pour 1 € ; NULL si EUR
    gross_eur      TEXT NOT NULL,
    fees_eur       TEXT NOT NULL DEFAULT '0',
    net_eur        TEXT NOT NULL,                -- montant de l'avis : fait foi pour le PRU
    source         TEXT NOT NULL CHECK (source IN ('MANUAL', 'FORTUNEO_PDF')),
    source_ref     TEXT,                         -- « Référence » Fortuneo ; NULL en saisie
    note           TEXT,
    created_at     TEXT NOT NULL,
    UNIQUE (account_id, source, source_ref)      -- dédoublonnage des imports
);
CREATE INDEX trade_by_position ON trade (account_id, instrument_id, executed_at);

-- TTF : avis récapitulatif par valeur et par jour, sans référence d'ordre.
CREATE TABLE ttf (
    id             INTEGER PRIMARY KEY,
    account_id     INTEGER NOT NULL REFERENCES account (id) ON DELETE RESTRICT,
    instrument_id  INTEGER NOT NULL REFERENCES instrument (id) ON DELETE RESTRICT,
    trade_date     TEXT NOT NULL,                -- jour de bourse (heure de Paris)
    quantity       TEXT NOT NULL,                -- quantité compensée soumise
    base_eur       TEXT NOT NULL,                -- assiette
    rate           TEXT NOT NULL,                -- fraction : 0.004 pour 0,40 %
    amount_eur     TEXT NOT NULL,
    source         TEXT NOT NULL CHECK (source IN ('MANUAL', 'FORTUNEO_PDF')),
    created_at     TEXT NOT NULL,
    UNIQUE (account_id, instrument_id, trade_date)
);

-- Poches thématiques ; une valeur peut appartenir à plusieurs poches.
CREATE TABLE pocket (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);

CREATE TABLE pocket_member (
    pocket_id      INTEGER NOT NULL REFERENCES pocket (id) ON DELETE CASCADE,
    instrument_id  INTEGER NOT NULL REFERENCES instrument (id) ON DELETE CASCADE,
    PRIMARY KEY (pocket_id, instrument_id)
) WITHOUT ROWID;

-- Cache des cours (données de marché, pas comptables : REAL suffit).
CREATE TABLE price_bar (
    listing_id  INTEGER NOT NULL REFERENCES listing (id) ON DELETE CASCADE,
    interval    TEXT NOT NULL CHECK (interval IN ('5m', '1d', '1wk')),
    ts          TEXT NOT NULL,                   -- UTC, début de la barre
    open        REAL NOT NULL,
    high        REAL NOT NULL,
    low         REAL NOT NULL,
    close       REAL NOT NULL,
    volume      INTEGER,
    PRIMARY KEY (listing_id, interval, ts)
) WITHOUT ROWID;
