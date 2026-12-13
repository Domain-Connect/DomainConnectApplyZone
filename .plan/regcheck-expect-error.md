# PR regression check: `expect_error` override action

Part of plan #86 (no own issue). Needed first by #78 (`spfRules` validation, PR #100), later by
#72 and #81. Branch `tools/regcheck-expect-error`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
Let an overrides file record that a link is expected to make `apply_template()` raise a given
exception. #78 makes 5 Templates PRs (1289, 1278, 3093, 1086, 3050) raise `InvalidData` under
standard-strict; the user approved recording them as expected `InvalidData` in
`overrides.standard-strict.json`. Today the tool only knows `ignore` and `override_expected`,
and `--add-to-override-result` skips `error` links.

## Settled by the user
- New action `expect_error`, naming the expected exception (e.g. `"exception": "InvalidData"`).
- The link is OK only if `apply_template()` raises exactly that exception. No exception: fail.
  A different exception: fail, and the report says what was expected and what happened.
- New flag (e.g. `--add-to-override-error "<reason>"`) writes such entries for a PR's current
  `error` links. Like the other `--add-to-override-*` flags it requires `--compliance-mode`.
- README updated.
- The 5 #78 entries are NOT added here; #78 writes them after this PR is merged. Only temporary
  or synthetic entries for verification, never committed to the overrides files.

## Scope
Only `tools/pr_regression_check/` (code, README) and CLAUDE.md if it describes the overrides.
No library code.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | in progress |
| 2 | BLOCKED: design questions (JSON shape, matching, subclasses, flag scope, message, tests) | open |
| 3 | Implement per decisions | |
| 4 | README / CLAUDE.md | |
| 5 | Verify with a temporary local entry; both passes green on target | |
| 6 | Merge target if moved, PR ready, CI, merge (`--merge`), remove worktree | |

## Open questions
See step 2.

## Decisions
None yet.

## Notes
- Worktree: `/home/vscode/wt-regcheck-expect-error` (`/workspaces` not writable). Cache symlinked
  from `/workspaces/DomainConnectApplyZone/tools/pr_regression_check/.cache/`.
- The tool has no tests today (nothing under `test/` or `tools/` imports it).
