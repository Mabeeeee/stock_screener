"""Migrations du schéma : scripts SQL numérotés + `PRAGMA user_version`.

Chaque fichier `migrations/NNNN_nom.sql` amène la base à la version NNNN. Les scripts déjà
appliqués ne sont jamais modifiés : toute évolution passe par un nouveau fichier.
Avant de migrer une base existante, une copie est faite dans `backups/` à côté d'elle.
"""

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from importlib import resources
from pathlib import Path

_FILENAME = re.compile(r"^(\d{4})_[\w-]+\.sql$")
KEEP_BACKUPS = 10


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str


def bundled_migrations() -> list[Migration]:
    """Migrations livrées avec l'application, triées par version."""
    found = []
    for entry in resources.files("stock_screener.db.migrations").iterdir():
        match = _FILENAME.match(entry.name)
        if match:
            found.append(Migration(int(match.group(1)), entry.name, entry.read_text("utf-8")))
    found.sort(key=lambda m: m.version)
    versions = [m.version for m in found]
    if versions != list(range(1, len(found) + 1)):
        raise RuntimeError(f"Numérotation des migrations incohérente : {versions}")
    return found


def current_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(db_path: Path, migrations: list[Migration] | None = None) -> int:
    """Applique les migrations manquantes ; renvoie la version finale du schéma."""
    migrations = bundled_migrations() if migrations is None else migrations
    target = migrations[-1].version if migrations else 0

    conn = sqlite3.connect(db_path, isolation_level=None)  # transactions gérées à la main
    try:
        version = current_version(conn)
        if version > target:
            raise RuntimeError(
                f"Base en version {version}, plus récente que l'application ({target})"
            )
        pending = [m for m in migrations if m.version > version]
        if pending and version > 0:
            _backup(conn, db_path, version)
        for migration in pending:
            try:
                # Une transaction par migration : script + user_version appliqués ensemble.
                # Les clés étrangères sont désactivées ici (défaut SQLite), ce qui permet de
                # reconstruire une table ; on vérifie leur intégrité avant de valider.
                conn.executescript(f"BEGIN;\n{migration.sql}")
                broken = conn.execute("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise sqlite3.IntegrityError(f"clés étrangères rompues : {broken[:5]}")
                conn.execute(f"PRAGMA user_version = {migration.version}")
                conn.execute("COMMIT")
            except sqlite3.Error as exc:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise RuntimeError(f"Échec de la migration {migration.name} : {exc}") from exc
        return current_version(conn)
    finally:
        conn.close()


def _backup(conn: sqlite3.Connection, db_path: Path, version: int) -> Path:
    folder = db_path.parent / "backups"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = folder / f"{db_path.stem}-v{version}-{stamp}.sqlite"
    with sqlite3.connect(target) as dest:
        conn.backup(dest)
    dest.close()
    old = sorted(folder.glob(f"{db_path.stem}-v*.sqlite"))
    for stale in old[:-KEEP_BACKUPS]:
        stale.unlink()
    return target
