-- 0005 — valeurs consultées récemment (barre latérale de l'Analyse).
--   * Une ligne par valeur : la consulter à nouveau met à jour viewed_at (pas de doublon).
--   * La liste est bornée par l'application (voir analysis/service.py) : les plus anciennes
--     sont supprimées au-delà.
--   * Gardée en base plutôt que dans le navigateur : elle survit à un changement de
--     navigateur et à l'application empaquetée.
CREATE TABLE recent_view (
    instrument_id  INTEGER PRIMARY KEY REFERENCES instrument (id) ON DELETE CASCADE,
    viewed_at      TEXT NOT NULL
);
CREATE INDEX recent_view_viewed_at ON recent_view (viewed_at);
