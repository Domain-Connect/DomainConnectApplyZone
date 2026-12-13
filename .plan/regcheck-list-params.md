# PR regression check: list-valued params in override keys

Part of plan #86 (no own issue). Small tools-only fix. Branch `tools/regcheck-list-params`,
based on and targeting `spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` (5bdf5d8).

## Goal
Override entries are matched by PR/providerId/serviceId/host *and* params. The params of an
editor link are `{key: [value, ...]}`; the tool collapses every list to its first element
before keying, so two links of one PR whose list values differ only after the first element
share one override key, and one link's override wrongly applies to the other.

## Scope
Only `tools/pr_regression_check/` (code, tests, README; overrides files only as the user
decides). No library code.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done: PR #106 (draft) |
| 2 | Findings: where params are keyed, affected actions and entries | done, see Findings |
| 3 | Failing unit tests reproducing the collision (all three actions) | done: `ListValuedParamsKeyTests`, 6 sub-tests fail as expected |
| 4 | BLOCKED: migration of existing truncated entries, key format | done: all recommendations accepted |
| 5 | Implement per decision; README | done |
| 6 | Both regression passes green; unit tests green | done: 2725 PRs OK in both passes; 3050/3093 links `expected_error` (the old truncated entries would now fail); 3573/3433 unchanged |
| 7 | Merge target if moved, PR ready, CI, merge (`--merge`), remove worktree | done: target unchanged at 5bdf5d8, no merge needed |

## Findings
- `normalize_params()` (check_pr_regressions.py) maps `{key: [v0, v1, ...]}` to `{key: v0}`
  (empty list to `""`). It is used for three things:
  1. the params passed to `apply_template()` in `replay_payload()`;
  2. the lookup key in `check_pr()` -> `find_override()` (via `params_key()`, a sorted JSON
     dump);
  3. the stored `params` and the overwrite key in `add_override_entries()`.
- (2) and (3) are shared by all three actions (`ignore`, `override_expected`,
  `expect_error`), so the bug affects all of them, not only `expect_error`.
- In the cache (all merged Templates PRs), the only list param with more than one element is
  `group` (1269 links); no other key and no empty lists. 87 PR/provider/service/host groups
  already contain links that differ only after the first `group` element (e.g. PR 1999,
  1930, 1907), i.e. would collide today. None of them has an override entry.
- Existing override entries whose link has a multi-element list (stored truncated):
  - `overrides.standard-strict.json` 3050 `infigo.net`/`storefront-email` hosts `demo` and
    `""`: stored `"group": "dkim1"`, link has `["dkim1", "dkim2", "dkim3", "dkimkey1",
    "dkimkey2", "spf", "mailfrom"]`.
  - `overrides.standard-strict.json` 3093 `inbox.sarl`/`email-authentication` host `""`:
    stored `"group": "spf"`, link has `["spf", "dmarc", "tlsrpt", "mtasts"]`.
- Not affected (every list param of the matched link has exactly one element, so the stored
  form is already exact): 3573 and 3433 (`"group": "1000"` is the whole list `["1000"]`),
  1289, 1278, 1086, and 840 (both files). `overrides.legacy.json` is not affected.
- Side note, not a key problem: `replay_payload()` also passes only the first `group` element
  to `apply_template()`. `group` is the editor's group selection, not a template variable
  (group selection reaches `apply_template()` via the token's `group_ids`), so the replayed
  result does not depend on it.

## Open questions
None.

## Decisions
The user accepted all recommendations:
- Q1 (a): a one-element list is stored and keyed as its single value, an empty list as `""`,
  and a list of more than one element in full.
- Q2: exact list order (no sorting).
- Q3: the replay is unchanged (`apply_template()` still gets the first element), out of scope.
- Q4 (A): one-off rewrite of the 3 truncated entries in `overrides.standard-strict.json`
  (3050 hosts `demo` and `""`, 3093 host `""`): only `params.group` is set to the link's full
  list. Nothing else changes.

## Implementation
- New `override_params()` is used for the lookup in `check_pr()` and for storing and
  overwriting in `add_override_entries()`. `normalize_params()` is still used for the replay.
- Tests: `ListValuedParamsKeyTests` (collision, all three actions; stored form; list order).
  The order test first failed on its own fixture (no `dc_apply_result`, so both links were
  `skipped`); I fixed the fixture, not the expectation.
- README: the Overrides section now explains how list params are stored and matched.
