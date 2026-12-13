# Issue #66: groupId parameter matching no template record must raise an error

Part of plan #86. Branch `fix/issue-66-groupid-no-match`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
§10.3: "If the "groupId" parameter is supplied but no record in the template carries a
"groupId" that matches any of the specified identifiers (i.e., the active record set consists
solely of ungrouped records or is empty), the DNS Provider MUST return an error and MUST NOT
make any changes to the zone." Today `process_records` silently applies only the ungrouped
records (or nothing).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done (PR #103) |
| 2 | Decisions: exception type, multi-groupId semantics | done (Q1: B; Q2: A, confirmed; Q3: B) |
| 3 | Shared "active record" helper (reusable by #67, #82): interface + failing unit tests | done: `InvalidGroupId`, `is_active_record`, `get_active_records`, `check_group_ids_match` stubs; `GroupIdTests` in test_DomainConnect.py |
| 4 | Remove #66 entries from `test/known_failures.py`; add per-RR-type cases; see them fail | done: 29 failures, all the new or de-listed #66 tests (NotImplementedError / exception not raised) |
| 5 | Implement the no-match check in `process_records` (standard-strict only) | done |
| 6 | Full test suite (pytest + unittest discover) | done: after merge and Q3, pytest 838 passed, 192 xfailed; unittest OK (192 expected failures) |
| 7 | Regression check `tools/pr_regression_check/` (legacy + standard-strict) | done: after Q3 (B) and overrides, legacy 2725/2725 ok, standard-strict 2725/2725 ok |
| 8 | CLAUDE.md update | done (Groups bullet, Exceptions) |
| 9 | PR ready, CI, merge (`--merge`) | done: CI green, merged with a merge commit |

## Existing tests (from #85, known failures for #66)
- `d05_group_no_match_raises`, `d05_group_no_grouped_records_raises` (draft05_process_records_tests)
- `d05_at_group_no_match_raises` (draft05_apply_template_tests)
- `d05_seq_group_no_match_zone_unchanged` (draft05_process_records_sequence_tests)
- `group_apply_none_matching` (standard-strict/process_records_tests; legacy counterpart expects no-op)
- `redir301_with_groupid_filtered_out` (standard-strict/process_records_redir_tests; legacy counterpart expects no-op)
- All expect `exception: InvalidData`. `d05_group_partial_match_applies` (already passing) expects
  a partial match to apply.

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-66` (`/workspaces` is not writable).
- **Compliance modes: standard-strict only** (user rule / plan #86: "a groupId that matches no
  record is an error instead of a no-op" is a deliberate draft-05 change). Legacy keeps the
  no-op; the `legacy/` cases `group_apply_none_matching` and `redir301_with_groupid_filtered_out`
  keep passing.
- "No changes to the zone": `process_records` works on a normalised copy of `zone_records`, so
  raising before any record is processed leaves the caller's list untouched.
- Scope: `process_records` / `apply_template` only. `get_records_variables` and groups is #82;
  `groupId` in `_dc2` entries and multi-aware re-apply is #67.

## Decisions (user)
- **Q1 exception type: B.** New `InvalidGroupId`, subclass of `InvalidData`, exported in the
  `domainconnectzone` namespace next to the other exceptions. Raised under standard-strict only.
  Direct tests assert `InvalidGroupId` and that it is an `InvalidData`. The #85 YAML cases keep
  expecting `InvalidData`. Documented in CLAUDE.md (Exceptions section and where relevant).
- **Q2 several groupIds: A, confirmed by the user.** Raise only when none of the given ids
  matches a record's `groupId`; unknown extra ids are ignored (§10.3 wording).

- **Q3 regression pass: B (user).** Cause 1 (Templates PRs #3573, #3433, `groupId=1000` matching
  no record) is the intended §10.3 behaviour; recorded with the user's approval as `expect_error`
  entries in `overrides.standard-strict.json` via `--add-to-override-error "Intended draft-05
  rejection (#66): groupId matches no template record (§10.3)"`. Checked: exactly the 10 failing
  links of the two PRs were added, all `InvalidGroupId`, nothing else changed. Cause 2 (PR #2496,
  `group_ids ['']`): under standard-strict `check_group_ids_match` ignores empty-string ids, so
  `['']` raises nothing; `is_active_record` filtering is unchanged in both modes. Tests for `['']`
  and `['', 'g1']` in both modes added.
- Note for review: with `['']` under standard-strict, grouped records stay inactive (only
  ungrouped records apply), because `is_active_record` is unchanged as instructed; `['']` is
  "not supplied" for the error check only.
- Merged the target branch (c566760, incl. #78 and tools PR #104) into this branch.

## Open questions
- none
