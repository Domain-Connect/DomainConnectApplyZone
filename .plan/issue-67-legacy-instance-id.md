# #67 follow-up: legacy group re-apply keeps the instance id (plan #86)

## Goal
User decision (2026-12-13): a group re-apply (multi-aware, not multiInstance,
non-empty effective group ids) under `compliance_mode="legacy"` also keeps the
existing instance id, as `standard-strict` does since PR #108 (#67 Q4 a). Today
legacy writes the caller's `unique_id` (or a new uuid) into the new `_dc`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree from b0e4711, plan file, draft PR | in progress |
| 2 | Failing tests (legacy YAML) | open |
| 3 | Implement in the legacy re-apply branch of `process_records` | open |
| 4 | CLAUDE.md, full test run, regression check (both passes) | open |
| 5 | PR ready, CI, merge | open |

## Questions

## Decisions
- Legacy is not bug-preserving (user rule).
- Keep away from the SPFM code paths (`process_spfm_record`, `_spf_*`), #76 is pending.
