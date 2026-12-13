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
| 1 | Worktree, plan file, draft PR | done: PR #104 (draft) |
| 2 | BLOCKED: design questions Q1-Q7 | done: all recommendations accepted, see Decisions |
| 3 | Tests first (Q7), then implement per decisions | done: tests 1644a35, implementation fbfa644, Q8 fixture fix |
| 4 | README / CLAUDE.md | done |
| 5 | Verify with a temporary local entry; both passes green on target | done, see Verification |
| 6 | Merge target if moved, PR ready, CI, merge (`--merge`), remove worktree | done: target unchanged at 18e4d3a, no merge needed |

## Open questions
None.

## Decisions
User accepted all recommendations (Q1-Q7 A, Q5 B):
- Q1: flat entry `{"params", "action": "expect_error", "reason", "exception": "<Name>"}`; the
  loader rejects an entry without a non-empty string `exception`.
- Q2: match on the class name only (`type(e).__name__`).
- Q3: exact class only, no subclasses.
- Q4: `--add-to-override-error "<reason>"` requires `--pr` and `--compliance-mode`; one entry
  per current `error` link, exception taken from that link; `mismatch` links skipped with a
  warning; mutually exclusive with the other `--add-to-override-*` flags.
- Q5: store `"message"` (informational), never checked.
- Q6: expected exception raised -> new status `expected_error`, counted as OK. Nothing raised ->
  `mismatch` with `actual_result` kept. Different exception -> `error`, detail
  `expected X, got Y: msg`. No recorded `dc_apply_result` needed.
- Q8: the 3 tests failing after implementation had a fixture error (override keyed by the
  valid-IP payload's params, not the replayed link's). Fixed the fixtures only, no expectation
  changed.
- Q7: unit tests in `tools/pr_regression_check/test_check_pr_regressions.py`, collected by CI's
  `pytest`.

## Notes
- Worktree: `/home/vscode/wt-regcheck-expect-error` (`/workspaces` not writable). Cache symlinked
  from `/workspaces/DomainConnectApplyZone/tools/pr_regression_check/.cache/`.
- The tool has no tests today (nothing under `test/` or `tools/` imports it).

## Context gathered
- Baseline on the target branch (18e4d3a, #102 merged): legacy 2725/2725 OK, standard-strict
  2725/2725 OK, exit 0.
- On PR #100's head (4f0ca35), standard-strict, the 5 PRs have these `error` links (all others
  in these PRs match):
  - 1289: nexudo.email.mail host `''` and `www`: `InvalidData` (`~all` in spfRules)
  - 1278: domainemaildoctor.com.email-spf host `''` and `mail`: `InvalidData` (`~all`)
  - 3093: inbox.sarl.email-authentication host `''` (group incl. spf): `InvalidData` (`~all`).
    A second host `''` link of the same template matches; its params differ (`group`), so the
    two links have different override keys.
  - 1086: leadprospecting.ai.email host `''` and `mail`: `InvalidData` (`_spf.google.com`)
  - 3050: infigo.net.storefront-email host `''` and `demo`: `InvalidData` (`include:` empty)
  So 9 links, all `InvalidData`; every `error` link of those PRs is one #78 wants recorded.
- Library exceptions (`InvalidTemplate`, `HostRequired`, `InvalidSignature`, `MissingParameter`,
  `InvalidData`) all subclass `Exception` directly; none subclasses another.
- CI runs plain `pytest` from the repo root (no `testpaths`), so a `test_*.py` under
  `tools/pr_regression_check/` would also be collected. `run_unittests_with_coverage.sh` only
  discovers `./test`.

## Verification
- `pytest` (whole repo): 713 passed, 208 xfailed; includes the 34 tool tests.
- Regression check on the target (18e4d3a) with the new code: legacy 2725/2725, standard-strict
  2725/2725, exit 0.
- Temporary local entry (scratch copy of the strict overrides, `--overrides-standard-strict`):
  `expect_error InvalidData` on PR 1289's host `''` link -> `mismatch`, "expected InvalidData,
  but apply_template() raised nothing", exit 1.
- Dry run on PR #100's head (4f0ca35, temporary detached worktree with this script copied in,
  scratch overrides copy): `--add-to-override-error` for 1289, 1278, 3093, 1086, 3050 wrote
  exactly the 9 expected `InvalidData` entries; full strict pass then 2725/2725 OK. Changing one
  entry to `MissingParameter` -> `error`, "expected MissingParameter, got InvalidData: ...".
  Nothing was committed to the overrides files.

## Command for #78 (after this PR is merged)
```bash
for pr in 1289 1278 3093 1086 3050; do
  .venv/bin/python tools/pr_regression_check/check_pr_regressions.py --pr $pr \
      --compliance-mode standard-strict \
      --add-to-override-error "Intended draft-05 rejection (#78): invalid spfRules"
done
```
