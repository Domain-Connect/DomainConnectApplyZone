# Issue #77: SPF non-essential and provenance

Part of plan #86. Branch `fix/issue-77-spf-provenance`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` (at c566760).

## Goal
Implement the draft-05 SPFM section under `compliance_mode="standard-strict"`,
building on #87 (D5, `_dc2`) and #78 (SPF term parser and merge):
- "When a template containing an SPFM record is applied or removed, the DNS
  Provider recalculates the SPF TXT record ... by merging the spfRules of all
  applied SPFM records for that host with the rules of the existing SPF TXT
  record. Rules contributed only by a removed or replaced template MUST NOT be
  carried over from the existing SPF TXT record."
- The resulting SPF records are non-essential: overriding or removing them
  MUST NOT lead to the removal of related templates.
- D5 / issue comment: the SPF TXT record carries one `_dc2` entry per
  contributing instance, with that instance's `spfRules` and
  `essential: OnApply`. Removing or replacing an instance drops its entry, and
  the record is recomputed from the remaining contributions.

Known failures of #77 (test/known_failures.py):
`d05_seq_spfm_pre_existing_rules_kept`, `d05_seq_spfm_remove_drops_only_own_rules`,
`d05_seq_spfm_replace_drops_only_own_rules`, `d05_seq_spfm_second_template_keeps_first`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done |
| 2 | Baseline: full suite 795 passed / 198 xfailed (at c566760) | done |
| 3 | Analyse tests and code; collect design questions | done; Q1-Q7, Q5(2) scope, R1, R2 decided |
| 4 | Tests for the decided design (failing first): 14 strict cases `d05_spfm_*` (#77 block), Q6 case changed, legacy `spfm_multi_aware_dc_essential_onapply`, new `legacy/process_records_sequence_tests.yaml` | done |
| 5 | Implement (standard-strict; legacy per Q4); Q5(2) for all record types | done |
| 6 | Removed #77 (4) and #76 (2) entries from `known_failures.py`; full suite 816 passed / 192 xfailed | done |
| 7 | Regression check after merging #66/#106: legacy 2725/2725 OK, standard-strict 2725/2725 OK (R1a overrides, 7 links, re-recorded with the updated tool) | done |
| 8 | Docs: CLAUDE.md (SPFM, ownership, identical records, return contract), module docstring, README.adoc | done |
| 9 | Merged target branch (#66, #106; mechanical conflicts); suite 859 passed / 186 xfailed; PR ready, CI, merge (`--merge`) | done |

## Analysis
- Today (strict, multi-aware) an SPFM merge that changes the SPF record flags
  the old record `_delete` and adds a new one owned only by the new instance
  (`_dc2: [new owner]`, essential from the template, default `Always`). The
  essential cascade then removes every instance that owned the old record with
  `Always`: `d05_seq_spfm_second_template_keeps_first` loses the A record of
  the first template.
- Re-apply removal and the cascade (`_dc2_remove_instances`) only drop owner
  entries; the record's DNS data is never recomputed, so the removed
  instance's rules stay (`*_drops_only_own_rules`, `pre_existing_rules_kept`).
- Recompute order: re-apply removal (before the template loop) and the cascade
  (after it) both have to recompute the SPF record. A record merged in this
  call and touched by the cascade in the same call has to be recomputed again.
- `merge_spf_terms(base, terms)` puts new terms first, so folding base then
  instances in `_dc2` order gives a deterministic order, but not necessarily
  the order of the current record.
- Existing test `d05_identical_spfm_unchanged_shared_multi_aware` (#75)
  expects the appended owner entry without SPF contribution and with
  `essential: Always`; it contradicts D5 and must change (Q6).

## Open questions
none

## Resolved – design decisions (were: BLOCKED – decision needed)
Decided by the user:
- **Q1 – 1c.** New field, a list of terms. Name: **`spfTerms`** (proposed here):
  `spfTerms: ["include:a.example", ...]`, the terms of `parse_spf_rules`
  after variable substitution. Several SPFM records of one instance at the
  same host go into its single entry (concatenated, de-duplicated by term key).
- **Q2 – 2a with (i) and (ii).** The base terms go in the `preExisting`
  sentinel, same field: `{"preExisting": true, "spfTerms": [...]}`.
- **Q3 – 3b.** Absorb hand edits.
- **Q4 – 4a.** Legacy too: the SPF record written by SPFM gets
  `_dc.essential = OnApply`. Provenance and recompute stay strict-only.
- **Q5:** (1) data changes -> delete + add: yes. (2) only `_dc2` changes:
  **delete + add as well** (not final_records only). (3) only the order
  differs -> keep the record: yes. (4) last contribution gone, no base ->
  delete: yes. (5) keep the existing TTL: yes. (6) non-multi-aware unchanged: yes.
- **Q6:** change `d05_identical_spfm_unchanged_shared_multi_aware` as proposed
  (with `spfTerms`), add the new tests.
- **Q7 – 7a.** Remove #76's two known failures if they pass; #76 verifies and closes.

### Q5(2) scope (confirmed: all record types, standard-strict)
Q5(2) contradicts #87 Q1 (owners-only change -> final_records only) and #75
Q3a (identical SPF record kept, owner appended, delete_count 0). The user is
asked whether Q5(2) applies to SPF records only or to all records. Until
confirmed: implement Q5(2) for SPF records only, leave other records as they
are, do not change the expectations of tests affected by Q5(2) (list them
below), and stop BLOCKED before `gh pr ready`.

**Confirmed by the user:** Q5(2) applies to ALL record types, standard-strict
only (where `_dc2` is written); legacy unchanged. Reason: otherwise the
caller's stored `_dc2` is outdated. This deliberately reverses #87 Q1 and
changes the #75 sharing counts. Implemented in the final assembly of
`process_records`: a surviving zone record whose `_dc2` differs from the one
received (after the `_dc` -> `_dc2` conversion) is reported in
`deleted_records` (as received, `_dc2` original) and in `new_records`
(updated).

#### Q5(2) affected tests (expectations changed; final records unchanged in every case)
All in `test/test_definitions/standard-strict/draft05_process_records_tests.yaml`
(no #87 case asserted counts on an owner-only change):
- `d05_identical_shared_multi_aware_a` delete_count: 0 -> 1
- `d05_identical_shared_multi_aware_aaaa` delete_count: 0 -> 1
- `d05_identical_shared_multi_aware_cname` delete_count: 0 -> 1
- `d05_identical_shared_multi_aware_apexcname` delete_count: 0 -> 1
- `d05_identical_shared_multi_aware_txt` delete_count: 0 -> 1
- `d05_identical_shared_multi_aware_mx` delete_count: 0 -> 1
- `d05_identical_shared_multi_aware_ns` delete_count: 0 -> 1
- `d05_identical_shared_multi_aware_srv` delete_count: 0 -> 1
- `d05_identical_shared_multi_aware_caa` delete_count: 0 -> 1
- `d05_identical_legacy_dc_shared` delete_count: 0 -> 1
- `d05_identical_unowned_sentinel_a` new_count: 0 -> 1
- `d05_identical_unowned_sentinel_a` delete_count: 0 -> 1
- `d05_identical_unowned_sentinel_aaaa` new_count: 0 -> 1
- `d05_identical_unowned_sentinel_aaaa` delete_count: 0 -> 1
- `d05_identical_unowned_sentinel_cname` new_count: 0 -> 1
- `d05_identical_unowned_sentinel_cname` delete_count: 0 -> 1
- `d05_identical_unowned_sentinel_apexcname` new_count: 0 -> 1
- `d05_identical_unowned_sentinel_apexcname` delete_count: 0 -> 1
- `d05_identical_unowned_sentinel_txt` new_count: 0 -> 1
- `d05_identical_unowned_sentinel_txt` delete_count: 0 -> 1
- `d05_identical_unowned_sentinel_mx` new_count: 0 -> 1
- `d05_identical_unowned_sentinel_mx` delete_count: 0 -> 1
- `d05_identical_unowned_sentinel_ns` new_count: 0 -> 1
- `d05_identical_unowned_sentinel_ns` delete_count: 0 -> 1
- `d05_identical_unowned_sentinel_srv` new_count: 0 -> 1
- `d05_identical_unowned_sentinel_srv` delete_count: 0 -> 1
- `d05_identical_unowned_sentinel_caa` new_count: 0 -> 1
- `d05_identical_unowned_sentinel_caa` delete_count: 0 -> 1
- `d05_identical_unowned_sentinel_reapply_drops_dc2` new_count: 1 -> 2
- `d05_identical_unowned_sentinel_reapply_drops_dc2` delete_count: 0 -> 1
- `d05_identical_unowned_sentinel_cascade_drops_dc2` new_count: 1 -> 2
- `d05_identical_unowned_sentinel_cascade_drops_dc2` delete_count: 1 -> 2
- `d05_identical_unowned_sentinel_not_matched_by_idless_instance` new_count: 1 -> 2
- `d05_identical_unowned_sentinel_not_matched_by_idless_instance` delete_count: 1 -> 2
- `d05_identical_unowned_sentinel_idless_instance_shared` new_count: 0 -> 1
- `d05_identical_unowned_sentinel_idless_instance_shared` delete_count: 0 -> 1
- `d05_identical_spfm_unchanged_shared_multi_aware` new_count: 0 -> 1
- `d05_identical_spfm_unchanged_shared_multi_aware` delete_count: 0 -> 1

## Resolved – R2
**Decided by the user: keep as implemented.** Converting a legacy `_dc` to `_dc2` is not a `_dc2` change for Q5(2).

### R2 – does the `_dc` -> `_dc2` conversion count as a `_dc2` change?
Every strict call converts a legacy `_dc` to `_dc2` (#87 Q2). I compare
against the converted list, so the conversion alone is NOT a change (e.g.
`duplicate_skip_txt_dc` stays new 0 / delete 0). Counting it would report
every `_dc` record of the zone as delete + add on every strict call.
Recommendation: keep it as implemented (not a change).

## Resolved – R1 (was BLOCKED, regression check standard-strict)
**Decided by the user: R1a.** Recorded with `--pr N --compliance-mode
standard-strict --add-to-override-result "Intended draft-05 change (#77): two
SPFM records of one instance at one host merge into a single SPF record (RFC
7208 §4.5)"` for PRs 1714, 1478, 3721; verified: exactly the 7 links were
written (1714: 3, 1478: 2, 3721: 2), no existing entry changed. The two-SPF-
records side issue (legacy / non-multi-aware) stays out of #77.

### R1 – two SPFM records at the same host in one template
Strict pass: 3 PRs fail (7 links), all with ONE cause; legacy pass is green.
Each template has two SPFM records at the same host, applied together
(multi-aware, empty zone). The recorded result had **two SPF TXT records** at
that host (each merged against the zone only, not against each other); now
there is **one merged record** (Q1 sub-point: one instance's SPFM records at
one host form one contribution).
- https://github.com/Domain-Connect/Templates/pull/1714 (mailcore.uz.corporate-email, 3 links):
  `v=spf1 mx a:mail.mailcore.uz ~all` + `v=spf1 include:amazonses.com ~all`
  -> `v=spf1 mx a:mail.mailcore.uz include:amazonses.com ~all`
- https://github.com/Domain-Connect/Templates/pull/1478 (trust1.io.product-review-ses, 2 links):
  two identical `v=spf1 include:amazonses.com ~all` -> one
- https://github.com/Domain-Connect/Templates/pull/3721 (kodaflow.dev.site, 2 links):
  `v=spf1 include:_spf.google.com ~all` + `v=spf1 include:spf.protection.outlook.com ~all`
  -> `v=spf1 include:_spf.google.com include:spf.protection.outlook.com ~all`
Two SPF records at one name are a permerror (RFC 7208 §4.5), so the new
result is the correct one. Options:
- **R1a** Accept as an intended strict difference: record the 3 PRs with
  `--compliance-mode standard-strict --add-to-override-result "<reason>"`.
- **R1b** Keep the old (two records) result: not compatible with Q1.
Recommendation: **R1a**. Note: the same two-records result still occurs in
legacy and in strict non-multi-aware calls (`process_spfm_record` does not see
SPF records created earlier in the same call); that is outside #77 (candidate
for #76 or a new issue).


## Questions as asked (answered, see Resolved)

### Q1 – shape of the SPF contribution in the `_dc2` entry
Context: D5 says "the SPF contribution on SPF records"; the #77 comment says
"each with that instance's `spfRules`".
- **1a** `spfRules: "<string>"`: the resolved rules (after variable
  substitution), normalised as the terms of `parse_spf_rules` joined by one
  space. Mirrors the template field name; re-parsed on recompute.
- **1b** `spfRules: ["term", ...]`: the list of terms. No re-parse; differs in
  type from the template field of the same name.
- **1c** a new name, e.g. `spfTerms: [...]`.
- Sub-point: one instance with several SPFM records at the same host (e.g. two
  groups): their rules go into the single entry of that instance on that record
  (concatenated, de-duplicated by term key).

Recommendation: **1a**, plus the sub-point.

### Q2 – how pre-existing (unowned) SPF terms are represented
Context: `d05_seq_spfm_pre_existing_rules_kept`: existing `v=spf1 mx -all`,
template adds `include:a.example`, removing the instance must leave `mx -all`.
- **2a** Store them in the #75 sentinel, first in `_dc2`:
  `{"preExisting": true, "spfRules": "mx -all"}` (same field as Q1). The base
  includes `all` and modifiers. The record survives removal of its last
  instance with the base terms (consistent with the #75 sentinel). Exact: a
  pre-existing term equal to a contributed one survives removal, and a
  qualifier loosened by a template (`-include:x` -> `include:x`) is restored.
- **2b** Derive the base at every recompute: current terms minus all
  contributed terms. No storage, but a pre-existing term that a template also
  contributes is lost when that template goes, and a loosened qualifier is not
  restored.
- **2c** Store the base in a separate record field, e.g. `_spfBase`.

Sub-points for 2a:
- A record created by a template (no SPF record before) has no sentinel; the
  recompute appends `~all` when there is no base (as today). When its last
  contribution goes, the record is deleted.
- An SPF record that already has `_dc2` owners without SPF contribution (a TXT
  template that wrote `v=spf1 ...`, or a record written before #77): the terms
  not attributable to any SPF contribution become the sentinel base on first
  merge; those owner entries are carried over unchanged (their removal does
  not remove the base terms).

Recommendation: **2a** with both sub-points.

### Q3 – SPF record edited by hand
Context: the stored provenance (base + contributions) may no longer match the
record when it is next recomputed (an SPFM applied at the host, or a
contributing instance removed).
- **3a** Overwrite: rebuild from the stored provenance; hand edits are lost.
- **3b** Absorb: first compare the current terms with the recompute of the
  stored provenance. Terms present only in the record (by full key incl.
  qualifier) join the base; base terms missing from the record leave the base.
  A contributed term deleted by hand comes back while its instance stays
  applied (spec: "merging the spfRules of all applied SPFM records"). A hand
  qualifier change counts as remove + add.
- **3c** Spec-literal subtraction instead of a recompute: start from the
  current record, drop terms whose rule is contributed only by removed
  instances (and is not in the base), then merge the new contributions. Keeps
  every hand edit; a loosened qualifier is not restored.

Recommendation: **3b**. A record is only recomputed when SPFM is applied at
that host or a contributing instance is removed; otherwise hand edits are not
touched.

### Q4 – "non-essential" and compliance modes
Context: D5 gives every SPF contribution entry `essential: OnApply`.
Consequences (strict): an SPF record that is changed (delete + add) or deleted
by a conflict never cascades; the instances stay applied. The template's own
`essential` on an SPFM record is ignored for the entry. If the SPF record is
deleted by a conflict (TXT, CNAME, ...), the contributions go with it.
Legacy question: today in legacy, a second SPFM template merging into the SPF
record deletes the old record (`_dc` of the first template, `essential: Always`
by default) and the cascade removes all records of the first template.
- **4a** Fix the cascade in legacy too: the SPF record's `_dc.essential` is
  `OnApply` in legacy as well (a plain bug fix: silent deletion of another
  template). Provenance (`spfRules`, recompute) stays strict-only. No legacy
  YAML case covers SPF ownership today; I would add one.
- **4b** Strict only; legacy unchanged.

Recommendation: **4a**.

### Q5 – return contract
- Recompute changes the record's data: the old record in `deleted_records`,
  the recomputed one in `new_records` (delete + add, as a merge today).
- Only the `_dc2` changes (contribution added/removed, data unchanged): in
  `final_records` only (#87 Q1).
- The recomputed term set equals the current one (only the order differs):
  the record is kept as it is, no delete + add.
- Last contribution removed and no base: the record is deleted.
- The recomputed record keeps the existing TTL (as a merge today).
- Non-multi-aware calls: no `_dc2`, no provenance; behaviour unchanged.

Recommendation: accept all six points.

### Q6 – change of the #75 test `d05_identical_spfm_unchanged_shared_multi_aware`
It expects the appended entry `{id: '2', ..., essential: Always}` and an input
record `v=spf1 include:a.example -all` with a plain entry. Under D5 + 2a the
`-all` would become a sentinel base on first touch. Proposed new case:
input `v=spf1 include:a.example ~all` with entry 1
`{..., essential: OnApply, spfRules: 'include:a.example'}`; expected `_dc2`:
entry 1 plus `{id: '2', providerId: example.net, serviceId: two, host: '',
essential: OnApply, spfRules: 'include:a.example'}`; `new_count: 0`,
`delete_count: 0`. Plus new tests: entry shape, sentinel base, hand edit (per
Q3), no cascade from a changed/deleted SPF record (strict, and legacy per Q4),
last contribution removed deletes the record, template `essential: Always`
on SPFM ignored.

Recommendation: change the case as proposed and add those tests.

### Q7 – #76 side effect
The recompute model very likely makes `d05_seq_spfm_reapply_same_rules` and
`d05_seq_spfm_reapply_changed_rules` (#76 known failures) pass: on re-apply the
SPF record is recomputed from the remaining contributions before the new rules
are merged, instead of returning None for a `_replace`d record. An expected
failure that passes fails the run.
- **7a** If they pass, remove #76's two entries in this PR and leave #76 to
  verify and close.
- **7b** Keep them; I would have to avoid fixing them here (not sensible with
  this model).

Recommendation: **7a**.

## Decisions / notes
- User rules: legacy is not bug-preserving (plain bug fixes in both modes);
  provenance via `_dc2` is standard-strict; decide nothing open on the user's
  behalf.

- R2 decided: the `_dc` -> `_dc2` conversion alone is not a `_dc2` change.
- The two-SPF-records side issue (legacy / non-multi-aware) was moved to #76 by the user.
