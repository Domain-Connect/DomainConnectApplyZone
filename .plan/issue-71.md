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
| 2 | Tests: remove `d05_srv_target_dot` from known failures; add cases (target via variable); see them fail | standard-strict part done: `d05_srv_target_dot` and new `d05_srv_target_dot_variable` fail with `InvalidData` as expected. Legacy test pending the decision below |
| 3 | Implement in the SRV target check of `process_records` | open |
| 4 | Full test suite (pytest + unittest discover) | open |
| 5 | Regression check `tools/pr_regression_check/` | open |
| 6 | CLAUDE.md update | open |
| 7 | PR ready, CI, merge (`--merge`) | open |

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-71` (`/workspaces` is not writable).
- Scope: SRV target only. SRV protocol/service is #70.

## Open questions
- Compliance modes: see BLOCKED below.

## BLOCKED – decision needed
**Question:** Does accepting SRV target `.` apply in both compliance modes, or only under
`standard-strict`?

**Context:** The #90 rule is: new checks that today's behaviour does not contradict apply in both
modes; changes to existing outcomes apply only under `standard-strict`. Accepting `.` is neither
a new check nor a tightening: it turns an existing outcome (`InvalidData`) into a success, i.e.
it is a relaxation. Plan #86 lists #71 with no dependency on #90 and explains the #90 dependents
as fixes that "change outcomes that existing users rely on". Nobody can rely on `.` being
rejected in a useful way, but literally it is a change of an existing outcome. The legacy YAML
set has no case with SRV target `.`, so either option keeps it green.

**Options:**
1. **Both modes** (consistent with plan #86, no #90 dependency). Legacy callers also get `.`
   accepted. I add a legacy YAML case expecting acceptance. Code: one unconditional change in
   the SRV target check.
2. **`standard-strict` only.** Legacy keeps raising `InvalidData`. I add a legacy YAML case
   expecting `InvalidData` and gate the check on `compliance_mode`. That makes #71 depend on
   #90 (already merged, so no ordering problem) and the plan graph should be updated.

**Recommendation:** Option 1. The change is a pure relaxation that fixes a spec-conformance bug
(RFC 2782 "service decidedly not available") and cannot break a working caller; plan #86
already treats #71 as independent of #90.
