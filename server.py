import argparse
import os
import sqlite3
from functools import wraps

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictInt

from authorization import Verifier, identity
from core import Workplace


def create_server(*, http: bool):
    verifier = Verifier() if http else None
    mcp = FastMCP(
        "WorkplaceOps", host="127.0.0.1", stateless_http=True, json_response=True,
        auth=verifier.settings if verifier else None, token_verifier=verifier,
    )
    default_db = "workplace-http.db" if http else "workplace.db"
    store = Workplace(os.getenv("WORKPLACE_DB", default_db))

    def tool(scope="workplace:read", *, destructive=False, idempotent=True):
        annotations = ToolAnnotations(
            readOnlyHint=scope == "workplace:read", destructiveHint=destructive,
            idempotentHint=idempotent, openWorldHint=False,
        )

        def register(fn):
            @wraps(fn)
            def guarded(**kwargs):
                identity(http, scope)
                try:
                    return fn(**kwargs)
                except sqlite3.Error:
                    raise RuntimeError("Workplace storage unavailable") from None

            return mcp.tool(annotations=annotations)(guarded)
        return register

    @tool()
    def list_offices() -> list[dict]:
        """List office floors, zones and desk capacities."""
        return store.offices()

    @tool()
    def get_office_layout(office: str, floor: StrictInt | None = None) -> list[dict]:
        """Show total desks by floor, zone and amenity, regardless of bookings."""
        return store.layout(office, floor)

    @tool()
    def search_available_desks(office: str, start: str, end: str, floor: StrictInt | None = None,
                               zone: str | None = None, amenity: str | None = None) -> list[dict]:
        """Find desks for an ISO date interval with exclusive end and optional filters."""
        return store.search(office, start, end, floor, zone, amenity)

    @tool("allocation:request", idempotent=False)
    def request_allocation(department: str, office: str, start: str, end: str, count: StrictInt,
                           floor: StrictInt | None = None, zone: str | None = None,
                           amenity: str | None = None) -> dict:
        """Submit a pending proposal. Desks are reserved only upon approval."""
        actor, _ = identity(http, "allocation:request")
        return store.request(actor, department, office, start, end, count, floor, zone, amenity)

    def transition(aid, action):
        actor, role = identity(http, f"allocation:{action}")
        return store.transition(aid.strip(), actor, action, role)

    @tool("allocation:approve", destructive=True)
    def approve_allocation(allocation_id: str) -> dict:
        """Independently approve a proposal after capacity and budget checks."""
        return transition(allocation_id, "approve")

    @tool("allocation:execute", destructive=True)
    def execute_allocation(allocation_id: str) -> dict:
        """Activate an approved allocation as an operator."""
        return transition(allocation_id, "execute")

    @tool("allocation:cancel", destructive=True)
    def cancel_allocation(allocation_id: str) -> dict:
        """Cancel an allocation as its requester or an operator."""
        return transition(allocation_id, "cancel")

    @tool()
    def get_allocation_status(allocation_id: str) -> dict:
        """Read an allocation visible to the current identity."""
        return store.status(allocation_id.strip(), *identity(http, "workplace:read"))

    @mcp.resource("workplace://policies/allocation")
    def policy() -> str:
        return ("All allocations require independent approval. Demo cost is USD 25 per desk-day. "
                "Department commitment cap is USD 100000. End dates are exclusive.")

    @mcp.prompt()
    def plan_onboarding(department: str, office: str, start: str, end: str, count: int) -> str:
        return (f"Plan workspace for {count} members of {department} in {office} from {start} to {end}. "
                "Discover inventory, ask about floor, zone and amenity preferences, explain costs, "
                "and submit a proposal only with user consent. Do not approve your own request.")

    return mcp


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    transport = parser.parse_args().transport
    create_server(http=transport == "streamable-http").run(transport=transport)
