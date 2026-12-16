"""Measurements in their own SQLite file (ADR 0033): osmiracore.db keeps the
configuration (backed up at each update), osmiracore-measures.db the
samples; both in WAL; one purge task for the three tables."""

import asyncio
import logging
import sqlite3
from pathlib import Path

import pytest
from conftest import add_node_instance
from fastapi.testclient import TestClient
from test_node_metrics import T0, metrics, status

from osmiracore.main import create_app
from osmiracore.models import InstanceSample, NodeMetric, SrtSample
from osmiracore.services import measures
from osmiracore.services import status as heartbeat
from osmiracore.settings import Settings


def tables(path: Path) -> set[str]:
    with sqlite3.connect(path) as db:
        return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def count(path: Path, table: str) -> int:
    with sqlite3.connect(path) as db:
        return db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def journal_mode(path: Path) -> str:
    with sqlite3.connect(path) as db:
        return db.execute("PRAGMA journal_mode").fetchone()[0]


def record(client, now: float) -> None:
    with client.app.state.session_factory() as session:
        heartbeat.record_status(session, "panelTest", status(metrics(30, 55.0, 40, 1000)), now=now)


@pytest.fixture
def setup(client):
    add_node_instance(client, {"id": "panelTest", "label": "Cadreur 1"})
    return client


def test_measures_file_is_next_to_the_database_by_default(tmp_path):
    assert Settings(db_path=tmp_path / "osmiracore.db").measures_file == (
        tmp_path / "osmiracore-measures.db"
    )
    other = tmp_path / "elsewhere" / "m.db"
    assert Settings(db_path=tmp_path / "x.db", measures_path=other).measures_file == other


def test_samples_go_to_the_measures_file(setup, tmp_path):
    record(setup, T0)

    config, samples = tmp_path / "test.db", tmp_path / "test-measures.db"
    assert {"nodes", "instances", "sources"} <= tables(config)
    assert not tables(config) & {"srt_samples", "instance_samples", "node_metrics"}
    assert tables(samples) == {"srt_samples", "instance_samples", "node_metrics"}
    assert count(samples, "node_metrics") == 1
    assert count(samples, "instance_samples") >= 1
    # Read back through the same sessions: the node metrics page still works.
    series = setup.get(f"/api/nodes/panelTest/metrics?since={T0 - 60}&until={T0 + 60}")
    assert series.status_code == 200, series.text


def test_both_files_are_in_wal_mode(setup, tmp_path):
    assert journal_mode(tmp_path / "test.db") == "wal"
    assert journal_mode(tmp_path / "test-measures.db") == "wal"


def test_old_measurement_tables_are_dropped_at_start(tmp_path, caplog):
    """A database of an older Core: its measurements go, the configuration stays."""
    db = tmp_path / "osmiracore.db"
    with TestClient(create_app(Settings(db_path=db, srt_collector=False))) as client:
        add_node_instance(client, {"id": "panelTest", "label": "Cadreur 1"})
    with sqlite3.connect(db) as old:  # what an older Core had in osmiracore.db
        old.execute("CREATE TABLE srt_samples (id INTEGER PRIMARY KEY, ts FLOAT)")
        old.execute("CREATE TABLE node_metrics (id INTEGER PRIMARY KEY, ts FLOAT)")
        old.execute("INSERT INTO node_metrics (ts) VALUES (1.0)")

    with caplog.at_level(logging.WARNING, logger="osmiracore.db"):
        with TestClient(create_app(Settings(db_path=db, srt_collector=False))) as client:
            assert client.get("/api/nodes/panelTest").status_code == 200  # config kept

    assert not tables(db) & {"srt_samples", "node_metrics"}
    assert "old tables srt_samples, node_metrics dropped" in caplog.text


def test_purge_removes_old_rows_of_every_table(setup):
    record(setup, T0)
    record(setup, T0 + 8 * 86400)  # 8 days later, retention is 7
    factory = setup.app.state.session_factory
    with factory() as session:
        session.add(SrtSample(ts=T0, media_instance_id="mtx", link="source", path="cam1"))
        session.commit()

    removed = measures.purge(factory, retention_days=7, now=T0 + 8 * 86400)

    assert removed >= 3
    with factory() as session:
        for table in (SrtSample, InstanceSample, NodeMetric):
            assert all(row.ts == T0 + 8 * 86400 for row in session.query(table))
        assert session.query(NodeMetric).count() == 1


def test_the_purge_runs_without_the_srt_collector(setup):
    """The bench case: media servers read by their agents, collector off."""
    record(setup, 1000.0)  # far in the past
    factory = setup.app.state.session_factory

    async def run_once() -> None:
        stop = asyncio.Event()
        task = asyncio.create_task(measures.run_purge(factory, 7, stop, every_s=3600))
        await asyncio.sleep(0.2)
        stop.set()
        await task

    asyncio.run(run_once())

    with factory() as session:
        assert session.query(NodeMetric).count() == 0
