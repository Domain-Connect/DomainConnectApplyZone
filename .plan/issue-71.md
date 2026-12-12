# Issue #71: SRV target "." (service not available) is rejected

Part of plan #86. Branch `fix/issue-71-srv-target-dot`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
§6.2 "Target": in a template the SRV target MUST conform to `dc-pointsto-tmpl` or be the
single label `.` ("service not available", RFC 2782). After variable substitution the
resolved value MUST conform to `domain-name` or be `.`. Today `process_records` raises
`InvalidData: Invalid data for SRV target: .`; `.` must be accepted and emitted as `data: .`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | in progress |
| 2 | Tests: remove `d05_srv_target_dot` from known failures; add cases (target via variable); see them fail | open |
| 3 | Implement in the SRV target check of `process_records` | open |
| 4 | Full test suite (pytest + unittest discover) | open |
| 5 | Regression check `tools/pr_regression_check/` | open |
| 6 | CLAUDE.md update | open |
| 7 | PR ready, CI, merge (`--merge`) | open |

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-71` (`/workspaces` is not writable).
- Scope: SRV target only. SRV protocol/service is #70.

## Open questions
- Compliance modes (see below once raised).
