-- 0006 — tracés du graphique de l'Analyse, gardés par valeur.
--   * kind = 'TREND' : ligne de tendance entre (t1, p1) et (t2, p2) ;
--     kind = 'HLINE' : ligne horizontale au prix p1 (t1, t2, p2 vides).
--   * t1, t2 : instants en secondes UTC. Une barre quotidienne ou hebdomadaire est à minuit UTC
--     de sa date (même convention que price_bar) : un tracé fait en quotidien se retrouve en
--     hebdomadaire ou en 5 minutes.
--   * Prix dans la devise de cotation de la valeur.
CREATE TABLE drawing (
    id             INTEGER PRIMARY KEY,
    instrument_id  INTEGER NOT NULL REFERENCES instrument (id) ON DELETE CASCADE,
    kind           TEXT NOT NULL CHECK (kind IN ('TREND', 'HLINE')),
    t1             INTEGER,
    p1             REAL NOT NULL,
    t2             INTEGER,
    p2             REAL,
    created_at     TEXT NOT NULL,
    CHECK (
        (kind = 'HLINE' AND t1 IS NULL AND t2 IS NULL AND p2 IS NULL)
        OR (kind = 'TREND' AND t1 IS NOT NULL AND t2 IS NOT NULL AND p2 IS NOT NULL)
    )
);
CREATE INDEX drawing_instrument ON drawing (instrument_id);
