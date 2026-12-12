# PR regression check: add a `compliance_mode="standard-strict"` pass

Part of plan #86 (no own issue). Branch `tools/regcheck-standard-strict`, based on and
targeting `spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
`tools/pr_regression_check/check_pr_regressions.py` replays the online-editor test links
recorded in merged Domain-Connect/Templates PRs through `apply_template()` with the default
`compliance_mode="legacy"`. It should also run a `compliance_mode="standard-strict"` pass so
that draft-05 changes (#87 `_dc2`, later #75, #78, #74, ...) are exercised against real
templates.

The recorded expected results come from the online editor (legacy behaviour), so a strict pass
will show intended differences. How to treat them is the user's decision.

## Scope
Only `tools/pr_regression_check/` (code, README, overrides) and docs that mention the tool
(CLAUDE.md). No library code (another agent works on #75 in `DomainConnectImpl.py`).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | in progress |
| 2 | Experiment: local strict pass, count and group differences by cause | open |
| 3 | BLOCKED: design decisions (treatment of differences, default/flag, output, exit code) | open |
| 4 | Implement per decisions | open |
| 5 | README / CLAUDE.md | open |
| 6 | PR ready, CI, merge (`--merge`) | open |

## Open questions
- How strict differences are treated (compare DNS data only / ignore `_dc`/`_dc2` / info-only /
  per-mode overrides / ...).
- Strict pass by default or behind a flag.
- Output format (console + report.json).
- Whether a strict failure fails the run (exit code).

## Decisions
(none yet)

## Notes
- Worktree: `/home/vscode/wt-regcheck-strict` (`/workspaces` not writable). Cache copied from
  `/workspaces/DomainConnectApplyZone/tools/pr_regression_check/.cache/`.
