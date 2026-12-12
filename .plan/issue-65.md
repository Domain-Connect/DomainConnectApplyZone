# Issue #65: `syncBlock` and the `apply_template` `mode` parameter

Part of plan #86. Branch `fix/issue-65-syncblock`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
Decision D1 (issue #65 comments): `apply_template` gets an optional parameter
`mode="sync"` (default) / `mode="async"`.
- `mode="sync"` and template `syncBlock: true`: refuse to apply and raise.
- `mode="async"`: `syncBlock` is ignored.
- An unknown `mode` value is rejected.
- Signatures (D1 addendum): `mode="sync"` unchanged (template with `syncPubKeyDomain`
  requires a valid `sig`/`key`). `mode="async"`: no signature required, but if `sig` or
  `key` is passed, both must be present and the signature must verify, otherwise
  `InvalidSignature`. `ignore_signature=True` keeps its meaning in both modes.

Tests: the 14 `d05_at_*` cases mapped to #65 in `test/known_failures.py`
(`test/test_definitions/standard-strict/draft05_apply_template_tests.yaml`).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done |
| 2 | Clarify open points | done (see Decisions) |
| 3 | Tests: remove #65 entries from known failures (2 re-mapped to #88); add `ApplyModeTests` unittest cases; see them fail | done (22 failing before impl.) |
| 4 | Implement `check_apply_mode`, `check_sync_block` (pre-flight, next to `check_template_spec_version`) and async signature rules | done |
| 5 | Full test suite (pytest + unittest discover) | done: 545 passed, 294 xfailed; unittest OK |
| 6 | Regression check `tools/pr_regression_check/` | done: first run 2 failures (syncBlock, Q6); after the tool change 2704 checked, 2704 OK, 0 failed |
| 7 | CLAUDE.md update (`mode` parameter, syncBlock, pre-flight order) | done |
| 8 | Merge target (b988c9b, #71), PR ready, CI, merge (`--merge`) | done after merge: 549 passed, 293 xfailed |

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-65` (`/workspaces` is not writable).
- Both compliance modes: D1 says existing callers applying `syncBlock` templates without
  `mode` "will now get the error, which is the intended conformance fix", and plan #86
  lists #65 without a #90 dependency.
- #88 (public-key fragment starting with "n") is still open. The known-failures comment
  says `d05_at_sig_mode_sync_valid` and `d05_at_sig_mode_async_valid` also need #88's fix
  (same key as `d05_at_sig_default_mode_valid`, which is mapped to #88).

## Decisions (user, after BLOCKED round 1)
- Q1: `syncBlock: true` with `mode="sync"` raises `InvalidTemplate`.
- Q2: an unknown `mode` raises `ValueError`.
- Q3: pre-flight order: `mode` validation, `templateSpecVersion`, `syncBlock`, then the
  existing `hostRequired` and signature checks.
- Q4: only the JSON boolean `true` blocks (`is True`); other values are left to #81.
- Q5: `d05_at_sig_mode_sync_valid` and `d05_at_sig_mode_async_valid` are re-mapped from 65
  to 88 in `known_failures.py`.
- Confirmed: the `syncBlock` check applies in both compliance modes.

- Q6 (regression check found the syncBlock templates of Templates PRs #1435 and #1645 refused
  in the default sync mode): option (a). `tools/pr_regression_check/check_pr_regressions.py`
  passes `mode="async"` when the replayed template has `syncBlock: true`, and the default
  `"sync"` otherwise; README updated.

## Open questions
none
