"""Copy a consistent SQLite snapshot into an empty PostgreSQL database.

Run as ``python -m scripts.migrate_sqlite_postgres --source backup.db``.
The destination comes from DATABASE_URL; no credentials are printed.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
import hashlib
import json
import os
from pathlib import Path

from sqlalchemy import Boolean, Integer, String, create_engine, func, inspect, select, text

from database.db import Base
from database import models  # noqa: F401: register all tables


def _canonical(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def fingerprint(connection, table):
    digest = hashlib.sha256()
    count = 0
    rows = connection.execute(select(table).order_by(*table.primary_key.columns))
    for row in rows:
        encoded = json.dumps([_canonical(v) for v in row], ensure_ascii=False,
                             separators=(",", ":"), allow_nan=False).encode("utf-8")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
        count += 1
    return {"rows": count, "sha256": digest.hexdigest()}


def validate_source(connection):
    """Fail before touching PostgreSQL when SQLite values cannot be preserved."""
    if connection.exec_driver_sql("PRAGMA integrity_check").scalar() != "ok":
        raise ValueError("SQLite integrity check failed.")
    if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
        raise ValueError("SQLite contains invalid foreign keys.")
    source_tables = set(inspect(connection).get_table_names()) - {"sqlite_sequence"}
    expected = set(Base.metadata.tables)
    if source_tables != expected:
        raise ValueError(f"Schema mismatch: missing={expected-source_tables}, extra={source_tables-expected}")
    for table in Base.metadata.sorted_tables:
        columns = {c["name"] for c in inspect(connection).get_columns(table.name)}
        if columns != set(table.columns.keys()):
            raise ValueError(f"Column mismatch in {table.name}.")
        for row in connection.execute(select(table)):
            for column, value in zip(table.columns, row):
                label = f"{table.name}.{column.name}"
                if value is None:
                    if not column.nullable:
                        raise ValueError(f"NULL in required column {label}.")
                    continue
                if isinstance(value, str):
                    if "\x00" in value:
                        raise ValueError(f"NUL character in {label}.")
                    if isinstance(column.type, String) and column.type.length and len(value) > column.type.length:
                        raise ValueError(f"Value exceeds {label} limit ({column.type.length}).")
                if isinstance(column.type, Integer) and not -(2**31) <= value < 2**31:
                    raise ValueError(f"Integer outside PostgreSQL range in {label}.")
        # SQLite's Boolean result processor hides invalid nonzero values.
        for column in table.columns:
            if isinstance(column.type, Boolean):
                q = f'SELECT 1 FROM "{table.name}" WHERE "{column.name}" NOT IN (0,1) LIMIT 1'
                if connection.exec_driver_sql(q).first():
                    raise ValueError(f"Invalid boolean in {table.name}.{column.name}.")


def migrate(source: Path, destination: str, *, check_only=False):
    source = source.resolve(strict=True)
    # Input must be a completed backup, never the live WAL database. Immutable
    # also avoids attempts to create WAL/SHM beside a read-only Docker mount.
    source_engine = create_engine(f"sqlite:///file:{source.as_posix()}?mode=ro&immutable=1&uri=true")
    target_engine = None
    try:
        with source_engine.connect() as src:
            # Hold one consistent read transaction throughout validation/copy.
            src.exec_driver_sql("BEGIN")
            validate_source(src)
            report = {table.name: fingerprint(src, table) for table in Base.metadata.sorted_tables}
            if check_only:
                return report
            target_engine = create_engine(destination, pool_pre_ping=True)
            if target_engine.dialect.name != "postgresql":
                raise ValueError("Destination must be PostgreSQL.")
            with target_engine.begin() as dst:
                dst.execute(text("SELECT pg_advisory_xact_lock(8150, 1)"))
                existing = inspect(dst).get_table_names()
                for name in existing:
                    quoted = dst.dialect.identifier_preparer.quote(name)
                    if dst.exec_driver_sql(f"SELECT 1 FROM {quoted} LIMIT 1").first():
                        raise ValueError(f"Destination is not empty: {name}.")
                if set(existing) - set(Base.metadata.tables):
                    raise ValueError("Destination contains unrelated tables.")
                Base.metadata.create_all(dst)
                for table in Base.metadata.sorted_tables:
                    result = src.execute(select(table).order_by(*table.primary_key.columns))
                    while rows := result.mappings().fetchmany(500):
                        dst.execute(table.insert(), [dict(row) for row in rows])
                    if fingerprint(dst, table) != report[table.name]:
                        raise ValueError(f"Verification failed: {table.name}.")
                    for col in table.primary_key.columns:
                        if not isinstance(col.type, Integer) or col.foreign_keys:
                            continue
                        seq = dst.execute(text("SELECT pg_get_serial_sequence(:table, :column)"),
                                          {"table": table.name, "column": col.name}).scalar()
                        if seq:
                            maximum = dst.execute(select(func.max(col))).scalar()
                            dst.execute(text("SELECT setval(CAST(:seq AS regclass), :value, :called)"),
                                        {"seq": seq, "value": maximum or 1, "called": maximum is not None})
            return report
    finally:
        source_engine.dispose()
        if target_engine is not None:
            target_engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    from database.db import DATABASE_URL
    try:
        report = migrate(args.source, DATABASE_URL, check_only=args.check_only)
    except Exception as exc:
        # SQLAlchemy errors may contain row contents; keep them out of deploy logs.
        if isinstance(exc, ValueError):
            parser.exit(1, f"Migration aborted: {exc}\n")
        parser.exit(1, f"Migration aborted ({type(exc).__name__}); destination transaction rolled back.\n")
    output = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.report:
        args.report.write_text(output, encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
