# WorkplaceOps MCP v0.3.1

A local-first enterprise workspace allocation MCP prototype using synthetic data. Supports office/floor/zone/amenity discovery, date-range availability, dynamic team allocations, independent approval, activation and cancellation. SQLite transactions protect against overlapping approved reservations. All dates use exclusive end semantics.

**Upgrading from v0.2 or v0.3?** Stop the old server and review [database migration](#database-migration) before starting the new version. Keep the existing file untouched until its provenance is known.

## Run
```sh
uv sync --locked
uv run --locked python server.py
# In another terminal, inspect tools, resources and prompts:
npx -y @modelcontextprotocol/inspector uv run --locked python server.py
uv run --locked pytest -q
```
The STDIO server is intended for a trusted local client. Set `WORKPLACE_DB` to an absolute shared database path for multiple demo sessions. Set `WORKPLACE_ACTOR` and `WORKPLACE_ROLE` in the client process configuration. Default identity is `demo-requester` / `requester`. Restart or launch separate trusted sessions as `bob` / `approver` and `ops` / `operator` to approve and activate a request. Set WORKPLACE_DEPARTMENTS to a comma-separated list (default engineering). An empty list grants no departments. Demo roles grant request and owner cancellation (requester), independent approval (approver), execution and cancellation (operator), or all operations across departments (admin). Anyone controlling the process can choose these values. Use synthetic data only.

Example demo session

```sh
WORKPLACE_ACTOR=bob WORKPLACE_ROLE=approver WORKPLACE_DEPARTMENTS=engineering,sales uv run --locked python server.py
```

## Demo
1. List offices and search Fremont, floor 1, zone A, for an arbitrary future date interval.
2. Request 3 desks for engineering with a fresh UUID as idempotency_key.
3. Read the returned allocation ID. Pending proposals do not hold inventory.
4. As an independent approver, approve the ID. Approval atomically rechecks budget and desk conflicts.
5. As an operator, execute the approved allocation. Repeated execution is safe.
6. Cancel as requester or operator and verify inventory is released.

## Architecture
MCP host/client -> FastMCP tools/resources/prompts -> Python domain service -> SQLite inventory, allocation state and audit events. No model API key required. The onboarding prompt guides the client but never authorizes actions.

## Streamable HTTP

STDIO remains the default and uses workplace.db. HTTP defaults to workplace-http.db. WORKPLACE_DB overrides either default. If you previously ran HTTP without an explicit path, existing records remain in workplace.db. Review their provenance before migrating any data. Separate filenames prevent accidental sharing but do not restrict filesystem access. For HTTP configure an external OAuth authorization server and a dedicated local database. Never share this database with a demo process whose operator can choose an arbitrary identity. Example values below require replacement with your issuer and its trusted public key.

```sh
export WORKPLACE_ISSUER=https://issuer.example/oauth
export WORKPLACE_RESOURCE=http://127.0.0.1:8000/mcp
export WORKPLACE_PUBLIC_KEY=/absolute/path/to/issuer-public.pem
export WORKPLACE_DB=/absolute/path/to/http.db
uv run --locked python server.py --transport streamable-http
```

Connect to http://127.0.0.1:8000/mcp with a bearer access token. The server binds to loopback and uses stateless Streamable HTTP with JSON responses. Each request authenticates independently. HTTP ignores WORKPLACE_ACTOR, WORKPLACE_ROLE and WORKPLACE_DEPARTMENTS. Missing verification configuration prevents startup.

### Token profile

- Pin an RSA public key of at least 2048 bits. Only RS256 signatures and case-insensitive `at+jwt` or `application/at+jwt` types are accepted. Rotate by replacing the PEM and restarting. Never pass a token as a tool argument.
- Configure the exact canonical HTTPS issuer used in the signed `iss` claim and in discovery. A bare origin must include the trailing slash. Startup rejects SDK URL normalization differences. An issuer that emits a bare origin without the slash is incompatible with this profile.
- Require only the configured resource in `aud`, either a string or a one-element array. Reject additional audiences. Require integer `iat` and `exp`, enforce optional integer `nbf`, and allow zero seconds of clock skew. Keep clocks synchronized. Set `WORKPLACE_MAX_TOKEN_SECONDS` to 1–86400 (default 3600) to cap `exp - iat`.
- Encoded tokens are limited to 16,384 characters. Printable `sub` and `client_id` are each limited to 128 characters, the space-delimited scope string to 1,024 and department claims to 16 entries. The issuer must control grants and assign stable opaque subjects.

### Department policy

Configure the issuer to supply a signed `departments` array of nonblank department names and an optional boolean `workplace_admin` claim. For example, a standard approver has `{"departments":["Engineering"],"workplace_admin":false}` alongside the required claims and appropriate scopes. The issuer must prevent users from editing these attributes. Malformed claims invalidate the token. Missing membership grants no department access. Inventory remains organization-wide.

The trusted registry in `principal.py` contains `engineering`, `field ops` and `sales`. JWT claims, demo configuration, allocation requests, prompts and legacy checks accept only registered identifiers using ASCII letters and spaces (1–64 characters). Case and repeated spaces normalize to one budget key. Unknown names, controls and non-ASCII forms fail even for admins. Review existing records before changing the registry. The request argument selects a target only. All subsequent checks use the stored department, including for owners. A signed `workplace_admin: true` grants cross-department visibility and removes the ownership limit on cancellation. Admins still need the operation scopes and cannot approve their own proposals. Membership changes take effect when a new token is presented. Use opaque stable subjects, one per person, across clients.

| Scope | Access within authorized departments |
| --- | --- |
| workplace:read | Required on every MCP request, including prompts and resources. Allows inventory discovery and own allocation status. |
| allocation:request | Submit a pending proposal. |
| allocation:approve | Approve another subject's proposal and view all statuses. |
| allocation:execute | Activate approved allocations and view all statuses as operator. |
| allocation:cancel | Cancel own requests. Operators and admins with this scope may cancel other requests. |

FastMCP advertises the baseline read scope at /.well-known/oauth-protected-resource/mcp. Configure additional grants explicitly with the issuer. Invalid tokens receive HTTP 401, missing baseline scope receives 403, and tool-specific denials return MCP tool errors. Annotations inform clients about side effects. Server checks enforce access.

See [MCP authorization](https://modelcontextprotocol.io/specification/latest/basic/authorization) and [OpenAI Apps SDK authentication](https://developers.openai.com/apps-sdk/build/auth/).

## Discovery and validation

list_offices retains its original summary. get_office_layout accepts an office and optional floor and reports total capacity by floor, zone and amenity. Use search_available_desks for date-specific availability. Office names tolerate case and extra whitespace. Zone and amenity filters ignore case. Unknown offices and floors produce errors. Dates must be YYYY-MM-DD after trimming. Department budget checks fold case and whitespace across existing records without rewriting them.

## Retry and transaction contract

For each new proposal, generate a unique opaque `idempotency_key` and persist it on the client before sending. Acceptable characters are ASCII letters, digits, period, underscore, colon and hyphen, with length 1–128. Example tool arguments

```json
{"department":"engineering","office":"Fremont","start":"2035-01-01","end":"2035-01-03","count":3,"idempotency_key":"9c611cd4-e2df-4ad9-a7a1-b48d9416edb7"}
```

The optional key preserves v0.2 compatibility. Omission creates a new proposal on every call. The request annotation therefore remains non-idempotent. SQLite stores a SHA-256 key digest scoped by database realm, identity source, subject and operation, plus a normalized payload fingerprint and the original successful response. Reuse with changed arguments fails. Retries recheck authorization and return the original pending response even after approval. Read current state with get_allocation_status. Failed attempts consume no key. Records persist without expiry.

BEGIN IMMEDIATE serializes independent writers before checking retries, inventory or department spending. Pending proposals can overlap. Approval rechecks desk conflicts and the USD 100,000 department cap across approved and active commitments before changing state. This favors correctness over throughput.

### Approval and execution

New proposals, approval and initial execution require a start on or after the current UTC date. The exclusive end must follow the start. An authorized retry of a previously successful keyed request can still replay its original response. Historical commitments continue to count toward the lifetime cap until cancelled.

Proposals identify specific desks at submission. If a selected desk becomes unavailable, approval fails even if similar desks remain free. Automatic replacement could change the reviewed arrangement. Search again and submit a new proposal with a fresh key.

The requester can never approve. Approval records a digest over the proposal ID, department, requester, dates, cost, independent approver and ordered desk inventory including locations and amenities. Execution accepts only an ID. An authorized requester or approver with execution scope can activate unchanged terms. Execution verifies the digest, date, price, independent approval, department access, inventory and budget in one transaction. This check assumes trusted storage. A database administrator could rewrite both the digest and the data.

### Availability and MCP contracts

Each server admits four concurrent tool calls. Async handlers offload complete operations to bounded AnyIO workers. Connections open, transact and close on the same worker. Excess calls return a busy tool error immediately. SQLite waits up to 750 ms per lock acquisition. These limits do not impose an end-to-end deadline. Retry transient failures with the same proposal key.

Inventory and status tools use deferred, query-only transactions. Their read-only annotations describe workplace data and exclude operational audit writes. Requests add pending proposals. Approval and execution advance state without removing inventory records or replacing approved terms. Cancellation is marked destructive because it releases a commitment. Repeat transitions to the same state are idempotent.

HTTP enforces `workplace:read` for the static policy resource and onboarding prompt. STDIO assumes a trusted local session. Both return guidance with no allocation data, require no department membership and generate no domain audit rows. Prompt arguments are MCP strings. Supply a registered department, exact seeded office name, valid ISO dates and a decimal count from 1 to 40 without signs, padding or fractional notation. Neither prompt text nor annotations grant authority.

## Database migration

Fresh databases initialize at SQLite `user_version=1`. An existing unversioned schema requires an explicit offline migration. Unsupported versions and inconsistent schema or realm markers fail closed. Run the following only against a reviewed copy.

1. Stop all processes using the file. Make a consistent SQLite backup, including any outstanding WAL data. Restrict access to the file and backups.
2. Verify the original deployment, requester and approver identities, department assignments, committed dates, desk mappings and costs. Legacy data alone cannot prove identity. Never promote demo records to OAuth by matching subject names. Start fresh if provenance is uncertain.
3. Choose exactly one command. OAuth migration uses the HTTP environment above including the real issuer and verification key. A previously bound realm cannot be changed.

```sh
uv run --locked python migrate.py /absolute/path/to/reviewed-demo.db --realm demo --reviewed
# Or, for data originally authenticated by the configured issuer
uv run --locked python migrate.py /absolute/path/to/reviewed-http.db --realm oauth --reviewed
```

4. Check the result, then set `WORKPLACE_DB` to the upgraded copy. On failure, reconcile the original records with a trusted owner and retry on a fresh copy. Never delete obligations just to pass validation.

Migration validates known table layouts, all department identifiers and committed inventory, costs, approval independence, overlaps and budget totals. It records existing approved terms, removes denied targets from structured audit rows and applies read retention. Invalid data rolls back the migration. The legacy `audit` table remains historical. Restrict older backups because they may still contain target hashes.

**Older binaries cannot be trusted to enforce newer database policies.** Allocation triggers reject ordinary writes by clients lacking the version function. Older code can still read files or modify other tables. Anyone with filesystem control can remove the triggers. Isolate files and restrict which binaries may access them.

## Audit and retention

Structured `audit_events` include a correlation UUID, UTC time, subject, identity source, operation, authorization decision, outcome and applicable department and resource ID. Denials omit both target fields. Tokens, payloads and retry keys are excluded.

```sql
SELECT at, correlation_id, actor, source, operation, department, resource_id, decision, outcome
FROM audit_events ORDER BY rowid DESC LIMIT 20;
```

Mutation success and audit commit together. A savepoint rolls back failed business writes before recording the failure. Failed audit writes abort mutations. Read audits run after closing the read transaction with a separate 25 ms lock wait. Busy or locked storage can drop a read event, including a denied read. Only the latest 1,000 events per read operation are retained across subjects. This bounds row count without guaranteeing a time window or shrinking the SQLite file. Mutation events and retry records have no expiry. Backups, legacy logs and external retention need separate controls.

Authentication failures, schema or admission rejections before domain entry, prompts, resources and unavailable databases are outside this trail. Local audit rows are mutable by database administrators.

## Security review dispositions

| Claude finding | Disposition | Evidence or residual risk |
| --- | --- | --- |
| P2-1 event loop blocking | Fixed | Real loopback tests serve a policy read while four workers wait on a writer. Excess work fails fast. |
| P3-1 malformed legacy departments | Fixed | Invalid departments abort migration without discarding commitments. |
| P3-2 old binaries and schema | Mitigated | Version checks and allocation triggers stop ordinary old writes. OS isolation remains necessary. |
| P3-3 silent realm adoption | Fixed | Explicit offline migration and realm matching are required. Operators must verify provenance. |
| P3-4 read contention and growth | Mitigated | Deferred reads, short separate audit waits and per-operation retention bound storage. Read events can be lost. |
| P3-5 execution by requester or approver | Accepted | Independent approval is mandatory. Activation verifies approved terms and current policy without an edit path. |
| P3-6 historical proposals | Fixed | UTC date checks at submission, approval and initial execution. |
| P3-7 department aliases | Fixed | A shared ASCII registry rejects ambiguous and unknown identifiers. |
| P3-8 token hardening | Fixed | Lifetime and size limits, one audience, both access-token type forms and negative tests. |
| P3-9 issuer mismatch | Fixed | Noncanonical issuer configuration fails startup. |
| P3-10 denied targets | Fixed | New denials omit targets and migration clears existing structured denial targets. |
| P3-11 optional principals | Fixed | Inventory and allocation operations require explicit principals. |
| P3-12 fixed desk selection | Accepted | Stale selections fail closed to preserve reviewed inventory. |
| P3-13 MCP contracts | Fixed | Updated annotations, strict prompt fields and documented guidance access and audit boundaries. |

## Verification and limits

Run `uv lock --check`, `uv run --locked pytest -q` and `git diff --check`. Tests use temporary SQLite files, ephemeral RSA keys, STDIO subprocesses, ASGI and real loopback HTTP. The latter requires permission to bind 127.0.0.1. CI targets Python 3.11–3.15. The independently rerun v0.3 baseline passed 32 tests in 1.96 seconds on Python 3.13.15.

| Local interpreter | v0.3.1 locked suite |
| --- | --- |
| 3.11.16 | 76 passed in 4.49 s |
| 3.12.14 | 76 passed in 4.62 s |
| 3.13.15 | 76 passed in 3.48 s |
| 3.14.7 | 76 passed in 4.93 s |
| 3.15.0rc1 | 76 passed in 4.88 s |

The available 3.15 runtime was a release candidate. The stable 3.15 build remains unverified. A separate local check ran the v0.2 allocation code from commit `63fcf40` on a temporary upgraded file. The old writer failed the version trigger and the proposal remained pending.

This local prototype uses synthetic data and one SQLite writer. Live issuer integration, TLS deployment, automated key rotation, revocation, external audit export and remote ChatGPT access remain outside this milestone. Hosted CI has not been verified.
