import sqlite3
from contextlib import closing

import pytest

from core import Workplace
from schema import VERSION


@pytest.fixture
def legacy(tmp_path):
    path = tmp_path / "legacy.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE desks(id TEXT PRIMARY KEY, office TEXT, floor INTEGER, zone TEXT, amenity TEXT);
            CREATE TABLE items(allocation TEXT, desk TEXT, PRIMARY KEY(allocation,desk));
            CREATE TABLE allocations(id TEXT PRIMARY KEY, department TEXT, requester TEXT,
                start TEXT, end TEXT, status TEXT, cost INTEGER, approver TEXT);
            INSERT INTO desks VALUES('d','Fremont',1,'A','standard');
            INSERT INTO items VALUES('a','d');
            INSERT INTO allocations VALUES('a','Engineering','alice','2035-01-01',
                '2035-01-02','approved',25,'bob');
        """)
    return path


@pytest.mark.parametrize("department", [None, b"engineering", "Ｅngineering", "engineering\n", "ghost"])
def test_invalid_legacy_department_prevents_adoption(legacy, department):
    with closing(sqlite3.connect(legacy)) as db, db:
        db.execute("UPDATE allocations SET department=?", (department,))
    with pytest.raises(ValueError, match="department"):
        Workplace(legacy, realm="https://issuer.example/", migrate=True)
    with closing(sqlite3.connect(legacy)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='identity_realm'").fetchall()
        assert db.execute("SELECT cost FROM allocations").fetchone()[0] == 25


def test_conflicting_legacy_inventory(legacy):
    with closing(sqlite3.connect(legacy)) as db:
        db.executescript("""
            INSERT INTO items VALUES('b','d');
            INSERT INTO allocations VALUES('b','Sales','carol','2035-01-01','2035-01-02','active',25,'bob');
        """)
    with pytest.raises(ValueError, match="Conflicting"):
        Workplace(legacy, realm="demo", migrate=True)
    with closing(sqlite3.connect(legacy)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM allocations").fetchone()[0] == 2


def test_migration_cli(legacy, monkeypatch):
    from migrate import main

    monkeypatch.setattr("sys.argv", ["migrate.py", str(legacy), "--realm", "demo", "--reviewed"])
    main()
    store = Workplace(legacy, realm="demo")
    with store.tx(write=False) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == VERSION
        assert db.execute("SELECT allocation FROM approvals").fetchone()[0] == "a"
    with pytest.raises(ValueError, match="realm"):
        Workplace(legacy, realm="https://issuer.example/")


def test_schema_version_rejected_even_with_migrate(legacy):
    with closing(sqlite3.connect(legacy)) as db:
        db.execute("PRAGMA user_version=500")
    for migrate in (False, True):
        with pytest.raises(ValueError, match="Unsupported"):
            Workplace(legacy, migrate=migrate)


def test_malformed_schema(legacy):
    with closing(sqlite3.connect(legacy)) as db:
        db.execute("ALTER TABLE items ADD COLUMN unexpected TEXT")
    with pytest.raises(ValueError, match="Invalid schema"):
        Workplace(legacy, migrate=True)
