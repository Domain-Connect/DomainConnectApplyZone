# Issue #75: identical records (multi-aware)

Part of plan #86. Branch `fix/issue-75-identical-records`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
Implement draft-05 §10.4.1.3 (identical records) and the shared-record part of
§10.5 under `compliance_mode="standard-strict"`, building on #87 (decision D5):
- A resolved template record that is byte-identical (owner name, type, RDATA;
  TTL ignored) to an existing zone record is not a conflict. The existing record
  is kept and the new one is not added.
- Multi-aware: the shared record stays **one** record; the new instance's
  ownership entry is appended to its `_dc2`. The previous owner is not removed.
- A shared record is deleted only when its last `_dc2` entry is removed.
- A pre-existing record without owner that becomes shared keeps a marker so it
  survives removal of its last template owner (D5 / #87).
- `legacy` keeps today's behaviour; `test/test_definitions/legacy/` must pass.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR (#99) | done |
| 2 | Baseline: full suite 566 passed / 279 xfailed (at ae26d96) | done |
| 3 | Analyse #75 tests and current code; prototype (uncommitted) to see the impact; collect open questions | done, BLOCKED on Q1-Q3 |
| 4 | Implement (standard-strict only) | open |
| 5 | Remove #75 entries from `known_failures.py`; full suite | open |
| 6 | Regression check `tools/pr_regression_check/` | open |
| 7 | Docs: CLAUDE.md conflict rules, module docstring | open |
| 8 | PR ready, CI, merge (`--merge`) | open |

## Open questions
See "BLOCKED - decision needed" below (Q1-Q3).

## Analysis
- Why the tests fail today: the type-specific conflict functions
  (`process_other_record`, `process_ns`, `process_srv_record`, ...) mark the
  identical zone record `_delete` *before* the identical check runs, and
  `_find_identical_zone_record` skips `_delete` records. So in non-multi-aware
  calls an identical A/AAAA/CNAME/MX/NS/SRV record is deleted and re-added; the
  multi-aware path skips the identical check entirely.
- Planned design (standard-strict only; legacy code path unchanged):
  after all template records are processed and **before** the essential
  cascade, every new record is compared with the zone records
  (`_RECORD_COMPARE_SKIP_STRICT`: ignores `ttl`, `_dc`, `_dc2`, flags).
  If an identical zone record exists (not `_replace`), its conflict
  `_delete` flag is cleared (§10.4.1.3: "MUST NOT be treated as a conflict,
  regardless of the conflict-detection rules"), the new record is dropped
  (existing record and its TTL are kept, as the `d05_identical_different_ttl_*`
  tests require), and in multi-aware calls the new owner entry is appended to
  the record's `_dc2` (once per instance). Because this happens before the
  cascade, the previous owner is not removed for that record; if the previous
  owner is removed for another reason, only its entry goes and the record
  stays with the new owner (`_dc2_remove_instances`).
- A prototype of this design (uncommitted) makes all 25 #75 known failures
  pass and breaks no other test (strict or legacy).
- Return contract follows #87 Q1: a kept/shared record appears only in
  `final_records`.

## Decisions / notes
- #87 Q1 (user): a record whose owners change but whose DNS data stays the same
  appears only in `final_records`, in neither `new_records` nor `deleted_records`.

## BLOCKED - decision needed

### Q1 - marker for a pre-existing record without owner that becomes shared
Neither #75, D5 nor #87 define it (#87 left it to #75; test
`d05_seq_unowned_record_survives` only checks that the record survives, the
sequence harness ignores `_` fields). Context: zone has `A @ 192.0.2.1` with
no `_dc2`; a multi-aware template applies the identical record, so it becomes
shared; later that instance is removed by a cascade. The record must survive.

Options:
- **1a. Sentinel entry inside `_dc2`**, e.g. `{"preExisting": true}` (no id),
  inserted first when an unowned record becomes shared:
  `_dc2: [{"preExisting": true}, {id: '1', ...}]`. `_dc2_remove_instances`
  never removes it, so the record never loses its last entry; when only the
  sentinel remains, `_dc2` is dropped and the record is unowned again.
  Pro: everything stays in `_dc2`, which callers already persist; reads as the
  spec's "shared between the existing configuration and the newly applied
  template". Con: code iterating `_dc2` must know that one entry is not an
  instance (no id/providerId/essential).
- **1b. Same as 1a, but the sentinel stays** when it is the only entry left
  (`_dc2: [{"preExisting": true}]`). Con: an unowned record no longer looks
  like one; more cases to handle.
- **1c. Record-level flag**, e.g. `_dc2_preexisting: true` next to `_dc2`.
  `_dc2` stays a pure instance list; when its last entry goes and the flag is
  set, the record is kept and both `_dc2` and the flag are dropped. Con: a new
  persisted field callers must store, plus one more compare-skip field.

Recommendation: **1a** with the key `preExisting` (camelCase like
`providerId`). Name to be confirmed.

### Q2 - re-apply of the same template (non-multiInstance) with an unchanged record
#87: on re-apply, the previous instance's entries are removed; a record left
without entries is flagged `_replace`. If the re-applied template produces the
identical record again, what should happen? No test covers it.
- **2a. Delete + add (today's behaviour, also in legacy).** The `_replace`
  record is in `deleted_records`, the new one (with the template's TTL and the
  new owner) in `new_records`. Matches §10.1 "its records are removed and the
  records of the new instance are written"; a TTL change in the template takes
  effect on re-apply. A record that is still shared with another owner is not
  `_replace`d, so there the new entry is appended (no delete/add).
- **2b. Keep in place.** Clear `_replace`, set `_dc2` to the remaining entries
  plus the new owner, report it in `final_records` only (like #87 Q1). Less
  churn, but a TTL change in the re-applied template would not be applied
  (§10.1 allows in-place only if the result is the same as remove + apply).

Recommendation: **2a** (prototype behaviour).

### Q3 - scope details to confirm
- **3a. SPFM.** The merged SPF TXT record is compared like any other record:
  if the merge yields exactly the existing SPF record (rules already present),
  the existing record is kept (no delete/add) and, multi-aware, the owner is
  appended. Otherwise unchanged (#77 owns SPF provenance). Alternative: exclude
  SPFM from sharing and leave it entirely to #77. Recommendation: include
  (§10.4.1.3 is type-independent; no test changes).
- **3b. Conflict flag set by a *different* template record.** A zone record
  identical to *any* resolved record of the template is kept, even if another
  record of the same template would conflict with it (e.g. template
  `A @ 192.0.2.1` + `A @ 192.0.2.2`, zone `A @ 192.0.2.2`: the zone record is
  kept, `192.0.2.1` is added). Reading of "regardless of the
  conflict-detection rules". Recommendation: yes.
- **3c. Modes.** All of the above under `standard-strict` only; legacy
  unchanged. Recommendation: yes (as #90 requires for #75).
