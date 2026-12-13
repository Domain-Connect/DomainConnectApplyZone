# Issue #74: RRset TTL reconciliation (draft-05 §10.2 step 8.b.i, plan #86, D4)

## Goal
Decision D4 (#86/#74): a rendered record that joins an existing RRset (same
owner name and type) surviving the apply takes that RRset's TTL (lowest of the
existing TTLs if they already differ). Existing records are never changed, so
the return value keeps its shape. Rendered records forming an RRset on their own
get the lowest of their TTLs. Adopting the existing TTL beats the TTL policy
(D3, #72). Mode split per the #85 tests: standard-strict only; the legacy
counterparts (`custom_caa_no_conflict_delete`, `duplicate_dont_skip_txt_case_diff`,
`multi_reapply_txt_with_multi_instance`, `txt_matching_mode_none`,
`txt_matching_mode_prefix`) pin today's behaviour.

Known failures to remove: the 18 entries tagged 74 in `test/known_failures.py`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree from target (e7ee6ff), plan file, draft PR #115 | done |
| 2 | Read D4, tests, code; uncommitted prototype to measure impact; collect design questions | done (answered) |
| 2b | Decisions recorded | done |
| 3 | Failing tests: 25 draft05 cases (identical kept per RR type, SPF, SRV, policy, missing ttl, case, _replace, shared) + 3 REDIR cases; 20 failed as expected | done |
| 4 | Implement `_rrset_key`, `_record_ttl`, `_reconcile_rrset_ttls` at the end of process_records (strict); `ttl_kept` for rebuilt SPF records (`_spf_recompute(kept=)`) | done |
| 5 | 18 known failures removed; pytest 1307 passed, 81 xfailed; unittest discover OK | done |
| 6 | Regression: legacy 2725/2725; strict diff exactly the 40 PRs / 90 links, TTL-only; recorded as overrides (2 existing #77 entries of PR 3721 got the #74 reason appended); re-run 2725/2725 both | done |
| 7 | CLAUDE.md, docstrings; merged target e2367bc (#63, clean; pytest 1393 passed, 62 xfailed; regression both 2725/2725); PR ready, CI, merge | done |

## Prototype (uncommitted; patch saved outside the repo)
At the end of `process_records`, standard-strict only, after sharing (#75), the
cascade and the SPF recompute (#77), before the deleted/final lists are built:
group the new records by RRset; if surviving zone records (no `_delete`/`_replace`)
of the RRset exist, the new records take their lowest TTL, else the lowest of
their own. SPF records rebuilt from an existing SPF record count as existing.
Result: all 18 #74 known failures pass, nothing else changes (1279 passed,
81 xfailed). Regression: legacy 2725/2725 OK; standard-strict 40 PRs / 90 links
fail, all TTL-only (see Q7).

## Design questions (answered, see Decisions)

D4 settles the main rule (new record adopts the surviving RRset's lowest TTL;
existing records never changed, return shape unchanged; new-only RRset gets
the lowest of its TTLs; existing TTL beats the policy). Open points:

**Q1. Modes.**
- (a) standard-strict only. The #85 legacy counterparts (`custom_caa_no_conflict_delete`,
  `duplicate_dont_skip_txt_case_diff`, `multi_reapply_txt_with_multi_instance`,
  `txt_matching_mode_none`, `txt_matching_mode_prefix`) keep today's TTLs.
- (b) both modes; the legacy counterparts are changed or removed.
Recommendation: (a). It changes TTL values users see, a deliberate draft-05
change rather than a bug fix, and the #85 tests already assume it.

**Q2. Which existing records "survive".** Zone records with no `_delete`/`_replace`
at the end of `process_records`, after identical-record sharing (#75), the
essential cascade and the SPF recompute (#77). That includes records kept as
identical (#75) and records reported as delete + add only because their `_dc2`
changed (#77 Q5(2)). Those keep their TTL and are not changed. Records of a
re-applied previous instance (`_replace`) and conflict-deleted records do not count.
Recommendation: as written.

**Q3. SPF records** (they are TXT, so they share the RRset with the other TXT records at the name).
- (a) An SPF record rebuilt from an existing SPF record (a merge into the
  existing record, or a #77 recompute, both delete + add with the existing TTL)
  counts as an existing member. It keeps its TTL, as #78's "a merge keeps the
  existing TTL" says, and new TXT records at that name adopt the lowest TTL of it
  and the other surviving TXT records. A newly created SPF record (no SPF record
  before) is a rendered record: it adopts the surviving TXT RRset's TTL, or the
  lowest TTL among the new TXT records at the name.
- (b) As (a), but the rebuilt SPF record also counts as rendered. It then adopts
  the lowest TTL of the other surviving TXT records, so its TTL can change.
- (c) As (a), but a newly created SPF record does not take part in the
  "new-only RRset gets the lowest" rule. It keeps its template/default (6000) TTL
  unless it joins a surviving RRset. This avoids 88 of the 90 regression
  differences (Q7), but leaves an RRset with differing TTLs.
Recommendation: (a).

**Q4. RRset identity.** Type plus owner name, both normalised (case-insensitive, as
in conflict detection). SRV also uses `service` and `protocol`, because the DNS
owner name is `_service._proto.name`. So SRV records at the same `name` with
different services are separate RRsets (regression PR 3965 has four of them;
they are not affected because all are at 3600). CNAME and APEXCNAME are single-record
already, since two at one name raise `InvalidData`. APEXCNAME is its own type,
not grouped with CNAME. REDIR301/302 pseudo records are grouped by type + name
like any other record. The A/TXT records expanded from `redirect_records` are
ordinary records. Custom types are grouped by their type name.
Recommendation: as written.

**Q5. TTL policy and clamp order.** Per record, the TTL is validated, clamped to
2^31-1 and moved by the policy first (#72, unchanged). Then the RRsets are
reconciled:
- joining a surviving RRset: the lowest existing TTL, used as is (not
  clamped, not moved by the policy; D4: beats the policy);
- new-only RRset: the lowest of the TTLs after the policy, so it stays within the policy.
Recommendation: as written.

**Q6. Existing records without a usable TTL.** A zone record's `ttl` is optional
and may be a non-integer string.
- (a) Ignore such records when taking the lowest. If no surviving member of the
  RRset has a TTL, the new records are treated as a new-only RRset and get the
  lowest of their own TTLs.
- (b) In that case the new records keep their own TTLs.
Recommendation: (a).

**Q7. Regression check (standard-strict pass) with the prototype.** 40 PRs / 90
links differ, all in TTL only. Legacy is 2725/2725 OK.
- 88 links: a new SPF record (SPFM default TTL 6000) at a host where the
  same template also adds TXT records at 3600 (82 links) or 300 (6 links). The
  SPF record now gets 3600/300 (the new-only RRset rule, Q3 a).
- 2 links (PR 3528 `postrail.cloud.mail-routing`, host '' and 'mail'): MX 10 and 20 at 3600 plus
  MX 30 at 300. All three now get 300.
- PRs: 989, 1132, 1359, 1381, 1462, 1678, 1753, 1879, 2033, 2035, 2345, 2420,
  2440, 2469, 2523, 2625, 2626, 2653, 2689, 2791, 2846, 2867, 2970, 2993, 3015,
  3024, 3036, 3099, 3159, 3214, 3273, 3343, 3350, 3392, 3528, 3721, 3767, 3792,
  3806, 3965.
Question: are these intended? May I record them in
`overrides.standard-strict.json` with `--add-to-override-result "#74 D4: RRset
TTL reconciliation"` (after the final implementation, re-checking that the
differences are still TTL-only)? Option (c) of Q3 would leave only the 2 MX
links. Recommendation: yes, record them.

**Planned extra tests after the decisions** (standard-strict YAML, one per RR
type where possible):
- a new record joins an RRset that survives because an identical record is
  kept (#75): A, AAAA, MX, NS, SRV, TXT, CAA. CNAME and APEXCNAME expect
  `InvalidData` (self-conflict).
- SPF: a new SPF record joining existing TXT; a merged SPF record keeping its TTL
  while a new TXT adopts it; the multi-aware recompute;
- SRV at the same name with different services are separate RRsets;
- an existing record without a TTL (Q6);
- the policy beats nothing on a new-only RRset (lowest after the policy, Q5).

## Decisions
- D4 (user, #74 comment): see Goal.
- User, 2026-12-13: all recommendations accepted, Q4 changed for REDIR.
- Q1 (a): standard-strict only.
- Q2: survivors = zone records without `_delete`/`_replace` after sharing,
  cascade and SPF recompute (incl. identical kept, `_dc2`-only re-adds).
- Q3 (a): an SPF record rebuilt from an existing one counts as existing
  (keeps its TTL); a newly created SPF record is rendered.
- Q4: type + normalised owner name; SRV adds service + protocol; APEXCNAME own
  type; custom by type name. REDIR301/302 records themselves have no TTL and
  form no RRset; the records expanded from `redirect_records` are grouped by
  their own type and name like any other record (they join existing RRsets and
  the template's own records of that type/name).
- Q5: per-record validate/clamp/policy first; joining a surviving RRset takes
  the lowest existing TTL as is; new-only RRset takes the lowest policied TTL.
- Q6 (a): existing records without a usable TTL are ignored; if none has one,
  the new records form a new-only RRset.
- Q7: record the 90 links / 40 PRs in overrides.standard-strict.json with
  `--add-to-override-result "#74 D4: RRset TTL reconciliation"` after
  re-checking they are TTL-only and limited to that list; anything else
  (other diff, other link, legacy failure) -> BLOCKED.
