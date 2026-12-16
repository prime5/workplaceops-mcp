import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from uuid import UUID

import pytest

from core import Workplace
from principal import Principal


SCOPES = frozenset({"workplace:read", "allocation:request", "allocation:approve",
                    "allocation:execute", "allocation:cancel"})
alice = Principal("alice", SCOPES, frozenset({"Engineering"}))
bob = replace(alice, subject="bob")
other = replace(alice, subject="other", departments=frozenset({"Sales"}))
admin = replace(other, admin=True)
args = dict(department="engineering", office="Fremont", start="2035-01-01",
            end="2035-04-01", count=23)


@pytest.fixture
def store(tmp_path):
    return Workplace(tmp_path / "test.db")


def race(n, fn):
    barrier = Barrier(n, timeout=10)

    def run(i):
        barrier.wait()
        return fn(i)

    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(run, range(n)))


def test_concurrent_retries(store):
    def request(_):
        return store.request(alice, **args, idempotency_key="batch-1")

    results = race(8, request)
    assert all(r == results[0] for r in results)
    with store.tx() as db:
        assert db.execute("SELECT count(*) FROM allocations").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM items").fetchone()[0] == 23
        assert db.execute("SELECT count(*) FROM retries").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM audit_events WHERE outcome='replayed'").fetchone()[0] == 7


@pytest.mark.parametrize("offices,reason", [(("Fremont", "Fremont"), "Inventory"),
                                            (("Fremont", "Mountain View"), "budget")])
def test_competing_approvals(store, offices, reason):
    results = race(2, lambda i: store.request(alice, **(args | {"office": offices[i]})))

    def approve(i):
        try:
            return store.transition(results[i]["id"], bob, "approve")["status"]
        except ValueError as exc:
            assert reason in str(exc)
            return "rejected"

    assert sorted(race(2, approve)) == ["approved", "rejected"]
    rows = [store.status(r["id"], alice) for r in results]
    assert sorted(r["status"] for r in rows) == ["approved", "pending"]
    assert sum(r["cost"] for r in rows if r["status"] == "approved") == 51750
    assert sum(r["approver"] is None for r in rows) == 1


def test_retry_after_restart_and_revocation(store):
    keyed = args | {"idempotency_key": "key"}
    result = store.request(alice, **keyed)
    reopened = Workplace(store.path)
    assert reopened.request(bob, **keyed)["id"] != result["id"]
    reopened.transition(result["id"], bob, "approve")
    assert reopened.request(alice, **(keyed | {"department": " ENGINEERING "})) == result
    with pytest.raises(ValueError, match="different"):
        reopened.request(alice, **(keyed | {"count": 1}))
    with pytest.raises(PermissionError):
        reopened.request(replace(alice, departments=frozenset()), **keyed)


def test_resource_access_and_audit(store):
    result = store.request(alice, **args, idempotency_key="sensitive-key")
    aid = result["id"]
    for action in ("approve", "execute", "cancel"):
        with pytest.raises(PermissionError):
            store.transition(aid, other, action)
    with pytest.raises(PermissionError):
        store.status(aid, other)
    with pytest.raises(PermissionError):
        store.transition(aid, replace(alice, admin=True), "approve")
    assert store.status(aid, admin)["status"] == "pending"
    store.transition(aid, admin, "approve")
    store.transition(aid, admin, "cancel")
    with store.tx() as db:
        events = [dict(r) for r in db.execute("SELECT * FROM audit_events")]
    assert len({UUID(r["correlation_id"]) for r in events}) == len(events) == 9
    for r in events:
        assert r["at"]
        if r["decision"] == "deny":
            assert r["resource_id"] is None and r["department"] is None
        else:
            assert r["resource_id"] == aid and r["department"] == "engineering"
    assert sum(r["decision"] == "deny" and r["outcome"] == "denied" for r in events) == 5
    assert "sensitive-key" not in str(events)


