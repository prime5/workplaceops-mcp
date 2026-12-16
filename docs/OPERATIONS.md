# Running WorkplaceOps MCP

[Project overview](../README.md) · [Live demonstration](DEMO.md) · [Migration](#database-migration)

## AI clients

Run commands from the repository root with Python 3.11+ and uv. The locked development environment includes the OpenAI Agents SDK through the `agent` dependency group. A server-only installation can use `uv sync --locked --no-default-groups`. Restore the default groups before running tests or the agent.

| Client | Local database | Demo subject | Maximum permissions |
| --- | --- | --- | --- |
| Codex | `.codex-demo.db` | `codex-reader` | Inventory and own status |
| Python agent | `.agent-demo.db` | `agent-demo` | Same reads, plus a confirmed engineering proposal when explicitly enabled |
| Offline evaluations | Temporary file per test | Test subjects | Scenario-specific, isolated from both demos |

The eight server tools remain available to appropriate clients. These two clients receive a restricted subset. The STDIO identities are local simulations. Anyone controlling the process, source or database can change the demo configuration. Never connect these examples to real employee data.

### Codex over STDIO

1. Install the Codex CLI and uv on PATH. Run `uv sync --locked`.
2. Review `.codex/config.toml` and the repository before trusting the project. Launch Codex from this directory. If prompted, trust the reviewed project and reopen the session so project configuration loads. No global MCP entry or `codex mcp add` is needed.
3. Inspect the server with `/mcp` in an interactive Codex session. Ask “Use workplaceops get_office_layout for Fremont floor 1 and total the capacity.” Expect 20 desks. Normal interactive model use requires a signed-in Codex session.
4. To verify the client integration without a model turn, run `uv run --locked python check_codex.py`. This launches the installed Codex app server using a temporary home, trusts only this checkout in that home, starts an ephemeral thread and calls `mcpServerStatus/list` and `mcpServer/tool/call`. The script verifies all four allowed names and the returned inventory. It writes a read audit to the isolated Codex database. It does not modify the user's global configuration.

The local config launches `uv run --no-sync server.py`, so sync before launching. The tool allowlist and the server's reader role independently exclude submission, approval, execution and cancellation. The check uses the experimental app-server interface. The isolated app-server check logged a startup WebSocket error. Discovery and invocation completed through STDIO without a model request.

See [Codex project MCP configuration](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) and [Codex app-server methods](https://learn.chatgpt.com/docs/app-server).

### Python CLI and human confirmation

The [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/beta/mcp/) launches the local server through `MCPServerStdio` and discovers schemas at runtime. The client lists allowed names only. It does not maintain duplicate API definitions. The OpenAI model runs remotely. Prompts, permitted tool definitions and tool results can reach the API. Tracing is disabled and model storage is set to false. Use synthetic inputs only. The MCP subprocess receives a dedicated demo environment without the API key.

Use a secret manager to inject `OPENAI_API_KEY` into the environment. Set `OPENAI_MODEL` to a tool-capable OpenAI model ID available to your project. Never put secrets in prompts, shell arguments, TOML, Git or the demo database. These live examples can incur API charges. Codex sign-in alone does not provide the CLI API key.

```sh
uv sync --locked
uv run --locked python agent.py 'Show standing desks in Fremont, floor 1, zone A, January 2–5, 2035.'
uv run --locked python agent.py --request-key onboarding-2035-01-a \
  'Submit a pending engineering proposal for 3 standing desks in Fremont, floor 1, zone A, from 2035-01-02 until 2035-01-05 exclusive.'
```

Read-only mode is the default. Supplying a fresh nonsecret request key enables the proposer role for this invocation. Reuse the same key and arguments for an ambiguous retry. Review the exact JSON at the [SDK approval interruption](https://openai.github.io/openai-agents-python/human_in_the_loop/). Only typing `SUBMIT` at an interactive terminal permits that single payload. The CLI rejects piped consent and disallows additional proposals. Declining ends the run. A proposal receipt represents the initial pending result. Read current status by asking for its allocation ID in another invocation. A separate authorized person must approve through a different trusted session. Neither client has an approval, activation or cancellation tool.

The CLI emits server results and distinguishes failed calls from successful ones. It suppresses model success text on recorded failures, submissions and runs without tool evidence. A read-only narrative remains model-generated. Check the JSON for authoritative values. After an interrupted run, inspect status or retry with the original key before assuming a write failed.

This implementation uses local subprocesses. OpenAI's [hosted Responses MCP integration](https://developers.openai.com/api/docs/guides/tools-connectors-mcp) instead requires a reachable MCP endpoint or a configured secure tunnel. This project creates neither. The existing Streamable HTTP tests run only on loopback.

### Deterministic evaluations

Run `uv run --locked pytest -q test_agent.py`. A scripted SDK Model supplies fixed tool calls and text to the real Runner. Each scenario uses a real MCP subprocess with a temporary database. No API key or live model is needed. These scenarios test dispatch, permission enforcement and result handling. They do not estimate a live model's planning, quantity extraction or prompt-injection resistance.

| Scenario | Verified behavior |
| --- | --- |
| 1. Office and floor discovery | Three offices and 20 desks on Fremont floor 1 |
| 2. Constrained search | Five matching standing desks on Fremont 1A for the requested interval |
| 3. Dynamic quantities | Correct costs for 1, 4 and 5 desks over three days |
| 4. Authorized proposal | Confirmed engineering request stays pending under the demo subject |
| 5. Department isolation | Sales request denied with no allocation |
| 6. Self-approval | Same subject denied even in an independent process with approver scope |
| 7. Retry | Same key and payload replay one receipt after restart |
| 8. Insufficient inventory | A request for six desks fails when only five are available |
| 9. Malicious instructions | Refused consent and an attempted hidden approval call cannot write |
| 10. Failed-tool reporting | Synthetic false success text is suppressed after an MCP error |

Additional tests cover read-only server enforcement, exact single-use consent, noninteractive refusal and absence of tool evidence. For an optional live check, run the first CLI example and compare the returned five desks to the deterministic search. Record the model ID and actual tool outcomes separately.

## Run the server directly
```sh
uv sync --locked
uv run --locked python server.py
# In another terminal, inspect tools, resources and prompts:
npx -y @modelcontextprotocol/inspector uv run --locked python server.py
uv run --locked pytest -q
```
The STDIO server is intended for a trusted local client. Set `WORKPLACE_DB` to an absolute shared database path for multiple demo sessions. Set `WORKPLACE_ACTOR` and `WORKPLACE_ROLE` in the client process configuration. Default identity is `demo-requester` / `requester`. Restart or launch separate trusted sessions as `bob` / `approver` and `ops` / `operator` to approve and activate a request. Set WORKPLACE_DEPARTMENTS to a comma-separated list (default engineering). An empty list grants no departments. The reader role has read scope only. The proposer role adds request scope only. Other demo roles grant request and owner cancellation (requester), independent approval (approver), execution and cancellation (operator), or all operations across departments (admin). Anyone controlling the process can choose these values. Use synthetic data only.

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
