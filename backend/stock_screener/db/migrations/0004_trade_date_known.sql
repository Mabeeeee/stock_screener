-- 0004 — position d'ouverture saisie sans date.
--   * trade.date_known = 0 : ouverture dont on ignore la date. executed_at est alors le moment
--     de la saisie ; pour les performances, la position entre au cours du marché à cet
--     instant (pas de faux gain entre le PRU et le cours). Voir docs/calculs.md.
ALTER TABLE trade ADD COLUMN date_known INTEGER NOT NULL DEFAULT 1 CHECK (date_known IN (0, 1));
