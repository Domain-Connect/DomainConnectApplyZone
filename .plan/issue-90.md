# Issue #90: `compliance_mode` (standard-strict vs legacy)

Part of plan #86. Branch `fix/issue-90-compliance-mode`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
Add an optional keyword `compliance_mode` with values `"standard-strict"` and
`"legacy"` (default `"legacy"`; any other value raises `ValueError`) to:
- `DomainConnect(...)` (stored, passed on by `apply_template` to `process_records`);
- `process_records(...)`;
- `get_records_variables(...)`;
- `DomainConnectTemplates.get_variable_names(...)` (passed on to `get_records_variables`).

No behaviour differs between the modes yet: the blocked issues (#66, #70, #74,
#75, #78, #82, #87) add the differences. Test harnesses always pass the mode.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done |
| 2 | Tests: remove `# draft-05 #90` expected-failure markers (failing first) | pending |
| 3 | Tests: remove `compliance_kwargs` detection in harnesses, always pass mode | pending |
| 4 | Implement `compliance_mode` in the four entry points | pending |
| 5 | Full test suite; known failures unchanged (no YAML entries for #90) | pending |
| 6 | Regression check `tools/pr_regression_check/` | pending |
| 7 | CLAUDE.md update | pending |
| 8 | PR ready, CI, merge | pending |

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-90` instead of `/workspaces/wt-issue-90`:
  `/workspaces` is owned by root and not writable for user `vscode`.
- `None` is not a valid mode (issue: "Any other value raises ValueError").
- `known_failures.py` has no entries keyed to #90, so nothing to remove there.

## Open questions
none
