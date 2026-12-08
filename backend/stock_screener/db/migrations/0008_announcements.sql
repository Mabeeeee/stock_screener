-- 0008 — annonces de la Recherche avancée (cache des sources, voir docs/annonces.md).
--   * announcement : une annonce d'une valeur, unique par source et identifiant chez la source.
--     category : RESULTS | RELEASE | PRESS | SECURITY (vie du titre) | INSIDER (dirigeants).
--     alt_url : version anglaise d'un dépôt réglementé. pending = 1 : déclaration de dirigeant
--     dont le document n'est pas encore lu.
--   * insider_trade : transactions d'une déclaration de dirigeant (lues dans son PDF).
--     plan = 1 : liée à un plan d'options ou d'actions gratuites / de performance.
--   * announcement_fetch : dernière lecture de chaque source, par valeur (comme fundamentals_fetch).
--   * announcement_settings : nom recherché dans la presse (modifiable) et société AMF retrouvée.
CREATE TABLE announcement (
    id             INTEGER PRIMARY KEY,
    instrument_id  INTEGER NOT NULL REFERENCES instrument (id) ON DELETE CASCADE,
    source         TEXT NOT NULL CHECK (source IN ('INFO_FINANCIERE', 'GOOGLE_NEWS', 'YAHOO', 'AMF')),
    external_id    TEXT NOT NULL,
    published_at   TEXT NOT NULL,
    category       TEXT NOT NULL
                   CHECK (category IN ('RESULTS', 'RELEASE', 'PRESS', 'SECURITY', 'INSIDER')),
    subtype        TEXT,
    title          TEXT NOT NULL,
    publisher      TEXT,
    url            TEXT,
    alt_url        TEXT,
    language       TEXT,
    pending        INTEGER NOT NULL DEFAULT 0 CHECK (pending IN (0, 1)),
    UNIQUE (instrument_id, source, external_id)
);
CREATE INDEX announcement_instrument ON announcement (instrument_id, published_at);

CREATE TABLE insider_trade (
    announcement_id  INTEGER NOT NULL REFERENCES announcement (id) ON DELETE CASCADE,
    seq              INTEGER NOT NULL,
    person           TEXT,
    nature           TEXT NOT NULL,
    trade_date       TEXT,
    price            REAL,
    volume           REAL,
    currency         TEXT,
    instrument       TEXT,
    plan             INTEGER CHECK (plan IN (0, 1)),
    PRIMARY KEY (announcement_id, seq)
);

CREATE TABLE announcement_fetch (
    instrument_id  INTEGER NOT NULL REFERENCES instrument (id) ON DELETE CASCADE,
    source         TEXT NOT NULL,
    fetched_at     TEXT,
    attempted_at   TEXT NOT NULL,
    error          TEXT,
    PRIMARY KEY (instrument_id, source)
);

CREATE TABLE announcement_settings (
    instrument_id    INTEGER PRIMARY KEY REFERENCES instrument (id) ON DELETE CASCADE,
    press_name       TEXT,
    amf_issuer_id    TEXT,
    amf_issuer_name  TEXT,
    amf_checked_at   TEXT
);
