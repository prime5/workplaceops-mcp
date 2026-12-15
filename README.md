# WorkplaceOps MCP
A local-first enterprise workspace allocation MCP prototype using synthetic data. Supports office/floor/zone/amenity discovery, date-range availability, dynamic team allocations, independent approval, activation and cancellation. SQLite transactions protect against overlapping approved reservations. All dates use exclusive end semantics.

## Run
```sh
uv sync
uv run python server.py
# In another terminal, inspect tools, resources and prompts:
npx -y @modelcontextprotocol/inspector uv run python server.py
uv run pytest -q
```
The stdio server is intended for a trusted local client. Set `WORKPLACE_DB` to an absolute shared database path for multiple demo sessions. Set `WORKPLACE_ACTOR` and `WORKPLACE_ROLE` in the client process configuration. Default identity is `demo-requester` / `requester`. Restart or launch separate trusted sessions as `bob` / `approver` and `ops` / `operator` to approve and activate a request. These environment variables simulate identity; they are not authentication or a security boundary against local users.

## Demo
1. List offices and search Fremont, floor 1, zone A, for an arbitrary future date interval.
2. Request 3 desks for engineering (or any positive quantity within capacity).
3. Read the returned allocation ID. Pending proposals do not hold inventory.
4. As an independent approver, approve the ID. Approval atomically rechecks budget and desk conflicts.
5. As an operator, execute the approved allocation. Repeated execution is safe.
6. Cancel as requester or operator and verify inventory is released.

## Architecture
MCP host/client -> FastMCP tools/resources/prompts -> Python domain service -> SQLite inventory, allocation state and audit events. No model API key required. The onboarding prompt guides the client but never authorizes actions.

## v0.2 Streamable HTTP

STDIO remains the default and uses workplace.db. HTTP defaults to workplace-http.db. WORKPLACE_DB overrides either default. If you previously ran HTTP without an explicit path, existing records remain in workplace.db. Review their provenance before migrating any data. Separate filenames prevent accidental sharing but do not restrict filesystem access. For HTTP configure an external OAuth authorization server and a dedicated local database. Never share this database with a demo process whose operator can choose an arbitrary identity. Example values below require replacement with your issuer and its trusted public key.

```sh
export WORKPLACE_ISSUER=https://issuer.example/oauth
export WORKPLACE_RESOURCE=http://127.0.0.1:8000/mcp
export WORKPLACE_PUBLIC_KEY=/absolute/path/to/issuer-public.pem
export WORKPLACE_DB=/absolute/path/to/http.db
uv run --locked python server.py --transport streamable-http
```

Connect to http://127.0.0.1:8000/mcp with a bearer access token. The server binds to loopback and uses stateless Streamable HTTP with JSON responses. Each request authenticates independently. HTTP ignores WORKPLACE_ACTOR and WORKPLACE_ROLE. Missing verification configuration prevents startup.

The resource server accepts RS256 JWT access tokens with typ at+jwt, a pinned RSA public key (2048 bits minimum), exact iss, aud containing WORKPLACE_RESOURCE, integer iat and exp, nonblank sub and client_id, and a space-delimited scope string. The issuer must assign stable, unique subjects and control scope grants. Use short-lived tokens. Rotate the pinned key by replacing the PEM and restarting. Never pass tokens as tool arguments.

| Scope | Access |
| --- | --- |
| workplace:read | Required on every MCP request, including prompts and resources. Allows inventory discovery and own allocation status. |
| allocation:request | Submit a pending proposal. |
| allocation:approve | Approve another subject's proposal and view all statuses. |
| allocation:execute | Activate approved allocations and view all statuses as operator. |
| allocation:cancel | Cancel own requests. Operators with this scope may cancel any request. |

FastMCP advertises the baseline read scope at /.well-known/oauth-protected-resource/mcp. Configure additional grants explicitly with the issuer. Invalid tokens receive HTTP 401, missing baseline scope receives 403, and tool-specific denials return MCP tool errors. Annotations inform clients about side effects. Server checks enforce access.

See [MCP authorization](https://modelcontextprotocol.io/specification/latest/basic/authorization) and [OpenAI Apps SDK authentication](https://developers.openai.com/apps-sdk/build/auth/).

## Discovery and validation

list_offices retains its original summary. get_office_layout accepts an office and optional floor and reports total capacity by floor, zone and amenity. Use search_available_desks for date-specific availability. Office names tolerate case and extra whitespace. Zone and amenity filters ignore case. Unknown offices and floors produce errors. Dates must be YYYY-MM-DD after trimming. Department budget checks fold case and whitespace across existing records without rewriting them.

## Verification and limits

The v0.1 baseline passed 5 tests. Before loopback testing, the v0.2 local run of `uv run --locked pytest -q` passed 15 tests on Python 3.13. Coverage includes domain rules, an SDK client over subprocess STDIO, and Streamable HTTP through the ASGI app with ephemeral RSA keys, metadata discovery, rejection cases and a multi-subject allocation lifecycle. The expanded suite also checks default database isolation and opens an ephemeral loopback port for an authenticated Uvicorn test. This test needs permission to bind 127.0.0.1. With socket access enabled, the full suite passed all 17 tests in 0.88 seconds. No live identity provider, TLS proxy, remote ChatGPT connection or hosted CI run was verified.

This prototype uses synthetic data, fixed pricing and a single SQLite writer. It lacks automated key rotation, revocation checks, an authorization server, department-specific entitlements, approval expiry, a human review UI, request deduplication and HR or finance integrations. Retrying request_allocation can create duplicates. Keep the service local until deployment controls, HTTPS, host and origin checks for the public endpoint, and live OAuth interoperability have been reviewed and tested.
