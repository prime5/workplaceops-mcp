"""Transactional initialization and explicit adoption of reviewed legacy files."""
import hashlib
import json
import re
from datetime import date

from principal import department_key

VERSION = 1
DDL = """CREATE TABLE desks(id TEXT PRIMARY KEY, office TEXT, floor INTEGER, zone TEXT, amenity TEXT);
            CREATE TABLE allocations(id TEXT PRIMARY KEY, department TEXT, requester TEXT, start TEXT, end TEXT, status TEXT, cost INTEGER, approver TEXT);
            CREATE TABLE items(allocation TEXT, desk TEXT, PRIMARY KEY(allocation,desk));
            CREATE TABLE audit_events(
                correlation_id TEXT PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP,
                actor TEXT NOT NULL, source TEXT NOT NULL, department TEXT, operation TEXT NOT NULL,
                resource_id TEXT, decision TEXT NOT NULL, outcome TEXT NOT NULL);
            CREATE TABLE retries(
                source TEXT, actor TEXT, operation TEXT, key_hash TEXT, fingerprint TEXT NOT NULL,
                response TEXT NOT NULL, PRIMARY KEY(source, actor, operation, key_hash)) WITHOUT ROWID;
CREATE TABLE identity_realm(id INTEGER PRIMARY KEY CHECK(id=1), realm TEXT NOT NULL);
CREATE TABLE approvals(allocation TEXT PRIMARY KEY, digest TEXT NOT NULL)"""
TABLES = {stmt.split()[2].split("(")[0]: stmt.strip() for stmt in DDL.split(";")}
LEGACY = {"allocations", "items", "desks"}
READ_INDEX = "CREATE INDEX read_events ON audit_events(operation)"


def signature(sql):
    return re.sub(r"\s+", "", sql).lower()


def approval_digest(db, row, approver):
    desks = [tuple(d) for d in db.execute("""
        SELECT i.desk, d.office, d.floor, d.zone, d.amenity FROM items i
        JOIN desks d ON d.id=i.desk WHERE i.allocation=? ORDER BY i.desk""", (row["id"],))]
    count = db.execute("SELECT count(*) FROM items WHERE allocation=?", (row["id"],)).fetchone()[0]
    if not desks or len(desks) != count or not approver or approver == row["requester"]:
        raise ValueError("Invalid approved inventory or approver")
    values = [row[k] for k in ("id", "department", "requester", "start", "end", "cost")]
    return hashlib.sha256(json.dumps([values, approver, desks]).encode()).hexdigest()


# A compatibility tripwire for older writers. Filesystem access remains privileged.
GUARDS = {
    f"require_v1_{action}": f"""CREATE TRIGGER require_v1_{action} BEFORE {action} ON allocations
        WHEN workplace_schema_version() != 1
        BEGIN SELECT RAISE(ABORT, 'Unsupported writer'); END"""
    for action in ("insert", "update", "delete")
}


def validate_commitments(db):
    conflict = db.execute("""
        SELECT 1 FROM items x JOIN items y ON x.desk=y.desk AND x.allocation<y.allocation
        JOIN allocations a ON a.id=x.allocation JOIN allocations b ON b.id=y.allocation
        WHERE a.status IN ('approved','active') AND b.status IN ('approved','active')
          AND a.start<b.end AND b.start<a.end LIMIT 1""").fetchone()
    if conflict:
        raise ValueError("Conflicting legacy commitments")
    totals = {}
    for row in db.execute("SELECT * FROM allocations"):
        dept = department_key(row["department"])
        if row["status"] not in {"approved", "active", "pending", "cancelled"}:
            raise ValueError("Invalid allocation status")
        if row["status"] not in {"approved", "active"}:
            continue
        start, end = date.fromisoformat(row["start"]), date.fromisoformat(row["end"])
        if start.isoformat() != row["start"] or end.isoformat() != row["end"]:
            raise ValueError("Invalid legacy commitment dates")
        days = (end - start).days
        count = db.execute("SELECT count(*) FROM items WHERE allocation=?", (row["id"],)).fetchone()[0]
        if days <= 0 or not count or row["cost"] != count * days * 25:
            raise ValueError("Invalid legacy commitment cost")
        totals[dept] = totals.get(dept, 0) + row["cost"]
        if totals[dept] > 100000:
            raise ValueError("Legacy commitments exceed department budget")
        db.execute("INSERT INTO approvals VALUES(?,?)",
                   (row["id"], approval_digest(db, row, row["approver"])))


def trim_reads(db, operation, limit):
    db.execute("""DELETE FROM audit_events WHERE operation=? AND rowid <= (
        SELECT rowid FROM audit_events WHERE operation=?
        ORDER BY rowid DESC LIMIT 1 OFFSET ?)""", (operation, operation, limit))


def initialize(db, realm, migrate, read_limit):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, VERSION):
        raise ValueError("Unsupported schema version")
    tables = dict(db.execute("""SELECT name, sql FROM sqlite_master
        WHERE type='table' AND name NOT LIKE 'sqlite_%'"""))
    if migrate and (version or not tables):
        raise ValueError("Expected an existing unversioned database")
    if tables and not version and not migrate:
        raise ValueError("Explicit legacy migration required")
    triggers = dict(db.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger'"))
    if triggers != (GUARDS if version else {}):
        raise ValueError("Invalid schema triggers")
    if version and not TABLES.keys() <= tables.keys():
        raise ValueError("Incomplete schema")
    if migrate and (not LEGACY <= tables.keys() or "approvals" in tables):
        raise ValueError("Incomplete legacy schema")
    if tables.keys() - TABLES.keys() - {"audit"}:
        raise ValueError("Unexpected database tables")
    for name in tables.keys() & TABLES.keys():
        if signature(tables[name]) != signature(TABLES[name]):
            raise ValueError(f"Invalid schema for {name}")
    if "identity_realm" in tables:
        if [tuple(r) for r in db.execute("SELECT * FROM identity_realm")] != [(1, realm)]:
            raise ValueError("Database belongs to another identity realm")
    if tables:
        for row in db.execute("SELECT DISTINCT department FROM allocations"):
            department_key(row[0])
    if version:
        return
    for name, statement in TABLES.items():
        if name not in tables:
            db.execute(statement)
    if "identity_realm" not in tables:
        db.execute("INSERT INTO identity_realm VALUES(1, ?)", (realm,))
    if not tables:
        db.executemany("INSERT INTO desks VALUES(?,?,?,?,?)", [
            (f"{o}-{f}-{z}-{i}", o, f, z, "standing" if i % 2 else "standard")
            for o in ("Fremont", "San Francisco", "Mountain View")
            for f in (1, 2) for z in ("A", "B") for i in range(1, 11)])
    validate_commitments(db)
    for guard in GUARDS.values():
        db.execute(guard)
    db.execute("UPDATE audit_events SET department=NULL, resource_id=NULL WHERE decision='deny'")
    db.execute(READ_INDEX)
    for operation in ("list_offices", "search_available_desks", "get_office_layout", "status"):
        trim_reads(db, operation, read_limit)
    db.execute(f"PRAGMA user_version={VERSION}")
