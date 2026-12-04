-- 0002 — référentiel des valeurs et recherche.
--   * instrument.isin devient facultatif : une valeur trouvée par son nom sur Yahoo n'a pas
--     d'ISIN fiable (Yahoo renvoie des ISIN faux). Il sera complété par Euronext ou un avis PDF.
--   * instrument.search_name : nom normalisé (minuscules, sans accents ni ponctuation).
--   * listing.market (libellé lisible) et listing.source (origine de la cotation).
--   * app_meta : réglages et horodatages internes (dernière mise à jour du référentiel…).

-- SQLite ne sait pas retirer un NOT NULL : on reconstruit la table (procédure officielle,
-- clés étrangères désactivées pendant la migration, vérifiées avant validation).
CREATE TABLE instrument_new (
    id           INTEGER PRIMARY KEY,
    isin         TEXT UNIQUE CHECK (isin IS NULL OR length(isin) = 12),
    name         TEXT NOT NULL,
    kind         TEXT NOT NULL DEFAULT 'STOCK' CHECK (kind IN ('STOCK', 'ETF', 'OTHER')),
    country      TEXT CHECK (country IS NULL OR length(country) = 2),
    search_name  TEXT NOT NULL DEFAULT ''
);
INSERT INTO instrument_new (id, isin, name, kind, country, search_name)
    SELECT id, isin, name, kind, country, lower(name) FROM instrument;
DROP TABLE instrument;
ALTER TABLE instrument_new RENAME TO instrument;

ALTER TABLE listing ADD COLUMN market TEXT;          -- 'Euronext Growth Paris', 'NASDAQ'…
ALTER TABLE listing ADD COLUMN source TEXT NOT NULL DEFAULT 'MANUAL'
    CHECK (source IN ('EURONEXT', 'YAHOO', 'MANUAL'));

CREATE TABLE app_meta (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
) WITHOUT ROWID;
