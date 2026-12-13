# Issue #67: multi-aware re-apply with groupId (plan #86, D5)

## Goal
standard-strict, multi-aware (draft-05 §10.3.1, §10.1 step 5c): a re-apply with a
groupId parameter is additive. Records of other groups of the same template
instance stay; the instance's records of the supplied group(s) and its ungrouped
records are replaced. The record's groupId is stored in its `_dc2` entry (D5).
Also (user decision, #66 follow-up option b): under standard-strict the
active-record filter drops `''`, so `['']` applies all records and `['', 'g1']`
behaves like `['g1']`. Legacy filtering is unchanged.

Known failures to remove: `d05_multi_group_entry_has_groupid`,
`d05_multi_group_reapply_keeps_other_groups`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree merged with target (5c029ca), plan file, draft PR #108 | done |
| 2 | Collect design questions, BLOCKED | done (answered) |
| 3 | Failing tests (YAML per RR type strict+legacy, Q1-Q7 cases, sequences, unit tests): 38 new failures as expected | done |
| 4 | Implement: groupId in owner entry; strict `''` filter; group re-apply | todo |
| 5 | Remove known failures, full test run | todo |
| 6 | Regression check (both passes) | todo |
| 7 | CLAUDE.md update, finish (ready, CI, merge) | todo |

## Decisions (given up front)
- `groupId=''` under strict = "not supplied" (option b); legacy `is_active_record` unchanged.
- #77 Q5(2): any `_dc2` change in strict -> record in deleted and new.
- `_dc2`-based behaviour is strict-only; plain bug fixes go into both modes.
- Every `_dc2` loop skips the `preExisting` sentinel.

## Decisions (user, on the BLOCKED questions)
- Q1 (a): entry identity = instance key + groupId. A record may carry several
  entries of one instance with different groupIds. SPF terms are stored per
  (instance, groupId) entry. The cascade still works per instance.
- Q2: `groupId` key only when the template record has one. Legacy (b): legacy
  `_dc` gets groupId too and the legacy group re-apply is additive (plain bug fix,
  minimal). No existing legacy YAML case covers a group re-apply, so no legacy
  expectation changes (checked: only `group_ids` cases are non-multi-aware filters).
  Legacy `_dc` is one dict per record; additivity works per record (only records
  whose `_dc` has no groupId or a supplied groupId are replaced), so no conflict.
- Q3 (a): a group re-apply removes the entries whose groupId is one of the
  effective ids (supplied minus `''` in strict; legacy keeps `''` as a real id, as
  its filter does), including ids matching no template record, plus entries
  without groupId. No effective ids -> full re-apply.
- Q4 (a): an existing instance's id wins; `unique_id` only when there is none.
  (i) several existing instances: remove the group entries of all; new entries
  get the caller's id / a new one. Strict only (legacy `_dc` ids are not used
  for identity; kept minimal).
- Q5 (a): multiInstance unchanged.
- Q6 (b): on a group re-apply, a deleted record does not cascade into the
  instance being re-applied. Legacy equivalent (cascade is per template/host
  there): a deleted record of the template being group-re-applied does not
  cascade. Without this, legacy additivity breaks (a replaced record that is
  also conflict-deleted cascades into the kept groups).
- Q7 (a): `compliance_mode=DEFAULT_COMPLIANCE_MODE` keyword on
  `is_active_record` / `get_active_records`; strict drops `''`.
- Q8: kept records with unchanged `_dc2` in final only; replaced ones follow the
  existing rules (and Q5(2)).