def test_failed_retry_write_rolls_back_proposal(store):
    with store.tx() as db:
        db.execute("""CREATE TRIGGER fail_retry BEFORE INSERT ON retries
                      BEGIN SELECT RAISE(ABORT, 'injected'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        store.request(alice, **args, idempotency_key="retry")
    with store.tx() as db:
        for table in ("allocations", "items", "retries"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
        assert db.execute("SELECT outcome FROM audit_events").fetchone()[0] == "failed"
        db.execute("DROP TRIGGER fail_retry")
    assert store.request(alice, **args, idempotency_key="retry")["status"] == "pending"


def test_audit_failure_rolls_back_approval(store):
    aid = store.request(alice, **args)["id"]
    with store.tx() as db:
        db.execute("""CREATE TRIGGER fail_event BEFORE INSERT ON audit_events
                      WHEN NEW.operation='approve' BEGIN SELECT RAISE(ABORT, 'injected'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        store.transition(aid, bob, "approve")
    row = store.status(aid, alice)
    assert row["status"] == "pending" and row["approver"] is None


def test_database_realm(tmp_path):
    path = tmp_path / "realm.db"
    Workplace(path, realm="demo")
    with pytest.raises(ValueError, match="realm"):
        Workplace(path, realm="https://issuer.example/oauth")


def test_legacy_upgrade_preserves_state_and_audit(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE desks(id TEXT PRIMARY KEY, office TEXT, floor INTEGER, zone TEXT, amenity TEXT);
            CREATE TABLE items(allocation TEXT, desk TEXT, PRIMARY KEY(allocation,desk));
            CREATE TABLE allocations(id TEXT PRIMARY KEY, department TEXT, requester TEXT,
                start TEXT, end TEXT, status TEXT, cost INTEGER, approver TEXT);
            INSERT INTO allocations VALUES('old','Engineering','alice','2035-01-01',
                '2035-01-02','pending',25,NULL);
            CREATE TABLE audit(id INTEGER PRIMARY KEY, allocation TEXT, actor TEXT,
                action TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
            INSERT INTO audit(allocation, actor, action) VALUES('old','alice','request');
        """)
    with pytest.raises(ValueError, match="migration"):
        Workplace(path, realm="https://issuer.example")
    store = Workplace(path, realm="https://issuer.example", migrate=True)
    assert store.status("old", alice)["status"] == "pending"
    with pytest.raises(PermissionError):
        store.status("old", other)
    with store.tx() as db:
        assert db.execute("SELECT action FROM audit").fetchone()[0] == "request"
        assert db.execute("SELECT count(*) FROM audit_events").fetchone()[0] == 2
    with pytest.raises(ValueError, match="realm"):
        Workplace(path, realm="https://different.example")


@pytest.mark.parametrize("action", ["approve", "execute"])
def test_transition_racing_cancellation(store, action):
    aid = store.request(alice, **args)["id"]
    if action == "execute":
        store.transition(aid, bob, "approve")

    def attempt(i):
        if i == 0:
            return store.transition(aid, alice, "cancel")["status"]
        try:
            return store.transition(aid, bob, action)["status"]
        except ValueError as exc:
            assert "Invalid transition" in str(exc)
            return "rejected"

    cancelled, other_result = race(2, attempt)
    assert cancelled == "cancelled"
    assert other_result in {"rejected", "approved" if action == "approve" else "active"}
    assert store.status(aid, alice)["status"] == "cancelled"
    assert len(store.search(args["office"], args["start"], args["end"], principal=alice)) == 40


def test_conflicting_key_race(store):
    def run(i):
        try:
            return store.request(alice, **(args | {"count": i + 1}), idempotency_key="common")
        except ValueError as exc:
            assert "different request" in str(exc)
            return None

    results = race(2, run)
    assert results.count(None) == 1
    winner = 1 - results.index(None)
    assert run(winner) == results[winner]
    with store.tx(write=False) as db:
        assert db.execute("SELECT count(*) FROM allocations").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM items").fetchone()[0] == winner + 1


@pytest.mark.parametrize("key", ["", "a/b", "a b", "A" * 129, "abc\n", "é"])
def test_invalid_retry_key(store, key):
    with pytest.raises(ValueError, match="idempotency"):
        store.request(alice, **args, idempotency_key=key)


@pytest.mark.parametrize("executor", [alice, bob])
def test_authorized_execution_of_immutable_approval(store, executor):
    aid = store.request(alice, **args)["id"]
    store.transition(aid, bob, "approve")
    assert store.transition(aid, executor, "execute")["status"] == "active"


@pytest.mark.parametrize("change", [
    "UPDATE allocations SET approver='alice'",
    "UPDATE allocations SET requester='mallory'",
    "UPDATE allocations SET start='2035-01-02'",
    "UPDATE items SET desk='Mountain View-1-A-1' WHERE rowid=1",
    "UPDATE desks SET amenity='other'",
])
def test_changed_approval_cannot_execute(store, change):
    aid = store.request(alice, **args)["id"]
    store.transition(aid, bob, "approve")
    with store.tx() as db:
        db.execute(change)
    with pytest.raises(ValueError):
        store.transition(aid, alice, "execute")
    assert store.status(aid, bob)["status"] == "approved"


def test_past_date_and_stale_approval(store, monkeypatch):
    from datetime import date

    with pytest.raises(ValueError, match="past"):
        store.request(alice, **(args | {"start": "1999-01-01", "end": "1999-01-02"}))
    keyed = args | {"idempotency_key": "original"}
    proposal = store.request(alice, **keyed)
    approved = store.request(alice, **args)
    store.transition(approved["id"], bob, "approve")
    monkeypatch.setattr("core.today", lambda: date(2035, 1, 2))
    assert store.request(alice, **keyed) == proposal
    with pytest.raises(ValueError, match="past"):
        store.transition(proposal["id"], bob, "approve")
    with pytest.raises(ValueError, match="past"):
        store.transition(approved["id"], alice, "execute")


def test_fixed_desk_selection(store):
    proposal = args | {"count": 1, "floor": 1, "zone": "A"}
    a = store.request(alice, **proposal)
    b = store.request(alice, **proposal)
    store.transition(a["id"], bob, "approve")
    with pytest.raises(ValueError, match="Inventory changed"):
        store.transition(b["id"], bob, "approve")
    assert len(store.search("Fremont", args["start"], args["end"], 1, "A", principal=alice)) == 9


@pytest.mark.parametrize("department", ["Ｅngineering", "Eng\u200bineering", "sales\n",
                                        "engineering\x00", "engineering\t", "unregistered"])
def test_admin_cannot_create_ambiguous_department(store, department):
    with pytest.raises(ValueError):
        store.request(admin, **(args | {"department": department}))
    with pytest.raises(ValueError):
        replace(alice, departments=frozenset({department}))


def test_inventory_requires_principal(store):
    for fn, values in [(store.search, ("Fremont", args["start"], args["end"])),
                       (store.offices, ()), (store.layout, ("Fremont",))]:
        with pytest.raises(TypeError):
            fn(*values)
        with pytest.raises(PermissionError):
            fn(*values, principal=None)
        with pytest.raises(PermissionError):
            fn(*values, principal=replace(alice, scopes=frozenset()))


def test_read_retention_and_target_privacy(store, monkeypatch):
    monkeypatch.setattr("core.READ_LIMIT", 3)
    with pytest.raises(PermissionError):
        store.request(other, **args)
    for _ in range(8):
        store.offices(principal=alice)
    with store.tx(write=False) as db:
        assert db.execute("SELECT count(*) FROM audit_events WHERE operation='list_offices'").fetchone()[0] == 3
        row = db.execute("SELECT * FROM audit_events WHERE operation='request'").fetchone()
        assert row["decision"] == "deny" and row["department"] is None and row["resource_id"] is None


def test_older_writer_cannot_approve(store):
    aid = store.request(alice, **args)["id"]
    # Same allocation UPDATE shape as v0.2, on a connection unaware of schema versioning.
    from contextlib import closing
    with closing(sqlite3.connect(store.path)) as old:
        with pytest.raises(sqlite3.OperationalError, match="workplace_schema_version"):
            old.execute("UPDATE allocations SET status='approved', approver='mallory' WHERE id=?", (aid,))
    assert store.status(aid, alice)["status"] == "pending"
