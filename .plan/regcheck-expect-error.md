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
| 3 | Tests first (Q7), then implement per decisions | tests 1644a35, implementation committed; 3 tests fail, see BLOCKED Q8 |
| 4 | README / CLAUDE.md | |
| 5 | Verify with a temporary local entry; both passes green on target | |
| 6 | Merge target if moved, PR ready, CI, merge (`--merge`), remove worktree | |

## Open questions
Q8, see BLOCKED below.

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

## BLOCKED – decision needed

### Q8. Three newly written tests fail: test fixture error?
After implementing, 31/34 tool tests pass. These 3 fail:
- `CheckPrOverallTests::test_pr_with_only_expected_errors_is_ok` (status `skipped`, expected
  `expected_error`)
- `AddOverrideErrorEntriesTests::test_wrong_exception_link_is_rerecorded_with_actual_exception`
  (status `skipped`, expected `error`)
- `AddOverrideErrorEntriesTests::test_error_link_gets_expect_error_entry_with_exception_and_message`
  (stored `params` has `ip: not-an-ip`, test expects `ip: 192.0.2.1`)

Cause, as I read it: the test helper `expect_error_entry()` defaults its `params` to the
**valid-IP** payload's params (`ip=192.0.2.1`), while these tests use an `ip=not-an-ip` link.
Overrides match on params, so the override never applies to the link (-> `skipped`, since the
link has no recorded result), and the third test compares the written params against the wrong
payload. Checked ad hoc (no file change): with the override keyed by the `not-an-ip` link's
params, the first case gives `expected_error` / PR `ok`, and an entry naming `MissingParameter`
gives `error` with `expected MissingParameter, got InvalidData: Invalid data for A pointsTo:
not-an-ip (from %ip%)`.

- **A (recommended):** fixture error in the test. Fix the 3 tests to key the override by (and
  compare against) the link's own params, e.g. pass
  `params=cpr.normalize_params(make_payload(ip="not-an-ip")["params"])`. No expectation changes.
- B: treat it as an implementation bug. I don't see which behaviour would be wrong: matching on
  params is the existing, documented override key.
