-- 0009 — analyse IA de la Recherche avancée (voir docs/ia.md).
--   * document_text : texte extrait d'un document (PDF des publications de résultats),
--     par URL (les lignes d'`announcement` sont remplacées à chaque lecture : leur id change).
--     text NULL et error renseignée : lecture en échec, retentée plus tard (attempted_at).
--   * ai_summary : dernière synthèse générée pour une valeur. dossier_hash : empreinte des
--     données envoyées au modèle, pour signaler une synthèse dépassée.
CREATE TABLE document_text (
    url           TEXT PRIMARY KEY,
    fetched_at    TEXT,
    attempted_at  TEXT NOT NULL,
    pages         INTEGER,
    text          TEXT,
    error         TEXT
);

CREATE TABLE ai_summary (
    instrument_id  INTEGER PRIMARY KEY REFERENCES instrument (id) ON DELETE CASCADE,
    dossier_hash   TEXT NOT NULL,
    model          TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    content        TEXT NOT NULL
);
