# Issue #75: identical records (multi-aware)

Part of plan #86. Branch `fix/issue-75-identical-records`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
Implement draft-05 §10.4.1.3 (identical records) and the shared-record part of
§10.5 under `compliance_mode="standard-strict"`, building on #87 (decision D5):
- A resolved template record that is byte-identical (owner name, type, RDATA;
  TTL ignored) to an existing zone record is not a conflict. The existing record
  is kept and the new one is not added.
- Multi-aware: the shared record stays **one** record; the new instance's
  ownership entry is appended to its `_dc2`. The previous owner is not removed.
- A shared record is deleted only when its last `_dc2` entry is removed.
- A pre-existing record without owner that becomes shared keeps a marker so it
  survives removal of its last template owner (D5 / #87).
- `legacy` keeps today's behaviour; `test/test_definitions/legacy/` must pass.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | in progress |
| 2 | Baseline: full suite 566 passed / 279 xfailed (at ae26d96) | done |
| 3 | Analyse #75 tests and current code; collect open questions | in progress |
| 4 | Implement (standard-strict only) | open |
| 5 | Remove #75 entries from `known_failures.py`; full suite | open |
| 6 | Regression check `tools/pr_regression_check/` | open |
| 7 | Docs: CLAUDE.md conflict rules, module docstring | open |
| 8 | PR ready, CI, merge (`--merge`) | open |

## Open questions
(see below once analysed)

## Decisions / notes
- #87 Q1 (user): a record whose owners change but whose DNS data stays the same
  appears only in `final_records`, in neither `new_records` nor `deleted_records`.
