# Issue #64: reject unsupported `templateSpecVersion`

Part of plan #86. Branch `fix/issue-64-template-spec-version`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
§6.1.1: an implementation that does not support the indicated template specification
version MUST reject the template and MUST NOT apply it; an absent `templateSpecVersion`
means version 1. `DomainConnect.apply_template` raises `InvalidTemplate` when
`templateSpecVersion` is present and is not a supported version (currently only `1`).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done (PR #95) |
| 2 | Tests: remove `d05_at_template_spec_version_2` from known failures; add unittest cases (both modes, type edge cases); see them fail | done (3 failing before impl.) |
| 3 | Implement check in `apply_template` pre-flight | done (`check_template_spec_version()`) |
| 4 | Full test suite (pytest + unittest discover) | done: 522 passed, 306 xfailed; unittest OK (306 expected failures) |
| 5 | Regression check `tools/pr_regression_check/` | done: 2704 PRs OK, 0 failed |
| 6 | CLAUDE.md update | done |
| 7 | PR ready, CI, merge (`--merge`) | done: CI green, merged with a merge commit |

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-64` (`/workspaces` is not writable).
- Check location: `apply_template` pre-flight only, not `__init__`. The #85 YAML case
  `d05_at_template_spec_version_2` constructs the object outside `assertRaises` and expects
  `InvalidTemplate` from `apply_template`; a raise in `__init__` would break the agreed test.
- Both compliance modes: plan #86 lists #64 without a #90 dependency (it is a new MUST check,
  not a change of an outcome existing users rely on). Confirmed by the regression check (step 5).
- Supported value: the JSON integer `1` only. §6.1 gives the type as Integer with dc-version
  syntax (no fraction, no exponent), so `"1"` (string), `1.0` and `true` are rejected.

## Open questions
none
