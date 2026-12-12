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
| 2 | Tests: remove `# draft-05 #90` expected-failure markers (failing first) | done (418 failed before impl.) |
| 3 | Tests: remove `compliance_kwargs` detection in harnesses, always pass mode | done |
| 4 | Implement `compliance_mode` in the four entry points | done |
| 5 | Full test suite; known failures unchanged (no YAML entries for #90) | done: 517 passed, 307 xfailed |
| 6 | Regression check `tools/pr_regression_check/` | done: 2704 PRs OK, 0 failed |
| 7 | CLAUDE.md update (+ test/README.md) | done |
| 8 | PR ready, CI, merge (`--merge`) | done: CI green on final commit, merged with a merge commit |

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-90` instead of `/workspaces/wt-issue-90`:
  `/workspaces` is owned by root and not writable for user `vscode`.
- `None` is not a valid mode (issue: "Any other value raises ValueError").
- `known_failures.py` has no entries keyed to #90, so nothing to remove there.
- Implementation: module constants in `DomainConnectImpl.py`:
  `COMPLIANCE_STANDARD_STRICT`, `COMPLIANCE_LEGACY`, `COMPLIANCE_MODES`,
  `DEFAULT_COMPLIANCE_MODE`, and `check_compliance_mode(mode)` (raises
  `ValueError`, returns the mode). `DomainConnect` stores `self.compliance_mode`.
  Validation runs first in each entry point (constructor: before loading the template).
- Pushing uses HTTPS with `gh auth git-credential`: SSH auth to GitHub fails in this environment.

## Open questions
none (CI decision resolved, see below)

## Resolved – CI decision (was: BLOCKED – decision needed)
**Decided by user: option 2, separate workflow PR first.**

**Question:** PR #92 has no CI checks. May it be merged on the strength of the local
results, and should CI be enabled for PRs against the integration branch?

**Context:** `.github/workflows/test_and_publish.yaml` triggers only on `push` and
`pull_request` for `branches: [ master ]` (plus tags and a weekly cron). PRs against
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` therefore get no checks
(`gh pr checks 92`: "no checks reported"). PR #89 had checks only because its run was
triggered while it targeted `master`. This affects every PR of plan #86.
Local results for #92: pytest 517 passed, 307 xfailed; `unittest discover` OK
(307 expected failures); regression check 2704 PRs OK, 0 failed.

**Options:**
1. Merge #92 now on the local results; leave CI as is. Fast; every later plan PR
   also merges without CI (only one local Python version tested).
2. Add the integration branch to the workflow's `pull_request` (and `push`) branches,
   in this PR or a separate small PR first, then wait for green CI and merge.
   Gives CI on 3.7–3.12 for all plan PRs; touches the workflow (outside #90's scope
   if done here).
3. Retarget #92 to `master` temporarily to get a CI run, then back. Hacky; risks
   a wrong merge target.

**Recommendation:** option 2 as a separate one-line PR against the integration
branch (adds `spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` to the
`push`/`pull_request` branch lists), then re-run/push #92 and merge when green.

## CI workflow PR
PR #93 (`chore/ci-integration-branch`) adds the integration branch to the workflow's
`push`/`pull_request` branch lists. CI on #93 was green (tests 3.7–3.12 pass; the
publish jobs are skipped, since they only run for tag pushes). The user merged #93 with a
merge commit (d352109). The integration branch was merged into this branch (no force-push)
so that CI runs on #92.

## Resolved – merge method (was: BLOCKED – decision needed)
**Decided by user: use merge commits (`gh pr merge --merge`) for all plan PRs.**

**Question:** `gh pr merge --squash` is refused:
"Squash merges are not allowed on this repository." How should #92 and later plan PRs be merged?

**Context:** the repository settings allow merge commits only (`allow_squash_merge=false`,
`allow_rebase_merge=false`, `allow_merge_commit=true`). #89 was also merged with a merge
commit (9c8b8f3, two parents). #92 has 8 small commits (plan updates, tests, implementation, docs).

**Options:**
1. Use `gh pr merge --merge` (merge commit) for #93, #92 and every later plan PR. Matches
   #89 and the repo settings. All branch commits, including the plan-file commits, end up
   in the integration branch history.
2. Same as 1, but squash each branch into one commit locally first (`git reset --soft` +
   force-push), then `--merge`. Gives a clean history, but rewrites the pushed PR branch.
3. A repo admin enables squash merges in the settings, and we keep `--squash`.

**Recommendation:** option 1 (it matches how #89 was merged and needs no settings change
or force-push).
