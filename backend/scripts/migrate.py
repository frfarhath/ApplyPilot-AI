# \backend\scripts\migrate.py
"""Apply versioned PostgreSQL migrations. Supports --dry-run and --database-url."""
from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

import psycopg

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"
VERSION_RE = re.compile(r"^(?P<version>\d+)_.*\.up\.sql$")


def database_url(value: str | None) -> str:
    url = value or os.getenv("DATABASE_URL", "")
    if not url:
        raise SystemExit("DATABASE_URL is required.")
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def migration_files():
    items = []
    for path in sorted(MIGRATIONS.glob("*.up.sql")):
        match = VERSION_RE.match(path.name)
        if match:
            items.append((match.group("version"), path))
    return items


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--database-url", default=None)
    args = parser.parse_args()

    files = migration_files()
    if not files:
        print("No migration files found.")
        return 0

    with psycopg.connect(database_url(args.database_url)) as conn:
        exists = conn.execute(
            "SELECT to_regclass('public.schema_migrations') IS NOT NULL"
        ).fetchone()[0]
        applied = set()
        if exists:
            applied = {
                row[0]
                for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
            }

        pending = [(version, path) for version, path in files if version not in applied]
        if args.dry_run:
            print(f"Applied migrations: {len(applied)}")
            print(f"Pending migrations: {len(pending)}")
            for version, path in pending:
                print(f"WOULD APPLY {version}: {path.name}")
            return 0

        for version, path in pending:
            sql = path.read_text(encoding="utf-8")
            with conn.transaction():
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS schema_migrations (
                        version VARCHAR(50) PRIMARY KEY,
                        description TEXT NOT NULL,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )"""
                )
                conn.execute(sql)
                conn.execute(
                    """INSERT INTO schema_migrations (version, description)
                       VALUES (%s, %s) ON CONFLICT (version) DO NOTHING""",
                    (version, f"ApplyPilot migration {version}"),
                )
            print(f"APPLIED {version}: {path.name}")

        if not pending:
            print("Database schema is already up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
