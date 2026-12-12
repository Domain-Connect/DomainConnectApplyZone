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
| 3 | Design questions answered (Q1–Q3, see below); target branch merged (#64) | done |
| 4 | Implement `_dc2` in `process_records` (standard-strict only) | done (pending Q4) |
| 5 | Remove #87 entries from `known_failures.py`; full suite | done: 1 failed (`duplicate_skip_txt_dc`, see BLOCKED), 537 passed, 292 xfailed |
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
Q4, see BLOCKED section.

## Resolved – design decisions (were: BLOCKED – decision needed)
Decided by the user (all recommendations accepted):
- **Q1 – option 1.** A record whose owners change but whose DNS data stays the
  same appears only in `final_records`, with the updated `_dc2`; it is in
  neither `new_records` nor `deleted_records`.
- **Q2 – option 1.** Under standard-strict, legacy `_dc` is converted to `_dc2`
  in every call (multi-aware or not). If a record has both, `_dc2` wins and
  `_dc` is dropped.
- **Q3 – option 2.** An instance is identified by (`id`, `providerId`,
  `serviceId`, `host`).

Further user rules: decide nothing yourself (including which compliance modes a
change applies to); merge the target branch (no rebase) before continuing and
before finishing; merge PRs with `gh pr merge --merge` once CI is green.

## BLOCKED – decision needed

### Q4: existing strict test `duplicate_skip_txt_dc` fails because of the Q2 decision
**Context:** All 16 #87 known failures (incl. the 2 new cases) now pass. One
existing standard-strict case fails unexpectedly:
`test/test_definitions/standard-strict/process_records_tests.yaml`,
`duplicate_skip_txt_dc` (added for #36, no legacy counterpart). It is a
**non-multi-aware** call; the zone record carries
`_dc: {record_id: '74688294'}` and the test expects the record to come back
unchanged with `_dc`. With Q2 option 1 (convert in every standard-strict call)
it comes back as `_dc2: [{record_id: '74688294'}]`. The identical-record skip
itself still works (new_count 0, delete_count 0); only the metadata form differs.
Note that this `_dc` is not template ownership but provider data (a
`record_id`), i.e. some callers may use `_dc` for their own data.

**Options:**
1. **Keep Q2 option 1; change the test**: strict expectation becomes
   `_dc2: [{record_id: '74688294'}]`, and the original (with `_dc`) moves to
   `legacy/process_records_tests.yaml` under the same id (annotated as legacy
   behaviour, per test/README.md). Uniform output; provider data in `_dc` is
   carried inside the `_dc2` entry.
2. **Revise Q2 to option 2** (convert only in multi-aware calls): the test passes
   unchanged; non-multi-aware calls pass `_dc` through. Multi-aware output still
   uses `_dc2` only.
3. Keep option 1 for multi-aware output but only convert `_dc` dicts that look
   like ownership entries (have `providerId`/`serviceId`) — a heuristic, not
   recommended.

**Recommendation:** option 1 (follows D5 "output uses `_dc2`" and the decision
already taken), unless you prefer to leave non-multi-aware output untouched, in
which case option 2.
