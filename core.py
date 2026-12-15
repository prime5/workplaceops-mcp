import sqlite3
from contextlib import contextmanager
from datetime import date
from uuid import uuid4

def label(value):
    value = " ".join(value.split())
    if not value or len(value) > 128:
        raise ValueError("Expected a nonblank label up to 128 characters")
    return value


def department_key(value):
    return " ".join(value.split()).casefold()


class Workplace:
    def __init__(self, path):
        self.path = path
        with self.tx() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS desks(id TEXT PRIMARY KEY, office TEXT, floor INTEGER, zone TEXT, amenity TEXT);
            CREATE TABLE IF NOT EXISTS allocations(id TEXT PRIMARY KEY, department TEXT, requester TEXT, start TEXT, end TEXT, status TEXT, cost INTEGER, approver TEXT);
            CREATE TABLE IF NOT EXISTS items(allocation TEXT, desk TEXT, PRIMARY KEY(allocation,desk));
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, allocation TEXT, actor TEXT, action TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);''')
            db.executemany('INSERT OR IGNORE INTO desks VALUES(?,?,?,?,?)', [(f'{o}-{f}-{z}-{i}',o,f,z,'standing' if i%2 else 'standard') for o in ('Fremont','San Francisco','Mountain View') for f in (1,2) for z in ('A','B') for i in range(1,11)])
    @contextmanager
    def tx(self):
        db=sqlite3.connect(self.path,timeout=10); db.row_factory=sqlite3.Row
        db.create_function("department_key", 1, department_key, deterministic=True)
        try:
            db.execute('BEGIN IMMEDIATE'); yield db; db.commit()
        except BaseException:
            db.rollback(); raise
        finally: db.close()
    def dates(self,start,end):
        try:
            a,b=date.fromisoformat(start),date.fromisoformat(end)
        except ValueError:
            raise ValueError("Expected valid YYYY-MM-DD dates") from None
        if a.isoformat()!=start or b.isoformat()!=end or b<=a: raise ValueError('Use ISO dates; end is exclusive and must follow start')
        return (b-a).days
    def offices(self):
        with self.tx() as db: return [dict(r) for r in db.execute('SELECT office, floor, zone, count(*) capacity FROM desks GROUP BY office,floor,zone')]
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

    def layout(self, office, floor=None):
        with self.tx() as db:
            office = self._location(db, office, floor)
            return [dict(row) for row in db.execute("""
                SELECT office, floor, zone, amenity, count(*) AS capacity
                FROM desks WHERE office=? AND (? IS NULL OR floor=?)
                GROUP BY office, floor, zone, amenity ORDER BY floor, zone, amenity
            """, (office, floor, floor))]

    def _search(self,db,office,start,end,floor=None,zone=None,amenity=None):
        self.dates(start,end)
        office = self._location(db, office, floor)
        zone = label(zone).upper() if zone is not None else None
        amenity = label(amenity).lower() if amenity is not None else None
        return [dict(r) for r in db.execute('''SELECT * FROM desks d WHERE office=? AND (? IS NULL OR floor=?) AND (? IS NULL OR zone=?) AND (? IS NULL OR amenity=?) AND NOT EXISTS(SELECT 1 FROM items i JOIN allocations a ON a.id=i.allocation WHERE i.desk=d.id AND a.status IN ('approved','active') AND a.start<? AND a.end>?) ORDER BY id''',(office,floor,floor,zone,zone,amenity,amenity,end,start))]
    def search(self,office,start,end,floor=None,zone=None,amenity=None):
        start, end = start.strip(), end.strip()
        with self.tx() as db: return self._search(db,office,start,end,floor,zone,amenity)
    def request(self,actor,department,office,start,end,count,floor=None,zone=None,amenity=None):
        start, end = start.strip(), end.strip()
        department = label(department)
        if type(count) is not int or count<1: raise ValueError('Count must be positive')
        days=self.dates(start,end); cost=count*days*25
        with self.tx() as db:
            desks=self._search(db,office,start,end,floor,zone,amenity)
            if len(desks)<count: raise ValueError('Insufficient availability')
            aid=str(uuid4()); db.execute('INSERT INTO allocations VALUES(?,?,?,?,?,?,?,NULL)',(aid,department,actor,start,end,'pending',cost))
            db.executemany('INSERT INTO items VALUES(?,?)',[(aid,d['id']) for d in desks[:count]])
            db.execute('INSERT INTO audit(allocation,actor,action) VALUES(?,?,?)',(aid,actor,'request'))
            return {'id':aid,'status':'pending','cost_usd':cost}
    def transition(self,aid,actor,action,role):
        with self.tx() as db:
            a=db.execute('SELECT * FROM allocations WHERE id=?',(aid,)).fetchone()
            if not a: raise ValueError('Unknown allocation')
            if action=='approve':
                if role!='approver' or actor==a['requester']: raise PermissionError('Independent approver required')
                old,new='pending','approved'
            elif action=='execute':
                if role!='operator': raise PermissionError('Operator required')
                old,new='approved','active'
            elif action=='cancel':
                if actor!=a['requester'] and role!='operator': raise PermissionError('Not authorized')
                old,new=a['status'],'cancelled'
            else: raise ValueError('Unknown action')
            if a['status']==new: return {'id':aid,'status':new}
            if a['status']!=old: raise ValueError('Invalid transition')
            if action=='approve':
                conflict=db.execute('''SELECT 1 FROM items x JOIN items y ON x.desk=y.desk JOIN allocations b ON b.id=y.allocation WHERE x.allocation=? AND b.id!=? AND b.status IN ('approved','active') AND b.start<? AND b.end>?''',(aid,aid,a['end'],a['start'])).fetchone()
                if conflict: raise ValueError('Inventory changed; submit a new request')
                spent=db.execute("SELECT coalesce(sum(cost),0) FROM allocations WHERE department_key(department)=department_key(?) AND status IN ('approved','active')",(a['department'],)).fetchone()[0]
                if spent+a['cost']>100000: raise ValueError('Department budget exceeded')
            db.execute('UPDATE allocations SET status=?, approver=CASE WHEN ?=\'approve\' THEN ? ELSE approver END WHERE id=?',(new,action,actor,aid))
            db.execute('INSERT INTO audit(allocation,actor,action) VALUES(?,?,?)',(aid,actor,action)); return {'id':aid,'status':new}
    def status(self,aid,actor,role):
        with self.tx() as db:
            a=db.execute('SELECT * FROM allocations WHERE id=?',(aid,)).fetchone()
            if not a or (a['requester']!=actor and role not in ('approver','operator')): raise PermissionError('Allocation unavailable')
            return dict(a)
