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
| 1 | Worktree, plan file, draft PR | done (PR #97) |
| 2 | Tests: remove `d05_srv_target_dot` from known failures; add cases (target via variable); see them fail | done: `d05_srv_target_dot`, new `d05_srv_target_dot_variable`, legacy `srv_target_dot`, `srv_target_dot_variable` all failed with `InvalidData` before the fix |
| 3 | Implement in the SRV target check of `process_records` | done (unconditional `.` exception) |
| 4 | Full test suite (pytest + unittest discover) | done: 526 passed, 305 xfailed; unittest OK (305 expected failures) |
| 5 | Regression check `tools/pr_regression_check/` | done: 2704 PRs OK, 0 failed |
| 6 | CLAUDE.md update | done |
| 7 | PR ready, CI, merge (`--merge`) | done: CI green, merged with a merge commit |

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-71` (`/workspaces` is not writable).
- Scope: SRV target only. SRV protocol/service is #70.
- **Compliance modes (decided by the user): both modes (option 1).** Accepting `.` only loosens a
  rejection and can't break a working caller; plan #86 lists #71 with no dependency on #90.
  A legacy YAML case expects acceptance as well.
- A target that resolves to `.` after substitution is accepted too (§6.2: "After variable
  substitution, the resolved value MUST conform to the domain-name syntax ..., or be '.'").
- Legacy cases `srv_target_dot` / `srv_target_dot_variable` sit at the end of
  `legacy/process_records_tests.yaml` with a comment that they are not a legacy difference.

## Open questions
none
