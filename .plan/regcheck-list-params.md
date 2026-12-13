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
| 4 | BLOCKED: migration of existing truncated entries, key format | waiting for the user |
| 5 | Implement per decision; README | pending |
| 6 | Both regression passes green; unit tests green | pending |
| 7 | Merge target if moved, PR ready, CI, merge (`--merge`), remove worktree | pending |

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
See BLOCKED below.

## BLOCKED – decision needed

**Q1. Stored/key form of params.** Options:
- (a) Collapse single-element lists to the scalar (as today), keep multi-element lists as the
  full list, e.g. `"group": ["dkim1", "dkim2", ...]`; empty list stays `""`.
  Every existing entry whose lists are single-element keeps its exact form.
- (b) Store the editor's raw params (every value a list). Every existing entry would need
  rewriting.

Recommendation: (a). Only the override key and the stored `params` change; the params passed
to `apply_template()` stay as today (first element; see Q3).

**Q2. List order.** Compare multi-element lists in the order the link has them (exact), or
order-insensitive (sorted)? Recommendation: exact order. The stored entry then is exactly
the link's list.

**Q3. Replay.** `replay_payload()` also passes only the first `group` element to
`apply_template()`. It does not affect results (`group` is no template variable in any cached
link; `group_ids` carries the selection and equals the `group` list in all 1269 links).
Recommendation: leave the replay unchanged, out of scope.

**Q4. Migration of the 3 truncated entries** (all in `overrides.standard-strict.json`:
3050 `infigo.net`/`storefront-email` hosts `demo` and `""`, and 3093
`inbox.sarl`/`email-authentication` host `""`). Without migration, the fix makes these 3
links fail the strict pass. 3573 and 3433 (#66) are not affected: their `group` list has
one element, so their stored form is already exact. Options:
- (A) One-off rewrite: in those 3 entries, replace `params.group` by the link's full list.
  No entry added or removed; `action`, `reason`, `exception`, `message` unchanged. Done in
  this PR, verified by both passes.
- (B) Re-record with `--add-to-override-error` for PRs 3050 and 3093. The tool only
  overwrites an entry with the same key, so the 3 old truncated entries stay as dead
  entries and must be deleted by hand; the reasons must be re-typed and `message` is
  re-taken from the current exception.
- (C) Backward-compatible matching: a stored scalar also matches a link whose list starts
  with it. Keeps the collision for old entries, and adds a permanent special case.

Recommendation: (A).

## Decisions
None yet.
