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
| 1 | Worktree, plan file, draft PR | done: PR #101 (draft) |
| 2 | Experiment: local strict pass, count and group differences by cause | done, see Experiment |
| 3 | BLOCKED: design decisions (treatment of differences, default/flag, output, exit code) | done, see Decisions |
| 4 | Implement per decisions | done (930df48), except Q6 (PR #840 in the strict pass) |
| 5 | README / CLAUDE.md | done |
| 6 | PR ready, CI, merge (`--merge`) | open |

## Open questions
None.

## Notes
- Worktree: `/home/vscode/wt-regcheck-strict` (`/workspaces` not writable). Cache copied from
  `/workspaces/DomainConnectApplyZone/tools/pr_regression_check/.cache/`.

## Experiment (target branch at e65be52, i.e. #87, #71, #88, #65, #64, #90 merged)
Local, uncommitted: `DomainConnect` monkeypatched to `compliance_mode="standard-strict"`,
everything else unchanged (same cache, same `overrides.json`, `_dc` still the only ignored key).

- Cache: 3382 merged Templates PRs, 2704 with decodable test links, 6500 links. All 6500
  links are `multi_aware: true`.
- Legacy pass (today): 2704 PRs OK, 0 failed, 6500 links match.
- Strict pass, as is: **2704 PRs fail; 6494 links mismatch, 6 match.**
- Grouped by cause:
  - **6494 / 6494: only the `_dc2` key.** Strict output writes `_dc2` (#87) and the tool only
    ignores `_dc`. With `_dc2` also ignored, every link matches: no difference in DNS data, nor in
    `new_records` / `deleted_records` / `final_records` membership.
  - Comparing `_dc2` with the recorded `_dc` as a one-entry list, ignoring `id`: 6499 links
    equal. The 1 other is PR #840, whose recorded result is wrong (editor bug, APEXCNAME host) and
    is corrected in `overrides.json` by an `override_expected` entry. That entry stores records
    without any `_dc`, so it has nothing to compare `_dc2` against.
  - The 6 that matched as is have records with no `_dc`/`_dc2` in any of the three lists.
- So today the only strict/legacy difference is metadata. Differences in DNS data are expected
  from #75 (identical records kept, i.e. fewer delete+re-add pairs; likely many of the 6500
  links, since every link is multi-aware), #78 (SPF merge / `InvalidData`), #74 (TTL adoption),
  #66, #70.
- Runtime: a full pass over the cache takes about 1 s, so a second pass costs nothing noticeable.

## Decisions (user, after the experiment; all recommendations accepted)
- **Q1: A1 + B2.** Both passes ignore `_dc` and `_dc2` (DNS data only). A separate
  `overrides.standard-strict.json`, same format as `overrides.json`, is used only by the strict
  pass; `overrides.json` only by the legacy pass. The strict pass can fail the run.
- **Q2: (a).** Both passes run by default; `--compliance-mode legacy|standard-strict` runs only one.
- **Q3: (a).** One `report.json` with `modes: {legacy: {...}, standard-strict: {...}}`, each
  section in today's shape (`checked`, `ok`, `failed`, `reports`). Console: one summary block per
  mode; each FAIL line names its mode.
- **Q4: (a).** Exit non-zero if either pass fails.
- **Q5:** `--add-to-override-ignore/--add-to-override-result` require `--compliance-mode`.
- General rule from the user: legacy mode is NOT bug-preserving.
- Later strict-only fixes (#75, #78, ...): if the strict pass fails because of their intended
  changes, that is reported as BLOCKED to the user; no overrides are added by this PR.

## Implementation notes
- `--overrides PATH` keeps its meaning (legacy overrides file, default `overrides.json`);
  `--overrides-standard-strict PATH` is the strict counterpart (default
  `overrides.standard-strict.json`). Keeps existing command lines working.
- `overrides.standard-strict.json` committed as `{}`.
- Each PR report in `report.json` also carries `compliance_mode`.

## Run on the target branch (e65be52) with the implementation
Cache refreshed: 3403 merged PRs, 2725 with test links.
- legacy: 2725 OK, 0 failed.
- standard-strict: 2724 OK, **1 failed: PR #840**. Its recorded result is wrong (online editor
  bug: an APEXCNAME template applied on host `sub` recorded `www`/`api` instead of
  `www.sub`/`api.sub`). The correction is an `override_expected` entry in `overrides.json`, which
  the strict pass does not read (each mode reads only its own file, Q1/B2). My experiment had
  applied `overrides.json` to the strict pass, so it did not show this. The library output for
  #840 is the same in both modes.

## BLOCKED – decision needed

### Q6. How does the strict pass get the PR #840 correction?
The #840 entry is not a mode-specific difference: it corrects a wrong recording, so it is valid
for both modes. Options:
- **(a) Copy the entry into `overrides.standard-strict.json`.** Matches Q1/B2 as decided (each
  mode reads only its own file). Cost: one duplicated entry; any future "recording is wrong"
  entry must be added to both files (the README would say so).
- **(b) The strict pass reads `overrides.json` as a base, and entries in
  `overrides.standard-strict.json` replace matching ones.** No duplication; corrections of wrong
  recordings live in one place. But a legacy-only entry would also apply to the strict pass
  unless replaced there, and the loader and README get more complex. Changes B2's "used only by
  the strict pass" model.
- **(c) Leave the strict pass failing on #840** until someone adds an entry. The run would exit
  non-zero from the start.

**Recommendation: (a)**, one entry, keeps the decided model simple.
