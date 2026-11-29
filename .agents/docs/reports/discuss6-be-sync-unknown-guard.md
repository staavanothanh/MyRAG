# Sync compatibility route: unknown outcome guard

Base: `92bbf85` on `feature/discuss6-be-p0p1`.

## Evidence and contract

A cross-process fixture demonstrated that `POST /api/vault/sync` could observe a persisted `running` job belonging to another process, fail to await it locally, and then start a second sync. The regression test failed before the fix. The compatibility route now returns HTTP 409, `sync_outcome_unknown`, when it observed a running job but cannot obtain its result; it does not itself start another sync. This also applies when a locally awaited job finishes without a result. Authentication and request schema are unchanged. The existing error envelope applies.

The guard is limited: checking a row and invoking synchronous sync are not atomic. A new job may race after the status read. `/sync/start` can still create another job across processes or after a crash. No provider exactly-once guarantee is made. A `running` row after process death is still ambiguous and no durable ownership, fencing, idempotency key or job outcome reconciliation is implemented. Do not infer duplicate requests from missing keys.

## Evidence matrix

| Scenario | Evidence | State |
|---|---|---|
| Another process running when compatibility endpoint checks | spawned-process regression, fake sync | Covered |
| Owner killed, restart, compatibility endpoint | spawned-process crash test, fake sync | Covered |
| Race between checking status and starting either route | no atomic claim/fencing | Not covered / unsafe |
| Durable key and payload hash | no implementation | Not covered |
| Paid provider outcome after crash | no reconciliation protocol | Unknown; no automatic retry by guarded branch |
| All writer routes | not inventoried/serialized by this change | Not covered |
| KM04–05 conflict coverage and lifecycle | unchanged | Not covered |
| KM06 rebuild recovery | unchanged | HOLD; rebuild remains disabled |

Tests use temporary SQLite and fake sync, no real Vault or provider. Production data has not been migrated; no schema change. The new error requires FE coordination before release. Revert the commit to restore prior compatibility behavior, which reintroduces the demonstrated duplicate-work risk; this is not a release recommendation.
