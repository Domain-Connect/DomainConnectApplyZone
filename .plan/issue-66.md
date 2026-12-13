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
| 2 | Decisions: exception type, multi-groupId semantics | BLOCKED (see below) |
| 3 | Shared "active record" helper (reusable by #67, #82): interface + failing unit tests | open |
| 4 | Remove #66 entries from `test/known_failures.py`; add per-RR-type cases; see them fail | open |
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

## BLOCKED – decision needed

### Q1: Which exception is raised?
The issue says "e.g. `InvalidData`, or a new dedicated one". The #85 YAML cases expect
`InvalidData`.
- **A. `InvalidData`** – matches all existing #85 cases; callers already catch it for bad input.
  Downside: not distinguishable from a bad parameter value without parsing the message.
- **B. New `InvalidGroupId(InvalidData)`** (subclass, exported in the `domainconnectzone`
  namespace) – existing `except InvalidData` and the YAML cases (`exception: InvalidData`,
  if the harness matches by isinstance) keep working, and callers can map it to a specific
  error response. Needs a check that the harness accepts subclasses.
- **C. New exception not derived from `InvalidData`** – the #85 cases would have to change.

Recommendation: **A** (simplest, matches #85); B if you want a distinguishable error.

### Q2: Meaning of "matches no record" with several groupIds
Spec §10.3 says the error is raised only if no record matches **any** of the given ids. #85
says "Partial matches ... keep working", and `d05_group_partial_match_applies` applies the
matching group plus ungrouped records when one of two ids is unknown.
- **A. Error only when none of the given ids matches** (spec wording; unknown extra ids are
  ignored).
- **B. Error when any given id matches nothing** – stricter, contradicts the spec wording and
  `d05_group_partial_match_applies`.

Recommendation: **A**. Please confirm.

## Open questions
Q1, Q2 above.
