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
| 2 | Collect design questions, BLOCKED | in progress |
| 3 | Failing tests (YAML, per RR type where a pattern applies; `''` filter tests) | todo |
| 4 | Implement: groupId in owner entry; strict `''` filter; group re-apply | todo |
| 5 | Remove known failures, full test run | todo |
| 6 | Regression check (both passes) | todo |
| 7 | CLAUDE.md update, finish (ready, CI, merge) | todo |

## Decisions (given up front)
- `groupId=''` under strict = "not supplied" (option b); legacy `is_active_record` unchanged.
- #77 Q5(2): any `_dc2` change in strict -> record in deleted and new.
- `_dc2`-based behaviour is strict-only; plain bug fixes go into both modes.
- Every `_dc2` loop skips the `preExisting` sentinel.

## BLOCKED – decision needed
See the questions below (Q1-Q8). Code read: `process_records` re-apply block
(`strict and multi_aware and not multi_instance`), `_dc2_remove_instances`,
`_share_identical_records`, `_spf_recompute`, `is_active_record`.
Note: `process_records` receives `unique_id=None` in the YAML harness, and the
fixture `d05_multi_group_reapply_keeps_other_groups` expects the new entries to
carry the existing id `'1'`. `apply_template` always generates a uuid when
`unique_id` is None.

### Q1 Entry identity with groups (how groups are tracked)
Today an entry is identified by its instance key (id, providerId, serviceId,
host); a record has at most one entry per instance (`_share_identical_records`
appends once per instance; `_spf_recompute` merges all SPF terms of the instance
into one entry). With groups, the same record can be written by two groups of
one instance (identical TXT in groups web and verify, or SPFM rules in both
groups at the same name). If it keeps one entry, a later re-apply of group web
removes it although group verify still wants the record, and the SPF terms of
the two groups can no longer be separated.
- (a) Entry identity = instance key + groupId. A record may carry several entries
  of one instance with different groupId (and one without). SPF terms are stored
  per (instance, groupId) entry. Cascade still works per instance.
- (b) Keep one entry per instance; groupId of the first writer wins. Simpler, but
  the cases above lose records/terms.
Recommendation: (a).

### Q2 groupId in the entry: when, and legacy `_dc`
- The fixture puts `groupId` in the entry only when the template record has one
  (no key otherwise). OK to keep that?
- Legacy `_dc`: (a) no groupId, legacy group re-apply unchanged (whole instance
  replaced, other groups lost); (b) add groupId to `_dc` and make legacy re-apply
  additive too (treating it as a plain bug fix).
Recommendation: key only when present; legacy (a) - it needs `_dc2`-style tracking
and changes outcomes legacy users rely on.

### Q3 Which entries a group re-apply removes ("same group")
Spec: the instance's records "for the same group(s)" and "without groupId".
Effective ids = supplied ids minus `''`. If none remain, it is a full re-apply.
- (a) remove entries whose groupId is in the effective supplied ids (including
  ids that match no template record, e.g. a group dropped from a newer template
  version), plus entries without groupId;
- (b) only ids that match an active template record, plus entries without groupId.
Recommendation: (a).

### Q4 Instance id on a group re-apply
The fixture needs the new entries to keep the existing instance id when
`unique_id` is None. `apply_template` always passes a fresh uuid.
- (a) On a group re-apply that finds an existing instance, the existing id always
  wins; `unique_id` is used only if there is no existing instance. Works through
  `apply_template` unchanged.
- (b) The caller's `unique_id` wins if given; existing id only when None. Through
  `apply_template` the instance would split into two ids (breaks cascade), unless
  `apply_template` stops generating the uuid for group re-applies.
Recommendation: (a), documented in the docstrings.
Sub-question: if the zone holds more than one existing instance of the template
on this host (should not happen without multiInstance): remove the group entries
of all of them, and new entries get (i) the caller's `unique_id` / a new one, or
(ii) the id of the first instance found? Recommendation: (i) (ambiguous, so no
id is adopted).

### Q5 multiInstance + groupId
§10.1 5c: no previous-instance removal with multiInstance; every apply is a new
instance, so there is no "same instance" to re-apply into.
- (a) unchanged: multiInstance never removes anything, a group apply is a new
  instance (groupId still stored in entries);
- (b) if the caller's `unique_id` equals an existing instance id, do a group
  re-apply into that instance.
Recommendation: (a).

### Q6 Conflict of a new record with a kept record of the same instance
On a group re-apply, a kept record of another group of the same instance can
conflict with a new record (e.g. A at @ in group web and A at @ in group verify).
Normal rules mark it `_delete`; if its entry is essential Always, the cascade
then removes the whole instance from the zone, i.e. all other kept groups
(new records survive since they are not in the zone yet). In a full re-apply this
cannot happen because the old records are `_replace`, which does not cascade.
- (a) Leave it: normal conflict + cascade rules.
- (b) A conflict deletion of a record whose only owner is the instance being
  re-applied does not cascade into that instance (only removes that record).
Recommendation: (b) - it matches "MUST NOT be disturbed" as far as possible.

### Q7 How the filter learns the mode (`''` handling)
- (a) Add keyword `compliance_mode=DEFAULT_COMPLIANCE_MODE` to `is_active_record`
  and `get_active_records` (same style as `process_records` /
  `get_records_variables`); strict drops `''`.
- (b) `strict=False` boolean keyword.
- (c) Helpers unchanged; `process_records` strips `''` from group_ids in strict
  before filtering (then the helpers do not "know the mode").
Recommendation: (a).

### Q8 Return contract of a group re-apply
Kept records of other groups whose `_dc2` does not change are reported in
final_records only (not new/deleted). Replaced group/ungrouped records follow the
existing re-apply rules: deleted + new, or kept via #75 identical sharing (then
Q5(2): `_dc2` changed -> deleted + new). OK?
Recommendation: yes.
