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
| 2 | BLOCKED: design questions Q1-Q7 | open, see BLOCKED below |
| 3 | Implement per decisions | |
| 4 | README / CLAUDE.md | |
| 5 | Verify with a temporary local entry; both passes green on target | |
| 6 | Merge target if moved, PR ready, CI, merge (`--merge`), remove worktree | |

## Open questions
Q1-Q7, see BLOCKED below.

## Decisions
None yet.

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

### Q1. JSON shape of an `expect_error` entry
- **A (recommended):** flat, like `override_expected` carries `dc_apply_result`:
  `{"params": {...}, "action": "expect_error", "reason": "...", "exception": "InvalidData"}`.
  Loader rejects an `expect_error` entry without a non-empty string `exception`.
- B: nested, `"expected_error": {"exception": "InvalidData", ...}`. Room for more fields later,
  but a second shape to learn.

### Q2. How the exception name is matched
- **A (recommended):** class name only, `type(e).__name__ == "InvalidData"`. Same form the
  report already prints (`InvalidData: ...`); the library's exception names are unique and
  re-exported from `domainconnectzone`, so no realistic clash.
- B: fully qualified (`domainconnectzone.DomainConnectImpl.InvalidData`). Unambiguous, but every
  entry breaks if the class moves module.
- C: accept either form.

### Q3. Do subclasses count?
- **A (recommended):** no, exact class only (fits "raises exactly that exception"). No
  practical difference today, since no library exception subclasses another.
- B: yes (`isinstance`); an entry for a base class would then also accept new subclasses.

### Q4. Scope of `--add-to-override-error "<reason>"`
- **A (recommended):** like the other two flags: requires `--pr` and `--compliance-mode`, and
  writes one entry for **every** current `error` link of that PR, the `exception` taken from
  each link's actual exception. `mismatch` links are skipped with a warning (there is no
  exception to record). Mutually exclusive with the other two `--add-to-override-*` flags.
  For #78 this writes exactly the 9 links listed above.
- B: as A, plus an optional `--expected-exception NAME` filter: only `error` links raising that
  class get an entry, others are skipped with a warning. Guards against recording an unrelated
  error by accident.
- C: select single links (e.g. by template id/host). More flags; the current tool has no
  per-link selection anywhere.

### Q5. Store the exception message?
- A: no, only the class name.
- **B (recommended):** store it as `"message"` for the reader, but don't check it. Shows in the
  file what was rejected and why, without breaking when the wording changes.
- C: store it and require it to match (exact, or substring). Strictest; any wording change in
  the library fails the check.

### Q6. Link statuses and report wording
Today a link is `match`/`mismatch`/`error`/`ignored`/`skipped`; a PR fails if any link is
`mismatch` or `error`, and the `--add-to-override-*` flags act on those two statuses.
- **A (recommended):**
  - expected exception raised: new status `expected_error` (counts as OK, like `match`;
    detail e.g. `InvalidData: <message>`).
  - nothing raised: status `mismatch`, detail `expected InvalidData, but apply_template()
    raised nothing`, with `actual_result` kept, so `--add-to-override-result` can later replace
    the entry if the rejection is lifted.
  - different exception: status `error`, detail `expected InvalidData, got MissingParameter:
    <message>`, so `--add-to-override-error` can re-record it.
  - an `expect_error` link no longer needs a recorded `dc_apply_result` (it isn't `skipped`).
- B: as A, but reuse `match` for an expected exception (no new status). Simpler, but the report
  and `--full-report` can't tell the two apart.
- C: one new failure status (e.g. `unexpected`) for both failure cases. The existing
  `--add-to-override-*` flags would then not act on them.

### Q7. Tests (the tool has none today)
- **A (recommended):** add unit tests in `tools/pr_regression_check/test_check_pr_regressions.py`
  with synthetic templates/payloads and temp overrides files: loader validation, the three
  `expect_error` outcomes, the other actions unchanged, and `add_override_entries` for the new
  action. Collected by CI's `pytest`; stays with the tool.
- B: same tests in `test/test_pr_regression_check.py`, next to the library tests (also run by
  `run_unittests_with_coverage.sh`; add a row to CLAUDE.md's test table).
- C: no tests; verify by hand only, with a temporary local overrides entry.
