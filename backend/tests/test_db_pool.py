"""Connection-pool sizing for a serverless host.

Each Vercel instance builds three engines (reader, writer, audit), so the pool has
to stay small: TiDB Cloud Starter caps concurrent connections and every extra
instance adds its own. These tests pin the numbers `db._make_engine` passes to
SQLAlchemy without opening a socket.
"""

from __future__ import annotations

from sqlalchemy.pool import QueuePool

from app import db

MYSQL_URL = "mysql+pymysql://qf_reader:pw@127.0.0.1:3306/queryflow"


def _engine(monkeypatch, pool_size: int, overflow: int):
    monkeypatch.setattr(db.settings, "db_pool_size", pool_size)
    monkeypatch.setattr(db.settings, "db_max_overflow", overflow)
    return db._make_engine(MYSQL_URL)


def test_pool_size_and_overflow_come_from_settings(monkeypatch):
    engine = _engine(monkeypatch, 2, 1)
    try:
        assert isinstance(engine.pool, QueuePool)
        assert engine.pool.size() == 2
        assert engine.pool._max_overflow == 1  # noqa: SLF001 - no public accessor
        # A burst waits 15 s at most instead of the 30 s default.
        assert engine.pool._timeout == 15  # noqa: SLF001
    finally:
        engine.dispose()


def test_connections_are_recycled_before_tidb_drops_idle_ones(monkeypatch):
    engine = _engine(monkeypatch, 2, 1)
    try:
        # TiDB Cloud Starter closes idle connections at ~340 s.
        assert engine.pool._recycle == 280  # noqa: SLF001
    finally:
        engine.dispose()


def test_pool_is_not_a_queuepool_of_unbounded_size(monkeypatch):
    engine = _engine(monkeypatch, 2, 2)
    try:
        # Worst case per instance: 3 engines x (2 + 2) = 12 connections.
        assert engine.pool.size() + engine.pool._max_overflow == 4  # noqa: SLF001
    finally:
        engine.dispose()
