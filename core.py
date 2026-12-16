import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from uuid import uuid4

from principal import Principal, department_key
from schema import VERSION, approval_digest, initialize, trim_reads


def label(value):
    value = " ".join(value.split())
    if not value or len(value) > 128:
        raise ValueError("Expected a nonblank label up to 128 characters")
    return value


LOCK_SECONDS = 0.75
READ_LIMIT = 1000
READ_AUDIT_SECONDS = 0.025


def today():
    return datetime.now(timezone.utc).date()


class Workplace:
    def __init__(self, path, *, realm="local", migrate=False):
        self.path = path
        self.realm = realm
        with self.tx() as db:
            initialize(db, realm, migrate, READ_LIMIT)

    @contextmanager
    def tx(self, *, write=True, timeout=LOCK_SECONDS):
        db = sqlite3.connect(self.path, timeout=timeout)
        db.row_factory = sqlite3.Row
        db.create_function("workplace_schema_version", 0, lambda: VERSION)
        db.create_function("department_key", 1, department_key, deterministic=True)
        try:
            if not write:
                db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def dates(start, end):
        try:
            a, b = date.fromisoformat(start), date.fromisoformat(end)
        except ValueError:
            raise ValueError("Expected valid YYYY-MM-DD dates") from None
        if a.isoformat() != start or b.isoformat() != end or b <= a:
            raise ValueError("Use ISO dates with an exclusive end after the start")
        return (b - a).days

    @contextmanager
    def inventory(self, principal, operation):
        with self.read_operation(principal, operation) as (db, event):
            event["resource"] = "inventory"
            yield db

    def offices(self, *, principal):
        with self.inventory(principal, "list_offices") as db:
            return [dict(r) for r in db.execute("""
                SELECT office, floor, zone, count(*) capacity
                FROM desks GROUP BY office, floor, zone""")]

    def _location(self, db, office, floor):
        name = label(office)
        if floor is not None and (type(floor) is not int or not 1 <= floor <= 2147483647):
            raise ValueError("Invalid floor")
        row = db.execute(
            "SELECT office FROM desks WHERE office=? COLLATE NOCASE AND (? IS NULL OR floor=?) LIMIT 1",
            (name, floor, floor),
        ).fetchone()
        if not row:
            raise ValueError("Unknown office or floor")
        return row["office"]

    def layout(self, office, floor=None, *, principal):
        with self.inventory(principal, "get_office_layout") as db:
            office = self._location(db, office, floor)
            return [dict(row) for row in db.execute("""
                SELECT office, floor, zone, amenity, count(*) AS capacity
                FROM desks WHERE office=? AND (? IS NULL OR floor=?)
                GROUP BY office, floor, zone, amenity ORDER BY floor, zone, amenity
            """, (office, floor, floor))]

    def _search(self, db, office, start, end, floor=None, zone=None, amenity=None):
        self.dates(start,end)
        office = self._location(db, office, floor)
        zone = label(zone).upper() if zone is not None else None
        amenity = label(amenity).lower() if amenity is not None else None
        return [dict(r) for r in db.execute("""
            SELECT * FROM desks d WHERE office=? AND (? IS NULL OR floor=?)
            AND (? IS NULL OR zone=?) AND (? IS NULL OR amenity=?)
            AND NOT EXISTS(
                SELECT 1 FROM items i JOIN allocations a ON a.id=i.allocation
                WHERE i.desk=d.id AND a.status IN ('approved','active') AND a.start<? AND a.end>?
            ) ORDER BY id""", (office, floor, floor, zone, zone, amenity, amenity, end, start))]

    def search(self, office, start, end, floor=None, zone=None, amenity=None, *, principal):
        with self.inventory(principal, "search_available_desks") as db:
            return self._search(db, office, start.strip(), end.strip(), floor, zone, amenity)

    def _event(self, principal, operation):
        if not isinstance(principal, Principal):
            raise PermissionError("Explicit principal required")
        if principal.source != ("demo" if self.realm == "demo" else "oauth"):
            raise PermissionError("Identity source mismatch")
        return {"department": None, "resource": None, "outcome": "success",
                "actor": principal.subject, "source": principal.source, "operation": operation,
                "correlation": str(uuid4()), "decision": "allow"}

    @staticmethod
    def _audit(db, event, error):
        if isinstance(error, PermissionError):
            event.update(decision="deny", outcome="denied", department=None, resource=None)
        elif error is not None:
            event["outcome"] = "failed"
        db.execute("""INSERT INTO audit_events
            (correlation_id, actor, source, department, operation, resource_id, decision, outcome)
            VALUES (:correlation,:actor,:source,:department,:operation,:resource,:decision,:outcome)""", event)

    @contextmanager
    def read_operation(self, principal, operation):
        event = self._event(principal, operation)
        error = None
        try:
            principal.require(operation)
            with self.tx(write=False) as db:
                yield db, event
        except Exception as exc:
            error = exc
        try:
            with self.tx(timeout=READ_AUDIT_SECONDS) as db:
                self._audit(db, event, error)
                trim_reads(db, operation, READ_LIMIT)
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
        if error is not None:
            raise error

    @contextmanager
    def operation(self, principal: Principal, operation):
        event = self._event(principal, operation)
        error = None
        with self.tx() as db:
            db.execute("SAVEPOINT work")
            try:
                principal.require(operation)
                yield db, event
            except Exception as exc:
                db.execute("ROLLBACK TO work")
                error = exc
            db.execute("RELEASE work")
            self._audit(db, event, error)
        if error is not None:
            raise error

    def request(self, principal, department, office, start, end, count, floor=None,
                zone=None, amenity=None, idempotency_key=None):
        with self.operation(principal, "request") as (db, event):
            department = department_key(department)
            principal.require("request", department)
            event["department"] = department
            start, end = start.strip(), end.strip()
            if type(count) is not int or count < 1:
                raise ValueError("Count must be positive")
            cost = count * self.dates(start, end) * 25
            office = self._location(db, office, floor)
            zone = label(zone).upper() if zone is not None else None
            amenity = label(amenity).lower() if amenity is not None else None
            if idempotency_key is not None:
                if not re.fullmatch(r"[a-zA-Z0-9._:-]{1,128}", idempotency_key):
                    raise ValueError("Invalid idempotency key")
                key = (principal.source, principal.subject, "request",
                       hashlib.sha256(idempotency_key.encode()).hexdigest())
                payload = [event["department"], office, start, end, count, floor, zone, amenity]
                fingerprint = hashlib.sha256(json.dumps(payload).encode()).hexdigest()
                prior = db.execute("""SELECT fingerprint, response FROM retries
                    WHERE source=? AND actor=? AND operation=? AND key_hash=?""", key).fetchone()
                if prior:
                    if prior["fingerprint"] != fingerprint:
                        raise ValueError("Idempotency key already used for a different request")
                    result = json.loads(prior["response"])
                    event.update(resource=result["id"], outcome="replayed")
                    return result

            if date.fromisoformat(start) < today():
                raise ValueError("Start date is in the past")
            desks = self._search(db, office, start, end, floor, zone, amenity)
            if len(desks) < count:
                raise ValueError("Insufficient availability")
            aid = str(uuid4())
            event["resource"] = aid
            db.execute("INSERT INTO allocations VALUES(?,?,?,?,?,?,?,NULL)",
                       (aid, department, principal.subject, start, end, "pending", cost))
            db.executemany("INSERT INTO items VALUES(?,?)", [(aid, d["id"]) for d in desks[:count]])
            result = {"id": aid, "status": "pending", "cost_usd": cost}
            if idempotency_key is not None:
                db.execute("INSERT INTO retries VALUES(?,?,?,?,?,?)", (*key, fingerprint, json.dumps(result)))
            return result

    def _authorized_row(self, db, event, aid, principal, operation):
        row = db.execute("SELECT * FROM allocations WHERE id=?", (aid,)).fetchone()
        if row and row["department"]:
            event.update(resource=row["id"], department=department_key(row["department"]))
        principal.check_resource(row, operation)
        return row

    def transition(self, aid, principal, action):
        states = {"approve": ("pending", "approved"), "execute": ("approved", "active"),
                  "cancel": (None, "cancelled")}
        if action not in states:
            raise ValueError("Unknown action")
        with self.operation(principal, action) as (db, event):
            row = self._authorized_row(db, event, aid, principal, action)
            old, new = states[action]
            if row["status"] == new:
                event["outcome"] = "unchanged"
                return {"id": aid, "status": new}
            if old and row["status"] != old:
                raise ValueError("Invalid transition")
            if action in {"approve", "execute"}:
                days = self.dates(row["start"], row["end"])
                if date.fromisoformat(row["start"]) < today():
                    raise ValueError("Start date is in the past")
                approver = principal.subject if action == "approve" else row["approver"]
                digest = approval_digest(db, row, approver)
                count = db.execute("SELECT count(*) FROM items WHERE allocation=?", (aid,)).fetchone()[0]
                if row["cost"] != days * count * 25:
                    raise ValueError("Allocation cost changed")
                if action == "execute":
                    seal = db.execute("SELECT digest FROM approvals WHERE allocation=?", (aid,)).fetchone()
                    if not seal or seal[0] != digest:
                        raise ValueError("Approved allocation changed")
                conflict = db.execute("""
                    SELECT 1 FROM items x JOIN items y ON x.desk=y.desk
                    JOIN allocations b ON b.id=y.allocation
                    WHERE x.allocation=? AND b.id!=? AND b.status IN ('approved','active')
                    AND b.start<? AND b.end>? LIMIT 1""", (aid, aid, row["end"], row["start"])).fetchone()
                if conflict:
                    raise ValueError("Inventory changed; submit a new request")
                spent = db.execute("""SELECT coalesce(sum(cost),0) FROM allocations
                    WHERE department_key(department)=? AND id!=? AND status IN ('approved','active')""",
                    (event["department"], aid)).fetchone()[0]
                if spent + row["cost"] > 100000:
                    raise ValueError("Department budget exceeded")
                if action == "approve":
                    db.execute("INSERT INTO approvals VALUES(?,?)", (aid, digest))
            db.execute("""UPDATE allocations SET status=?,
                approver=CASE WHEN ?='approve' THEN ? ELSE approver END WHERE id=?""",
                (new, action, principal.subject, aid))
            return {"id": aid, "status": new}

    def status(self, aid, principal):
        with self.read_operation(principal, "status") as (db, event):
            return dict(self._authorized_row(db, event, aid, principal, "status"))
