"""Database engines and session handling (SQLAlchemy 2, SQLite).

Two files (ADR 0033): the configuration (`Base`, osmiracore.db, backed up at
each update) and the measurements (`MeasuresBase`, osmiracore-measures.db,
rebuilt empty if lost). One session reaches both: SQLAlchemy picks the file
of each table (`binds`).
"""

import logging
from collections.abc import Iterator
from pathlib import Path

from fastapi import Request
from sqlalchemy import Engine, MetaData, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

log = logging.getLogger(__name__)

# Tables of the measurements, kept in osmiracore.db before ADR 0033.
LEGACY_MEASURES = ("srt_samples", "instance_samples", "node_metrics")


class Base(DeclarativeBase):
    """Tables of the configuration (osmiracore.db)."""


class MeasuresBase(DeclarativeBase):
    """Tables of the measurements (osmiracore-measures.db, ADR 0033)."""


def make_engine(db_path: Path) -> Engine:
    engine = create_engine(f"sqlite:///{db_path}")

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_connection, _record) -> None:  # noqa: ANN001
        # SQLite ignores foreign keys (and ON DELETE CASCADE) unless asked.
        dbapi_connection.execute("PRAGMA foreign_keys=ON")
        # WAL: readers do not wait for the writer (status every 5 s per node).
        dbapi_connection.execute("PRAGMA journal_mode=WAL")
        dbapi_connection.execute("PRAGMA synchronous=NORMAL")

    return engine


def session_factory(config: Engine, measures: Engine) -> sessionmaker[Session]:
    return sessionmaker(binds={Base: config, MeasuresBase: measures}, expire_on_commit=False)


class OutdatedSchema(RuntimeError):
    """The database was created by an older OsmiraCore."""


def init_db(engine: Engine, metadata: MetaData | None = None) -> None:
    """Create missing tables of `metadata` (default: the configuration). No
    migrations yet (ADR 0008): an existing table whose columns differ from the
    code makes the start fail with a clear message instead of obscure errors
    later."""
    from osmiracore import models  # noqa: F401  (registers the tables)

    metadata = Base.metadata if metadata is None else metadata
    existing = inspect(engine)
    problems: list[str] = []
    for table in metadata.sorted_tables:
        if not existing.has_table(table.name):
            continue
        columns = {c["name"]: c for c in existing.get_columns(table.name)}
        for column in table.columns:
            found = columns.get(column.name)
            if found is None:
                problems.append(f"{table.name}.{column.name} is missing")
            elif bool(found["nullable"]) != bool(column.nullable) and not column.primary_key:
                problems.append(f"{table.name}.{column.name} nullability changed")
    if problems:
        raise OutdatedSchema(
            f"database {engine.url.database} was created by an older OsmiraCore "
            f"({'; '.join(problems)}). There are no migrations yet (ADR 0008): "
            "delete this file to start again with an empty database."
        )
    metadata.create_all(engine)


def drop_legacy_measures(engine: Engine) -> None:
    """Drop the measurement tables an older Core kept in osmiracore.db, then
    shrink the file (ADR 0033: history starts again in the measures file)."""
    found = [name for name in LEGACY_MEASURES if inspect(engine).has_table(name)]
    if not found:
        return
    with engine.connect() as connection:
        for name in found:
            connection.execute(text(f'DROP TABLE "{name}"'))
        connection.commit()
        connection.execute(text("VACUUM"))
    log.warning(
        "measurements moved to their own file (ADR 0033): old tables %s dropped from %s",
        ", ".join(found),
        engine.url.database,
    )


def get_session(request: Request) -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    with session_factory() as session:
        yield session
