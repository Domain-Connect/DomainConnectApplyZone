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
| 2 | Decisions: exception type, multi-groupId semantics | done (Q1: B; Q2: A provisional) |
| 3 | Shared "active record" helper (reusable by #67, #82): interface + failing unit tests | done: `InvalidGroupId`, `is_active_record`, `get_active_records`, `check_group_ids_match` stubs; `GroupIdTests` in test_DomainConnect.py |
| 4 | Remove #66 entries from `test/known_failures.py`; add per-RR-type cases; see them fail | done: 29 failures, all the new or de-listed #66 tests (NotImplementedError / exception not raised) |
| 5 | Implement the no-match check in `process_records` (standard-strict only) | open |
| 6 | Full test suite (pytest + unittest discover) | open |
| 7 | Regression check `tools/pr_regression_check/` (legacy + standard-strict) | open |
| 8 | CLAUDE.md update | open |
| 9 | PR ready, CI, merge (`--merge`) | open |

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
- **Q2 several groupIds: A, provisional ("likely A").** Raise only when none of the given ids
  matches a record's `groupId`; unknown extra ids are ignored (§10.3 wording). Implemented as A.
  **Not final:** before `gh pr ready`, stop with BLOCKED on Q2 unless the user has confirmed it.

## Open questions
- Q2 confirmation (needed before `gh pr ready`).
