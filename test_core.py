import pytest
from core import Workplace
@pytest.fixture
def w(tmp_path): return Workplace(tmp_path/'test.db')
def req(w,count=3): return w.request('alice','engineering','Fremont','2027-01-01','2027-01-03',count,1,'A')
def test_lifecycle(w):
    a=req(w)['id']; assert len(w.search('Fremont','2027-01-01','2027-01-03',1,'A'))==10
    with pytest.raises(PermissionError): w.transition(a,'alice','approve','approver')
    w.transition(a,'bob','approve','approver'); assert len(w.search('Fremont','2027-01-01','2027-01-03',1,'A'))==7
    w.transition(a,'ops','execute','operator'); assert w.transition(a,'ops','execute','operator')['status']=='active'
    w.transition(a,'alice','cancel','requester'); assert len(w.search('Fremont','2027-01-01','2027-01-03',1,'A'))==10
def test_conflict(w):
    a,b=req(w,8)['id'],req(w,8)['id']; w.transition(a,'bob','approve','approver')
    with pytest.raises(ValueError): w.transition(b,'bob','approve','approver')
def test_validation(w):
    with pytest.raises(ValueError): req(w,0)
    with pytest.raises(ValueError): req(w,11)
    with pytest.raises(ValueError): w.search('Fremont','2027-01-03','2027-01-01')
def test_access(w):
    a=req(w)['id']
    with pytest.raises(PermissionError): w.status(a,'eve','requester')
    with pytest.raises(PermissionError): w.transition(a,'eve','execute','requester')
def test_budget(w):
    a=w.request('alice','engineering','Fremont','2027-01-01','2028-01-01',40)['id']
    with pytest.raises(ValueError): w.transition(a,'bob','approve','approver')


def test_budget_normalized_department(w):
    for i, department in enumerate(["Field  Ops", "  FIELD ops "]):
        proposal = w.request("alice", department, ("Fremont", "Mountain View")[i], "2027-01-01", "2027-04-01", 23)
        if i == 0:
            w.transition(proposal["id"], "bob", "approve", "approver")
        else:
            with pytest.raises(ValueError, match="budget"):
                w.transition(proposal["id"], "bob", "approve", "approver")


@pytest.mark.parametrize("office,floor", [("  ", None), ("Unknown", None), ("Fremont", 0), ("Fremont", 3)])
def test_invalid_location(w, office, floor):
    with pytest.raises(ValueError):
        w.layout(office, floor)


def test_invalid_date(w):
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        w.search("Fremont", "2027-02-29", "2027-03-01")
