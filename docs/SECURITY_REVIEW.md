# Security review and remediation

Claude independently reviewed v0.3, reran the 32-test baseline and exercised the server with temporary databases and signing keys. The review reported one P2 availability finding, thirteen P3 findings or design questions, and no P0 or P1 findings. These are the reviewer's severity labels. This was an AI-assisted review of the local prototype. It provides no external certification or assurance about deployments.

The maintainer checked the findings against the implementation and added regression tests in v0.3.1. The disposition counts are **10 fixed, 2 mitigated and 2 accepted**. The review predates the v0.4 AI clients. The agent evaluations and live Codex transcript are separate evidence.

## Main availability finding

An external SQLite writer holding a lock for three seconds delayed an unrelated static policy read by approximately 2.79 seconds in the reviewer's reproduction. The synchronous FastMCP handlers waited on the event loop and even inventory reads acquired a write lock.

The fix runs complete database operations on up to four AnyIO workers. A real HTTP test holds an external write lock, fills all four workers and reads the policy through a fifth client before the waiting writes finish. It also checks immediate overload rejection, bounded lock waits, absence of partial writes and recovery after release. Total request duration remains unbounded by these admission and lock limits.

## Dispositions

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

## Regression evidence

- [Protocol tests](../test_protocol.py) cover HTTP contention, worker saturation, JWT validation, realm isolation, MCP annotations and prompt fields.
- [Migration tests](../test_schema.py) cover invalid departments, overlapping obligations, unknown versions, schema validation and explicit migration.
- [Integrity tests](../test_integrity.py) cover competing approvals and cancellations, retries, authorization, stale proposals, audit privacy and immutable execution.
- The v0.3.1 checkpoint passed 76 tests. A separate check against the actual v0.2 writer from commit [`95664ca`](https://github.com/prime5/workplaceops-mcp/commit/95664ca735aea0787ba8bb4fb42bef9e123c3df9) failed the allocation version trigger and left the proposal pending. Prevent older processes from opening upgraded files because other tables and reads remain accessible to filesystem users.

## Residual risks

A local operator can change STDIO identity configuration, edit the database or remove triggers. Read audits can be dropped under contention. Mutation audits and retry records grow without automatic expiry. HTTP uses pinned issuer keys and has no automatic rotation or revocation. No live issuer, public HTTPS deployment or external audit service was tested. See the [operations guide](OPERATIONS.md) for the token profile, data migration and retention rules.
