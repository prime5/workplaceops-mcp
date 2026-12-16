import pytest
from core import Workplace
from principal import Principal


def member(name, *actions):
    return Principal(name, frozenset({"workplace:read", *(f"allocation:{a}" for a in actions)}),
                     frozenset({"engineering", "field ops"}))


alice = member("alice", "request", "cancel", "approve")
bob = member("bob", "approve")
ops = member("ops", "execute")
eve = member("eve")


@pytest.fixture
def w(tmp_path): return Workplace(tmp_path/'test.db')
def req(w,count=3): return w.request(alice,'engineering','Fremont','2035-01-01','2035-01-03',count,1,'A')
def test_lifecycle(w):
    a=req(w)['id']; assert len(w.search('Fremont','2035-01-01','2035-01-03',1,'A',principal=alice))==10
    with pytest.raises(PermissionError): w.transition(a,alice,'approve')
    w.transition(a,bob,'approve'); assert len(w.search('Fremont','2035-01-01','2035-01-03',1,'A',principal=alice))==7
    w.transition(a,ops,'execute'); assert w.transition(a,ops,'execute')['status']=='active'
    w.transition(a,alice,'cancel'); assert len(w.search('Fremont','2035-01-01','2035-01-03',1,'A',principal=alice))==10
def test_conflict(w):
    a,b=req(w,8)['id'],req(w,8)['id']; w.transition(a,bob,'approve')
    with pytest.raises(ValueError): w.transition(b,bob,'approve')
def test_validation(w):
    with pytest.raises(ValueError): req(w,0)
    with pytest.raises(ValueError): req(w,11)
    with pytest.raises(ValueError): w.search('Fremont','2035-01-03','2035-01-01',principal=alice)
def test_access(w):
    a=req(w)['id']
    with pytest.raises(PermissionError): w.status(a,eve)
    with pytest.raises(PermissionError): w.transition(a,eve,'execute')
def test_budget(w):
    a=w.request(alice,'engineering','Fremont','2035-01-01','2036-01-01',40)['id']
    with pytest.raises(ValueError): w.transition(a,bob,'approve')


def test_budget_normalized_department(w):
    for i, department in enumerate(["Field  Ops", "  FIELD ops "]):
        proposal = w.request(alice, department, ("Fremont", "Mountain View")[i], "2035-01-01", "2035-04-01", 23)
        if i == 0:
            w.transition(proposal["id"], bob, "approve")
        else:
            with pytest.raises(ValueError, match="budget"):
                w.transition(proposal["id"], bob, "approve")


@pytest.mark.parametrize("office,floor", [("  ", None), ("Unknown", None), ("Fremont", 0), ("Fremont", 3)])
def test_invalid_location(w, office, floor):
    with pytest.raises(ValueError):
        w.layout(office, floor, principal=alice)


def test_invalid_date(w):
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        w.search("Fremont", "2035-02-29", "2035-03-01", principal=alice)
