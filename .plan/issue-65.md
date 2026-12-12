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
| 2 | Clarify open points (see BLOCKED section) | blocked |
| 3 | Tests: remove #65 entries from known failures; add unittest cases (constructor-independent API: default mode, unknown mode, ignore_signature in async); see them fail | pending |
| 4 | Implement `mode` validation, `syncBlock` check (pre-flight, next to `check_template_spec_version`) and async signature rules | pending |
| 5 | Full test suite (pytest + unittest discover) | pending |
| 6 | Regression check `tools/pr_regression_check/` | pending |
| 7 | CLAUDE.md update (`mode` parameter, syncBlock) | pending |
| 8 | PR ready, CI, merge (`--merge`) | pending |

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-65` (`/workspaces` is not writable).
- Both compliance modes: D1 says existing callers applying `syncBlock` templates without
  `mode` "will now get the error, which is the intended conformance fix", and plan #86
  lists #65 without a #90 dependency.
- #88 (public-key fragment starting with "n") is still open. The known-failures comment
  says `d05_at_sig_mode_sync_valid` and `d05_at_sig_mode_async_valid` also need #88's fix
  (same key as `d05_at_sig_default_mode_valid`, which is mapped to #88).

## Open questions
See BLOCKED section.

## BLOCKED – decision needed

### Q1. Exception type for `syncBlock: true` in `mode="sync"`
D1 says "raises (proposal: `InvalidTemplate`)"; neither issue comment confirms the proposal.
The #85 YAML cases already merged (`d05_at_syncblock_mode_default`, `d05_at_syncblock_mode_sync`)
expect `InvalidTemplate`.
- (a) `InvalidTemplate` — matches the merged tests and the `templateSpecVersion` check (#64).
  Slightly odd semantically: the template is valid, it is just not allowed in this flow.
- (b) A new exception (e.g. `SyncBlocked`, possibly subclassing `InvalidTemplate`) — clearer
  for callers; a subclass keeps the merged tests passing; adds public API.
- Recommendation: (a), or (b) as an `InvalidTemplate` subclass if you want callers to tell
  the cases apart.

### Q2. Exception type for an unknown `mode` value
D1 only says "rejected". The merged case `d05_at_mode_unknown` expects `ValueError`,
consistent with `check_compliance_mode` (#90), which raises `ValueError`.
- Recommendation: `ValueError`.

### Q3. Order of checks in the pre-flight
When several apply, which exception wins? Proposed order: (1) `mode` validation (caller
argument error), (2) `templateSpecVersion` (#64), (3) `syncBlock`, then the existing
`hostRequired` and signature checks. Alternative: `syncBlock` after `templateSpecVersion` but
`mode` validation also after it. No current test depends on the order.
- Recommendation: the proposed order.

### Q4. What counts as `syncBlock: true`
- (a) Truthiness, like the existing `hostRequired` / `syncPubKeyDomain` checks
  (`"false"` as a string would block).
- (b) Only the JSON boolean `true` (`is True`); non-boolean values are left to template
  validation (#81).
- Recommendation: (b)? It mirrors how #64 handled the type strictly; (a) is the
  more defensive "block if in doubt" choice. Please pick.

### Q5. The two `*_valid` signature cases that also need #88
`d05_at_sig_mode_sync_valid` and `d05_at_sig_mode_async_valid` will still fail after this
fix because of #88. Options:
- (a) Re-map them in `known_failures.py` from 65 to 88 (and update the comment), so #88's
  PR removes them.
- (b) Leave them mapped to 65 and wait for #88 before merging #65.
- (c) Fix #88 in this PR (scope creep, not recommended).
- Recommendation: (a).
