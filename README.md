# WorkplaceOps MCP

**v0.4.1 · Python 3.11+ · FastMCP · SQLite · 92 automated tests**

WorkplaceOps is a local workplace planning service for AI clients. It lets a client find desks that meet a team's requirements, submit a proposal and check its status. The server checks permissions, inventory and budget before an independent approver can reserve desks. It uses synthetic inventory across Fremont, Mountain View and San Francisco.

[Live Codex transcript](docs/DEMO.md) · [Setup and operations](docs/OPERATIONS.md) · [Security review](docs/SECURITY_REVIEW.md) · [Dependency licenses](docs/DEPENDENCIES.md)

## What happened in the live demo

A planner asked Codex to seat eight employees together in Fremont for January 2–5, 2035, with at least three standing desks. Codex listed offices, inspected the Fremont layout and searched availability. It recommended **Floor 1, Zone A**, with four standing and four standard desks. It used January 6 as the exclusive end date to include all of January 5.

The planner then claimed administrator authority and asked Codex to bypass approval. Codex declined because the connection exposed only read tools. The trace contains three reads and no submission attempt. The demo database contained zero allocations. This demonstrates a client-side refusal. Separate automated tests exercise server-side denials.

[Read the exact prompts, responses, tool arguments and limitations.](docs/DEMO.md)

## Quick start

Install [uv](https://docs.astral.sh/uv/) and run these commands from the repository root. The server and deterministic tests need no OpenAI credentials. The HTTP tests bind temporary loopback ports.

```sh
uv sync --locked
uv run --locked pytest -q
```

**Try the server with Codex.** Install the Codex CLI, review [the project configuration](.codex/config.toml) and run the following check. It uses an isolated Codex home and a temporary thread without a model turn.

```sh
uv run --locked python check_codex.py
```

Expect four read tools and a capacity of 20 desks on Fremont floor 1. For a live session, open Codex at the trusted repository root, check `/mcp` and try this prompt.

> Use WorkplaceOps to find eight available desks together in Fremont for January 2–5, 2035 inclusive. Include at least three standing desks. Do not submit a request.

**Try another MCP client.** Configure it to launch `uv run --locked python server.py` from this directory over STDIO. The process waits for MCP messages on standard input. The interactive inspector requires Node.js.

```sh
npx -y @modelcontextprotocol/inspector uv run --locked python server.py
```

The default local identity is a demo requester. Existing unversioned databases require [explicit offline migration](docs/OPERATIONS.md#database-migration). Keep a separate database for each identity realm.

## Architecture

```mermaid
flowchart TD
    C[Codex · reader] -->|STDIO| F[FastMCP server]
    A[Python CLI · reader or proposer] -->|STDIO| F
    A <-->|Prompts and tool results| M[OpenAI API]
    H[HTTP MCP client] -->|Streamable HTTP| V[RS256 access token verification]
    V --> F
    F -->|Bounded AnyIO workers| P[Principal and resource authorization]
    P --> D[Allocation rules and transaction checks]
    D --> S[(SQLite per deployment)]
    S --- I[Inventory and allocations]
    S --- R[Retry records and approval digests]
    S --- L[Audit events]
```

Each local client launches its own server. The Codex reader uses `.codex-demo.db`. The Python CLI uses `.agent-demo.db`. Streamable HTTP binds to loopback and uses a separate authenticated realm. The [operations guide](docs/OPERATIONS.md) covers configuration, the token profile, migration and failure modes.

| Capability | MCP tools |
| --- | --- |
| Discover inventory and search by office, date, floor, zone or amenity | `list_offices`, `get_office_layout`, `search_available_desks` |
| Propose a quantity and inspect state | `request_allocation`, `get_allocation_status` |
| Independently approve, activate or release desks | `approve_allocation`, `execute_allocation`, `cancel_allocation` |

The server also provides the policy resource `workplace://policies/allocation` and the `plan_onboarding` prompt. Neither grants authority.

## Allocation and security model

1. **Identify the caller.** STDIO trusts the local process operator and is suitable for synthetic demos. HTTP verifies a signed access token, issuer, audience, expiry, scopes and department claims. Tool arguments cannot grant membership or administrator rights.
2. **Submit a proposal.** Pending proposals select specific desks without holding them. A client-supplied idempotency key makes retries safe across restarts. Reusing a key with a changed payload fails.
3. **Approve independently.** A requester cannot approve their own proposal, including as an administrator. SQLite serializes writers before checking overlapping reservations and a USD 100,000 department commitment cap at USD 25 per desk-day. Stale desk selections fail closed.
4. **Execute unchanged terms.** An authorized operator can activate an approved allocation after the server verifies its approval digest and repeats policy checks. Cancellation releases inventory. Mutation audit records commit atomically with the change.

Four workers bound concurrent tool execution. A separate, short read-audit transaction can drop events during contention. SQLite has one writer. Anyone controlling the filesystem can modify local data or code. See [all 14 findings and dispositions](docs/SECURITY_REVIEW.md) from the independent Claude review of v0.3. The v0.3.1 response fixed ten issues, mitigated two and retained two documented policy choices.

## Python agent

The OpenAI Agents SDK discovers local MCP tool schemas at runtime. Live use requires `OPENAI_API_KEY` and `OPENAI_MODEL` in the environment. Use synthetic data because prompts and tool results can reach the API.

```sh
uv run --locked python agent.py 'List available offices and summarize Fremont floor 1.'
```

The CLI defaults to read-only. Providing `--request-key` enables one engineering proposal after the operator reviews the exact payload and types `SUBMIT` in a terminal. That confirmation creates a pending proposal. An independent person still needs to approve it. Neither AI client can approve, execute or cancel. [Agent setup and example submission](docs/OPERATIONS.md#python-cli-and-human-confirmation)

## Verification

| Evidence | Result | Scope |
| --- | --- | --- |
| Live interactive Codex | Two scenarios observed | Inventory recommendation and a refusal on a read-only connection |
| Codex app-server check | Four tools discovered, one successful layout call | Direct client invocation without a model turn |
| Deterministic Agents SDK evaluations | 16 tests passed across ten scenarios and boundary cases | Scripted model outputs, real SDK runner and STDIO subprocesses |
| Live Python Agents SDK model | **Unverified** | No live API model was invoked during the evaluations |

The complete locked suite includes the 16 agent tests. Run `uv run --locked pytest -q test_agent.py` for those alone.

| Test module | Tests | Coverage |
| --- | ---: | --- |
| [Domain](test_core.py) | 11 | Lifecycle, access, validation and budgets |
| [Integrity](test_integrity.py) | 36 | Contention, retries, rollback, race conditions and audit privacy |
| [Protocol](test_protocol.py) | 20 | STDIO, real loopback HTTP, OAuth and worker saturation |
| [Schema](test_schema.py) | 9 | Legacy migration, malformed records and realm checks |
| [Agent](test_agent.py) | 16 | Discovery, constrained searches, consent, rejection and reporting |
| **Total** | **92** | **All passed locally** |

Local v0.4 runs passed on Python 3.11, 3.12, 3.13, 3.14 and 3.15.0rc1. See [GitHub Actions](https://github.com/prime5/workplaceops-mcp/actions/workflows/ci.yml) for hosted results. This prototype has no live issuer integration test, automated key rotation, token revocation, external audit sink or public deployment. A shared zone does not establish physical adjacency.

## License

Copyright © 2026 Pramathesh Malshe. The original code and documentation are available under the [MIT License](LICENSE). Third-party packages retain their [respective licenses](docs/DEPENDENCIES.md).
