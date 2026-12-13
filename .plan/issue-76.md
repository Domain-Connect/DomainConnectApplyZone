# Issue #76: SPFM re-apply loses the SPF record (+ two SPF records in one call)

Part of plan #86. Branch `fix/issue-76-spfm-reapply`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` (at 98b94e2).

## Goal
1. Verify the original issue (re-apply of an SPFM template in multi-aware mode
   deletes the SPF record) in all paths.
2. Fix the scope extension (last issue comment): two SPFM records at one host,
   applied in one call, write TWO SPF TXT records (RFC 7208 §4.5 permerror) in
   legacy and in standard-strict non-multi-aware calls. Templates PRs 1714,
   1478, 3721. #77 fixed only strict multi-aware.
3. The `_replace` -> None case of `process_spfm_record`, where still reachable.

User rule: legacy is not bug-preserving; two SPF records at one name is a
plain bug, so the fix goes into both modes.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done |
| 2 | Baseline: suite 950 passed / 167 xfailed; regression legacy 2725/2725, strict 2725/2725 OK (at 98b94e2) | done |
| 3 | Verify all paths; collect design questions | done; Q1-Q5 decided (all a) |
| 4 | Tests (failing first): 5 strict `d05_spfm_two_records_*`, 5 legacy process_records, 3 legacy sequence, `TestProcessSpfmReplaceRecord` (test_spf.py); 16 failing as expected | done |
| 5 | Implement: `process_spfm_record` merges into a `_replace` record and always returns it (both modes); `process_records` (non-provenance paths) joins the SPFM rules per host (`spfm_seen`) and keeps one SPF record; suite 965 passed / 167 xfailed | done |
| 6 | Regression check: strict 2725/2725 OK; legacy failed exactly on Templates PRs 1714, 1478, 3721 (intended); recorded as legacy overrides (pre-approved by the user); re-run legacy 2725/2725, strict 2725/2725 OK | done |
| 7 | Docs: CLAUDE.md SPFM rule, `process_spfm_record` docstring | done |
| 8 | Merged target (b16a133: #82, #67 follow-up; mechanical conflict in legacy/process_records_tests.yaml, both appended); suite 1009 passed / 161 xfailed; regression legacy 2725/2725, strict 2725/2725; PR ready, CI, merge | done |

## Verification (step 3), script run at 98b94e2
Template `[SPFM @ include:a.example]`, applied twice (ids 1, 2); and
`[SPFM @ include:a.example, SPFM @ include:b.example]` in one call, on an
empty zone and on a zone with `TXT @ "v=spf1 include:x.example -all"`.

| path | re-apply (issue body) | two SPFM, empty zone | two SPFM, existing SPF |
|---|---|---|---|
| legacy, not multi-aware | OK (record kept) | 2 records: `a ~all`, `b ~all` | 2 records: `a x -all`, `b x -all` |
| legacy, multi-aware | **BUG: SPF record lost** (`_replace` -> None) | 2 records | 2 records |
| strict, not multi-aware | OK | 2 records | 2 records |
| strict, multi-aware | OK (#77) | 1 record `a b ~all` | 1 record `a b x -all` |

- The original #76 bug is still live in **legacy multi-aware** re-apply.
- In standard-strict, `_replace` is only set by multi-aware re-apply, and
  strict multi-aware never calls `process_spfm_record` (it uses the #77
  provenance path). So the strict `_replace` -> None branch is unreachable
  from `process_records`; only a direct caller passing a `_replace`-flagged
  zone record can hit it.
- Cause of the two records: `process_spfm_record` only looks at
  `zone_records`, never at the SPF record created/merged earlier in the same
  call (`new_records`); the original record flagged `_delete` is merged again.

## Open questions
none

## Resolved – design decisions (were: BLOCKED – decision needed)

### Q1 – legacy multi-aware re-apply (original #76 bug)
The previous instance's SPF record is flagged `_replace` (deleted at the end);
`process_spfm_record` returns None when the rules are present (or for any
`_replace` record), so nothing replaces it. Legacy has no SPF provenance, so
the previous instance's rules cannot be told apart from others' rules.
- **1a (recommended)**: treat the `_replace` record as the existing SPF record:
  merge the rules into its data and always return a new record (even when the
  data is unchanged), owned (`_dc`) by the new instance; the `_replace` record
  goes to deleted as today. Result: SPF record kept (same data, new owner).
  Consequence: rules the previous instance contributed and the new one no
  longer has (changed spfRules) stay in the record in legacy (no provenance;
  strict multi-aware already drops them).
- 1b: ignore the `_replace` record and build from scratch (`<rules> ~all`).
  Drops the previous instance's old rules, but also drops pre-existing and
  other templates' rules that lived in the same record. Not recommended.

### Q2 – the strict `_replace` branch in `process_spfm_record`
Unreachable from `process_records` (see verification).
- **2a (recommended)**: same behaviour as Q1 in both modes (merge into the
  `_replace` record and return the record), so the function contract is the
  same for direct callers; a unit test covers it in both modes.
- 2b: leave it as is (returns None), document as unreachable.

### Q3 – two SPFM records at one host in one call (legacy, strict non-multi-aware): merge model
- **3a (recommended)**: one SPF record per host, computed like strict
  multi-aware: the rules of all SPFM records at that host in the call are
  joined in template order (de-duplicated) and merged once with the existing
  SPF record (`merge_spf_terms(existing, joined)`). Results:
  empty zone `v=spf1 include:a.example include:b.example ~all`; existing
  `v=spf1 include:a.example include:b.example include:x.example -all`.
  Identical to strict multi-aware output.
- 3b: sequential merge, each SPFM merges into the record produced by the
  previous one. Simpler, but the order becomes `b a ~all` / `b a x -all`
  (merge_spf_terms puts new terms first) and differs from strict multi-aware.
- 3c: raise InvalidData (template conflicts with itself). Breaks real
  templates (1714, 1478, 3721). Not recommended.
`~all`: appended once, only when no SPF record existed (as today); an existing
`all` term is kept.

### Q4 – TTL of the merged record
- **4a (recommended)**: as today and as strict multi-aware: an existing SPF
  record keeps its TTL; a new record takes the TTL of the FIRST SPFM record at
  that host. (#74/D4 may later change TTL choice for new RRsets; not done here.)
- 4b: lowest TTL of the SPFM records at that host (anticipates D4).

### Q5 – legacy multi-aware `_dc` of the merged record when the SPFM records differ in groupId
Legacy `_dc` is a single owner dict (strict keeps one `_dc2` entry per group).
- **5a (recommended)**: the `_dc` of the first SPFM record at that host
  (its groupId, if any). With Q1a a later group re-apply keeps the rules
  anyway (merge into the `_replace` record), so no rules are lost.
- 5b: omit `groupId` from `_dc` when the SPFM records at that host have
  different groupIds.

### Regression check – legacy overrides recorded (pre-approved by the user)
`--compliance-mode legacy --add-to-override-result`, 7 links in
`overrides.legacy.json`. Each failure was exactly two SPF TXT records at one
host becoming one merged record (Q3a/Q4a); no other link failed, strict green.
- https://github.com/Domain-Connect/Templates/pull/1714 `mailcore.uz.corporate-email`
  (example.com host '' twice with different params, host 'mail'):
  old `v=spf1 mx a:mail.mailcore.uz ~all` + `v=spf1 include:amazonses.com ~all` (ttl 6000);
  new `v=spf1 mx a:mail.mailcore.uz include:amazonses.com ~all` (ttl 6000).
- https://github.com/Domain-Connect/Templates/pull/1478 `trust1.io.product-review-ses`
  (herohostinger.email host '' and 'mails'):
  old `v=spf1 include:amazonses.com ~all` twice (ttl 3600); new once (ttl 3600).
- https://github.com/Domain-Connect/Templates/pull/3721 `kodaflow.dev.site`
  (example.com host '' and 'shop'):
  old `v=spf1 include:_spf.google.com ~all` + `v=spf1 include:spf.protection.outlook.com ~all` (ttl 6000);
  new `v=spf1 include:_spf.google.com include:spf.protection.outlook.com ~all` (ttl 6000).
  The `send` SPF record is unchanged.
Note: the merged record now sits in `new_records` at the position of the last
SPFM record of its host (the earlier one is replaced).

## Decisions
Decided by the user (all recommendations):
- **Q1 – 1a**: legacy multi-aware re-apply: the `_replace` record is the existing
  SPF record; merge into its data and always return a new record owned by the
  new instance; the `_replace` record is deleted.
- **Q2 – 2a**: same in both modes (process_spfm_record), unit test per mode.
- **Q3 – 3a**: one SPF record per host; rules of all SPFM records at the host
  joined in template order, de-duplicated, merged once with the existing record.
- **Q4 – 4a**: existing record keeps its TTL; a new record gets the first
  SPFM's TTL.
- **Q5 – 5a**: legacy multi-aware `_dc` is the first SPFM's `_dc` (incl. groupId).
