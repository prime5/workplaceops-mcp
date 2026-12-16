import re
from dataclasses import dataclass

DEPARTMENTS = frozenset({"engineering", "sales", "field ops"})
MAX_DEPARTMENTS = 16


def department_key(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z ]{1,64}", value):
        raise ValueError("Invalid department identifier")
    key = " ".join(value.lower().split())
    if key not in DEPARTMENTS:
        raise ValueError("Unknown department")
    return key


@dataclass(frozen=True)
class Principal:
    subject: str
    scopes: frozenset[str]
    departments: frozenset[str]
    admin: bool = False
    source: str = "oauth"

    def __post_init__(self):
        if (not isinstance(self.subject, str) or not 1 <= len(self.subject) <= 128
                or not self.subject.isprintable() or self.subject != self.subject.strip()
                or type(self.admin) is not bool or len(self.departments) > MAX_DEPARTMENTS
                or self.source not in {"oauth", "demo"}):
            raise ValueError("Invalid principal")
        object.__setattr__(self, "departments", frozenset(department_key(d) for d in self.departments))

    def require(self, operation, department=None):
        if operation not in {"request", "approve", "execute", "cancel", "status",
                             "list_offices", "get_office_layout", "search_available_desks"}:
            raise PermissionError("Unknown operation")
        if "workplace:read" not in self.scopes:
            raise PermissionError("Read scope required")
        if operation in {"request", "approve", "execute", "cancel"}:
            if f"allocation:{operation}" not in self.scopes:
                raise PermissionError("Allocation scope required")
        if department is not None and department_key(department) not in self.departments and not self.admin:
            raise PermissionError("Allocation unavailable")

    def check_resource(self, row, operation):
        if not row or not row["department"]:
            raise PermissionError("Allocation unavailable")
        self.require(operation, row["department"])
        owner = self.subject == row["requester"]
        operator = "allocation:execute" in self.scopes
        if operation == "approve" and owner:
            raise PermissionError("Independent approver required")
        if operation == "status" and not (owner or operator or self.admin or "allocation:approve" in self.scopes):
            raise PermissionError("Allocation unavailable")
        if operation == "cancel" and not (owner or operator or self.admin):
            raise PermissionError("Allocation unavailable")
