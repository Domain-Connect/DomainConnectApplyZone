# Issue #87: `_dc2` ownership list, cascade by instance id

Part of plan #86. Branch `fix/issue-87-dc2-ownership`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
Implement decision D5 under `compliance_mode="standard-strict"`:
- Multi-aware ownership metadata `_dc2`: a **list** of entries, one per owning
  template instance (`id`, `providerId`, `serviceId`, `host`, `essential`;
  `groupId` and the SPF contribution are added by #67 / #77).
- A legacy `_dc` dict is accepted as input and read as a one-entry list; output uses `_dc2`.
- Instances are identified by `id`:
  - re-apply of a non-multiInstance template removes the previous instance(s) of
    the same template on the same host;
  - the essential cascade removes exactly the instance that owned the deleted
    essential (`Always`) record.
- Removing an instance removes its entry from every record; a record is deleted
  when its last entry is gone.
- `legacy` mode keeps today's behaviour (`_dc`, match on providerId+serviceId+host).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR (#94) | done |
| 2 | Tests: add `d05_dc2_legacy_dc_output`, `d05_dc2_reapply_keeps_record_shared_with_other_instance` (registered as #87 known failures until implemented) | done |
| 3 | Design questions answered (see BLOCKED) | blocked |
| 4 | Implement `_dc2` in `process_records` (standard-strict only) | open |
| 5 | Remove #87 entries from `known_failures.py`; full suite | open |
| 6 | Regression check `tools/pr_regression_check/` | open |
| 7 | Docs: CLAUDE.md, module docstring, README.adoc | open |
| 8 | PR ready, CI, merge (`--merge`) | open |

## Decisions / notes
- `groupId` in the entry is left to #67 (its test `d05_multi_group_entry_has_groupid`
  is registered under #67); the "pre-existing unowned record" marker is left to
  #75 (D5: "still to be defined"; test `d05_seq_unowned_record_survives` is #75's).
- Identical-record sharing on apply (multi-aware) is #75's; not done here.
- `_dc2` is added to the identical-record compare skip set (an internal field,
  like `_dc`).
- No `# draft-05 #87` markers exist in plain unittest tests; only YAML entries
  in `known_failures.py`.

## Open questions
See BLOCKED section.

## BLOCKED – decision needed

### Q1 (main): how is a record reported whose ownership changes but whose DNS data stays?
**Context:** Under D5, removing an instance (re-apply of a non-multiInstance
template, or the essential cascade) removes its entry from every record. A
shared record that still has another owner is kept, with a shorter `_dc2`
(tests `d05_dc2_remove_one_owner_keeps_shared_record`,
`d05_dc2_reapply_keeps_record_shared_with_other_instance`). The DNS record does
not change, only its metadata. The return value is
`(new_records, deleted_records, final_records)`. The existing tests do not
check counts for these cases; #75's sharing tests (`d05_identical_shared_*`)
expect `delete_count: 0` when a record gains an owner.

**Options:**
1. **final_records only**: the record appears in `final_records` with the updated
   `_dc2`; it is in neither `new_records` nor `deleted_records`. New/deleted stay
   pure DNS change sets, consistent with #75's `delete_count: 0`. A caller that
   stores metadata must take it from `final_records` (or compare `_dc2`).
2. **deleted + new**: the old version goes to `deleted_records`, the updated one
   to `new_records`. Callers that only apply new/deleted see the metadata change,
   but they also see a delete and re-add of an unchanged DNS record (the kind of
   churn draft-05 §10.4.1.3 avoids), and it is inconsistent with #75's
   `delete_count: 0` for gaining an owner.
3. **Contract extension**: option 1 plus a way to list metadata-only changes
   (e.g. a fourth return value or a flag). Changes the return contract.

**Recommendation:** option 1.

### Q2: convert legacy `_dc` to `_dc2` also in non-multi-aware calls?
**Context:** D5: "Output uses `_dc2`." In a multi-aware call every kept record
carrying `_dc` is output with `_dc2` (and without `_dc`). In a non-multi-aware
call ownership is not processed at all; records just pass through.

**Options:**
1. In standard-strict, convert in every call (uniform output format).
2. Convert only in multi-aware calls; non-multi-aware calls pass `_dc` through unchanged.

**Recommendation:** option 1. If a record has both `_dc2` and `_dc`, `_dc2`
wins and `_dc` is dropped from the output.

### Q3: instance key for entries without `id`
**Context:** `process_records` can be called with `unique_id=None`, which writes
entries with `id: None` (apply_template always generates an id). D5: instances
are identified by `id`.

**Options:**
1. Key = `id` only: all id-less instances count as one instance (a cascade
   from one removes all of them).
2. Key = (`id`, `providerId`, `serviceId`, `host`): with an id this is the id;
   without one it falls back to today's providerId+serviceId+host matching.

**Recommendation:** option 2.
