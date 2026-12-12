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
| 3 | Analyse #75 tests and current code; prototype (uncommitted) to see the impact; collect open questions | done; Q1-Q3 decided |
| 3b | Tests: sentinel per RR type, re-apply/cascade drop `_dc2` to unowned, id-less instance never matches sentinel, sentinel record conflict; 3b sibling-conflict per RR type; 3a SPFM (failing ones registered as #75 known failures) | done |
| 4 | Implement (standard-strict only): `_share_identical_records` before the cascade; sentinel helpers (`DC2_PRE_EXISTING_KEY`, `_dc2_is_sentinel`), sentinel skipped in `_dc2_instance_key` (returns None), re-apply, cascade, `_dc2_remove_instances`; `process_spfm_record(strict=True)` returns the unchanged SPF record | done |
| 5 | Remove #75 entries from `known_failures.py`; full suite | done: 616 passed, 254 xfailed |
| 6 | Regression check `tools/pr_regression_check/` | done: 2704 PRs OK, 0 failed (runs legacy mode) |
| 7 | Docs: CLAUDE.md (ownership + conflict rules), module docstring, README.adoc | done |
| 8 | Merged target branch (#88: clean, suite 623 passed / 247 xfailed); PR ready, CI green, merged with `--merge` | done |

## Open questions
none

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

## Resolved - design decisions (were: BLOCKED - decision needed)
Decided by the user:
- **Q1 - option 1a.** A pre-existing record without owner that becomes shared
  gets a sentinel entry inside `_dc2`, placed first:
  `_dc2: [{"preExisting": true}, {id: ..., ...}]`. `_dc2_remove_instances`
  never removes it; when only the sentinel is left, `_dc2` is dropped and the
  record is unowned again.
  - The sentinel is never treated as an instance: `_dc2_instance_key`, the
    re-apply / cascade matching and every other loop over `_dc2` skip it
    explicitly; an instance without an id (key (None, None, None, None)) never
    matches it. Tests cover both points.
  - Key name `preExisting` **confirmed** by the user. It lives in the single
    constant `DC2_PRE_EXISTING_KEY`.
- **Q2 - option 2a.** Non-multiInstance re-apply producing an identical record
  whose only owner is gone (`_replace`): delete + add (as today).
- **Q3 - yes to 3a, 3b, 3c.** SPFM merged record is compared like any record
  (#78 is paused, so touching the SPFM identical-check part is allowed);
  a zone record identical to any resolved template record is kept even if
  another template record would conflict with it; standard-strict only.

- General user rule: legacy is not a bug-preserving mode; plain bug fixes go
  into both modes. Q3c (sharing strict-only) stands: identical-record sharing
  is a draft-05 behaviour change. No part of #75 was found that is a plain bug
  independent of draft-05 (the SPFM `_replace` loss is #76's, untouched).

## Notes for follow-up issues
- #74 (RRset TTL): an identical record is kept with the **existing** TTL; the
  template TTL is discarded (tests `d05_identical_different_ttl_*`). A kept
  identical record survives, so it is part of the existing RRset that new
  records join.
- #73 (CNAME exclusivity): identical handling runs after all conflict marking,
  in `_share_identical_records`; it clears `_delete` on the identical zone
  record regardless of which rule set it (decision 3b).
- #77 / #76 (SPF): in standard-strict `process_spfm_record(..., strict=True)`
  returns the existing SPF record unchanged when the rules are already present,
  so it is kept and (multi-aware) shared. A changed SPF record is still
  delete + add with only the new owner (provenance is #77). A `_replace`d SPF
  record whose rules are present still returns None (the #76 bug, untouched).
- Any code iterating `_dc2` must skip the sentinel (`_dc2_is_sentinel`).
