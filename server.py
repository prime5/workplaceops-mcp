import argparse
import os
import re
import sqlite3
from functools import partial, wraps

import anyio

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictInt

from authorization import Verifier, identity
from core import Workplace, today
from principal import department_key

WORKERS = 4


def create_server(*, http: bool):
    verifier = Verifier() if http else None
    mcp = FastMCP(
        "WorkplaceOps", host="127.0.0.1", stateless_http=True, json_response=True,
        auth=verifier.settings if verifier else None, token_verifier=verifier,
    )
    default_db = "workplace-http.db" if http else "workplace.db"
    store = Workplace(os.getenv("WORKPLACE_DB", default_db),
                      realm=verifier.issuer if http else "demo")

    workers = anyio.CapacityLimiter(WORKERS)
    admission = anyio.Semaphore(WORKERS)

    def tool(*, read_only=True, destructive=False, idempotent=True):
        annotations = ToolAnnotations(
            readOnlyHint=read_only, destructiveHint=destructive,
            idempotentHint=idempotent, openWorldHint=False,
        )

        def register(fn):
            @wraps(fn)
            async def guarded(**kwargs):
                try:
                    admission.acquire_nowait()
                except anyio.WouldBlock:
                    raise RuntimeError("Workplace workers busy. Retry later.") from None
                try:
                    return await anyio.to_thread.run_sync(partial(fn, **kwargs), limiter=workers)
                except sqlite3.Error:
                    raise RuntimeError("Workplace storage unavailable") from None
                finally:
                    admission.release()

            return mcp.tool(annotations=annotations)(guarded)
        return register

    @tool()
    def list_offices() -> list[dict]:
        """List office floors, zones and desk capacities."""
        return store.offices(principal=identity(http))

    @tool()
    def get_office_layout(office: str, floor: StrictInt | None = None) -> list[dict]:
        """Show total desks by floor, zone and amenity, regardless of bookings."""
        return store.layout(office, floor, principal=identity(http))

    @tool()
    def search_available_desks(office: str, start: str, end: str, floor: StrictInt | None = None,
                               zone: str | None = None, amenity: str | None = None) -> list[dict]:
        """Find desks for an ISO date interval with exclusive end and optional filters."""
        return store.search(office, start, end, floor, zone, amenity, principal=identity(http))

    @tool(read_only=False, idempotent=False)
    def request_allocation(department: str, office: str, start: str, end: str, count: StrictInt,
                           floor: StrictInt | None = None, zone: str | None = None,
                           amenity: str | None = None, idempotency_key: str | None = None) -> dict:
        """Submit a pending proposal. Reuse the same idempotency_key for retries."""
        return store.request(identity(http), department, office, start, end, count, floor,
                             zone, amenity, idempotency_key)

    def transition(aid, action):
        return store.transition(aid.strip(), identity(http), action)

    @tool(read_only=False)
    def approve_allocation(allocation_id: str) -> dict:
        """Independently approve a proposal after capacity and budget checks."""
        return transition(allocation_id, "approve")

    @tool(read_only=False)
    def execute_allocation(allocation_id: str) -> dict:
        """Activate an approved allocation as an operator."""
        return transition(allocation_id, "execute")

    @tool(read_only=False, destructive=True)
    def cancel_allocation(allocation_id: str) -> dict:
        """Cancel an allocation as its requester or an operator."""
        return transition(allocation_id, "cancel")

    @tool()
    def get_allocation_status(allocation_id: str) -> dict:
        """Read an allocation visible to the current identity."""
        return store.status(allocation_id.strip(), identity(http))

    @mcp.resource("workplace://policies/allocation")
    async def policy() -> str:
        return ("All allocations require independent approval. Demo cost is USD 25 per desk-day. "
                "Department commitment cap is USD 100000. End dates are exclusive.")

    @mcp.prompt()
    async def plan_onboarding(department: str, office: str, start: str, end: str, count: str) -> str:
        department = department_key(department)
        if office not in {"Fremont", "San Francisco", "Mountain View"}:
            raise ValueError("Unknown office")
        if not re.fullmatch(r"[1-9][0-9]?", count) or int(count) > 40:
            raise ValueError("Count must be a decimal integer from 1 to 40")
        store.dates(start, end)
        if start < today().isoformat():
            raise ValueError("Start date is in the past")
        return (f"Plan workspace for {count} members of {department} in {office} from {start} to {end}. "
                "Discover inventory, ask about floor, zone and amenity preferences, explain costs, "
                "and submit a proposal only with user consent. Do not approve your own request.")

    return mcp


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    transport = parser.parse_args().transport
    create_server(http=transport == "streamable-http").run(transport=transport)
