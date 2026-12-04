
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from zoneinfo import ZoneInfo


class Database:
    def __init__(self, path: Path):
        self.path = path

    @property
    def zone(self):
        return ZoneInfo("America/Sao_Paulo")

    @contextmanager
    def connect(self, write=False):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            if write:
                conn.execute("BEGIN IMMEDIATE")
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        migrations = Path(__file__).resolve().parents[1] / "migrations"
        with self.connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            for migration in sorted(migrations.glob("[0-9][0-9][0-9]_*.sql")):
                target = int(migration.name.split("_", 1)[0])
                if target <= version:
                    continue
                conn.executescript(
                    "BEGIN IMMEDIATE;\n" + migration.read_text(encoding="utf-8")
                    + f"\nPRAGMA user_version = {target};\nCOMMIT;"
                )
