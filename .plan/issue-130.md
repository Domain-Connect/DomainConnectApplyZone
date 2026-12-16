# Issue #130: draft-05-only v2 API with created/deleted/changed; deprecate the legacy API

Branch `feat/issue-130-v2-api` (worktree `/home/vscode/wt-130`), base integration branch
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` at 5f26bd7 (release 5.0.0, #128).
Spec: the issue body. Regression-check cache copied from /workspaces.

## Steps
- [x] worktree, issue, CLAUDE.md, test/README.md, harness (`compliance_utils.py`)
- [x] feasibility of the mechanical derivation (scratch script, read-only, see below)
- [x] checkpoint 1: API proposal below; user answers recorded (section "Checkpoint 1 decisions")
- [x] TDD: Python API tests for v2 / deprecation (failing first)
- [x] engine: internal mode flag, `id` handling, pairing; v2 wrappers; old API back to 4.x signatures
- [x] harness: strict runs -> v2, legacy runs -> old API; new aug keys
- [x] migration of the strict augmentations + project-specific strict cases (generator script)
- [x] tracking / non-tracking differences list (approval item 1)
- [x] non-derivable cases list (approval item 2)
- [x] `tools/pr_regression_check` (legacy -> DomainConnect, strict -> DomainConnectV2), both passes
- [x] docs: README.adoc, CHANGELOG.md (5.0.0), Sphinx (`-W`, scratch venv), CLAUDE.md, test/README.md
- [x] PR #131 against the integration branch, CI green, not merged

## Checkpoint 1: API proposal (needs approval)

### Old API (legacy only, deprecated)
```python
DomainConnect(provider_id=None, service_id=None, template_path=None, template=None,
              redir_template_records=None)
DomainConnect.apply_template(zone_records, domain, host, params, group_ids=None, qs=None,
              sig=None, key=None, ignore_signature=False, multi_aware=False,
              unique_id=None, mode="sync")          # -> (new, deleted, final), as in 4.x
process_records(template_records, zone_records, domain, host, params, group_ids,
              multi_aware=False, multi_instance=False, provider_id=None, service_id=None,
              unique_id=None, redirect_records=None) # -> (new, deleted, final)
get_records_variables(template_records, group=None)
DomainConnectTemplates.get_variable_names(template, variables=None, group=None)
```
- Always the legacy engine path; no `compliance_mode`, `ttl_policy`, `understood_extensions`
  (so `crit` is checked against the built-in draft-05 names only).
- The 3-tuple is the legacy engine's own result, exactly as today with
  `compliance_mode="legacy"` (no conversion from the v2 result).
- `mode` (#65) stays on the old `apply_template` (Q2).
- `DeprecationWarning` (Q4).

### New API (draft-05 only)
```python
DomainConnectV2(provider_id=None, service_id=None, template_path=None, template=None,
                redir_template_records=None, ttl_policy=None, understood_extensions=None)
DomainConnectV2.apply_template(zone_records, domain, host, params, group_ids=None, qs=None,
                sig=None, key=None, ignore_signature=False, multi_aware=False,
                unique_id=None, mode="sync")       # -> ApplyResult
process_records_v2(template_records, zone_records, domain, host, params, group_ids=None,
                multi_aware=False, multi_instance=False, provider_id=None, service_id=None,
                unique_id=None, redirect_records=None, ttl_policy=None,
                understood_extensions=None)        # -> ApplyResult
get_records_variables_v2(template_records, group=None)
DomainConnectTemplates.get_variable_names_v2(template, variables=None, group=None)
```
- `DomainConnect` and `DomainConnectV2` share a private base class (template loading,
  `verify_sig`, `is_sig_required`, `prompt`, pre-flight checks); neither subclasses the other.
- One engine (today's `process_records` body as a private `_process_records(..., strict)`);
  the public functions are thin wrappers. No duplicated engine code.
- `is_active_record` / `get_active_records` (new in 5.0, not in 4.x) lose `compliance_mode`
  and become draft-05 only; the engine uses a private flag (Q5).

### Result dataclass (Q1)
```python
@dataclasses.dataclass
class ApplyResult:
    created: list   # records to add
    deleted: list   # records to remove (as received, with their client 'id')
    changed: list   # (before, after) tuples
    final: list     # final zone, as today's final_records
```
In `DomainConnectImpl.py`, exported from the package as `domainconnectzone.ApplyResult`.

### Record ids
- Optional `id` on input zone records (v2 only): must be a str (Q6). It is set aside before
  the engine runs (not lowercased, not compared by the identical-record rule) and put back
  on the record afterwards, so `deleted`, `before` and surviving `final` records keep it.
- `created` records never have an `id`.
- `after`: Q3.
- The old API does not handle `id` specially (unchanged 4.x behaviour: it is an ordinary
  field, lowercased and compared).

### Pairing algorithm (v2 wrapper, from the engine's new/deleted lists)
Key of a record = type (upper) + DNS owner name (`_owner_name`, SRV incl. `_service._proto`,
compared via `domain_name_key`).
1. **By id**: a new record with an `id` (only records re-reported because their `_dc2`
   changed have one) pairs with the deleted record with the same key and the same `id`.
2. **Ownership only**: a remaining new record equal to a remaining deleted record in every
   field not starting with `_` (TTL included; names/data compared as the engine normalises
   them) is a change (the issue's "a record whose only change is its ownership is a change";
   without ids this is how an ownership-only change is recognised).
3. **Unique key**: for each key with exactly one remaining deleted and one remaining new
   record (counted after steps 1-2), they are a change (if both have an id, only if equal).
4. Everything else: `deleted` / `created`.
Order: `created` and `deleted` keep the engine's order; `changed` follows the order of the
`before` records in the engine's deleted list.
- Internal flags `_delete` / `_replace` are removed from all v2 output records (Q7).

### Tests
- Strict augmentations: `new_count`/`delete_count` are replaced by
  `created: [rr...]`, `deleted: [rr...]`, `changed: [{before: rr, after: rr}...]`
  (counts are the list lengths). `rr` is a compliance-format record `{name, type, ttl, rdata}`
  (as `ownership` entries), carrying `_dc2` only when the entry has `ownership`
  (otherwise compared without `_` fields, the existing rule); the few entries that use
  library-model `zone_records`/`records` use library-model records here too.
- Derivation (mechanical, generator script committed under `.plan/`): input zone (aug
  `zone_records` or the compliance zone; for a sequence the expected final zone of the
  previous step) vs expected final zone (aug `records` or `expect.zone` + `ownership` +
  `extra_records`): multiset difference gives deleted/created, then steps 2-3 above
  (no ids in today's data). Ownership is compared only where both sides are known.
- Legacy runs (old API, 3-tuple): `new_count`/`delete_count` from the legacy override if
  given; otherwise, for cases without `skip_legacy`, `new = created + changed` and
  `deleted = deleted + changed` (counts). For `skip_legacy` cases whose strict entry had
  counts that the override did not change, the migration writes them into the override,
  so no legacy check is lost.
- Project-specific strict cases (old format, `expect.new_count`/`delete_count`) get
  `expect.created/deleted/changed` the same way; their legacy twins are unchanged.

### Feasibility (scratch run of the derivation on today's data)
Success runs: 1068 derivable (534 with today's counts: all 534 agree with the derived
lists, `created+changed == new_count`, `deleted+changed == delete_count`; 534 without
counts), 91 without an expected zone (only `contains`/`spf_terms`), 108 sequence steps
after such a step (input zone unknown). None of the 199 non-derivable runs has counts today;
they get no created/deleted/changed expectation (list follows at approval item 2).
Tracking/non-tracking differences found so far: 9 (`d05_identical_unowned_sentinel_*`:
tracking = 1 change, the sentinel/owner added to the kept record; non-tracking = nothing).
Intended (#75/#77 Q5(2)). Full list after migration.

### Open questions for checkpoint 1
- Q1 Dataclass name/module: `ApplyResult` in `DomainConnectImpl.py` (rec.) or a new
  module `result.py`; other name (`ApplyTemplateResult`, `ZoneChanges`)?
- Q2 Old `apply_template`: keep `mode` (rec.; it is not in the issue's removal list, applies
  in both modes, and the regression tool passes it) or remove it (strict 4.x signature)?
- Q3 `after` of a change gets the `before` record's `id`: (a) always (rec.; the caller
  updates the record in place by id), (b) only for ownership-only changes, (c) never.
- Q4 DeprecationWarning: (a) in `DomainConnect.__init__`, `process_records`,
  `get_records_variables`, `get_variable_names` (rec.; one warning per object, not per
  apply), (b) also in `DomainConnect.apply_template`. Wording (rec.):
  "DomainConnect is deprecated: it implements the pre-draft-05 (legacy) behaviour. Use
  DomainConnectV2 (draft-05)." and likewise "process_records is deprecated ... use
  process_records_v2".
- Q5 `is_active_record` / `get_active_records`: (a) draft-05 only, no parameter (rec.),
  (b) keep `compliance_mode` there, (c) make them private.
- Q6 Invalid `id`: a non-str `id` or two input records with the same `id` raise
  `InvalidData` (rec.) / `ValueError` / not checked.
- Q7 v2 output without `_delete`/`_replace` flags (rec.) or keep them as today.
- Q8 `created` for ownership-only changes: they are only in `changed` (rec., follows the
  issue), never in `created`/`deleted`.
- Q9 Remove the constants `COMPLIANCE_*`, `DEFAULT_COMPLIANCE_MODE`, `check_compliance_mode`
  from `checks.py` (rec.; nothing public takes a mode any more) or keep them for callers.

## Checkpoint 1 decisions (user, 2026-12-15)
- Q1: `ApplyResult` in a new module `domainconnectzone/result.py`, exported from the package.
- Q2: `mode` removed from the old `apply_template` (strict 4.x signature). The old API behaves
  like 4.x: no syncBlock check at all; signature rule of 4.x (a signature is required when the
  template has syncPubKeyDomain, unless ignore_signature). v2 keeps `mode` with the #65
  behaviour. Legacy tests/overrides for syncBlock/mode change: listed below (pre-merge approval).
  Assumption (to confirm at pre-merge): the other both-mode pre-flight checks stay in the old
  API (templateSpecVersion #64, crit #63, syncPubKeyDomain format #80 before verification,
  key-label #83 in verify_sig); only `mode`/syncBlock and the async signature rule go.
- Q3: `after` always gets the `before` record's `id`.
- Q4: DeprecationWarning in `DomainConnect.__init__`, `process_records`,
  `get_records_variables`, `get_variable_names`, with the proposed wording.
- Q5: `is_active_record` / `get_active_records` draft-05 only, no mode parameter.
- Q6: invalid `id` (non-str or duplicate) raises `InvalidData` before anything is changed.
- Q7: no `_delete`/`_replace` flags in v2 output.
- Q8: ownership-only changes only in `changed`.
- Q9: `COMPLIANCE_*`, `DEFAULT_COMPLIANCE_MODE`, `check_compliance_mode` removed.
- Q10: pairing algorithm and augmentation format approved as written.
- Q11: the 199 non-derivable runs get no created/deleted/changed expectation; they keep checking
  zone/contains/spf_terms. Listed below.

## Pre-merge approval list
Status: tests 5349 passed; tool tests 38 passed; regression check legacy 2789/2789, standard-strict 2789/2789; Sphinx `-E -W` clean.
Migration: 534 runs whose existing counts agree with the derived lists, 480 runs without counts that were derived, 0 mismatches, 199 non-derivable, 54 pending.

1. **Tracking / non-tracking differences.** Only the 9 `d05_identical_unowned_sentinel_*` cases differ: tracking 0/0/1 (created/deleted/changed), non-tracking 0/0/0. The tracking run adds the `preExisting` sentinel and the new owner to `_dc2`, which is an ownership change (#75, #77 Q5(2)). Assessment: intended. Recommendation: approve.
2. **Non-derivable runs.** See `.plan/issue-130-nonderivable.md`.
   - Part 1: 199 runs with no expected final zone. They have no created/deleted/changed expectation and still check zone/contains/spf_terms.
   - Part 2: 54 tracking runs (`.plan/issue-130-pending.txt`). Their ownership-only changes cannot be derived, because the aug has no `ownership` data. These runs were selected because the derived expectation failed against v2; they get no expectation.
   - Part 3: one old-format case, `d05_dc2_conflict_removes_only_that_instance_legacy_dc` (`records: null`). It keeps its counts.
   - These are waiting for the resolver agent. The format is ready: `created`/`deleted`/`changed` (+ `zone`) in an aug entry, step or run section.
3. **Q2 legacy changes.** The deprecated API has no `mode` and no syncBlock check.
   - Legacy overrides (`legacy/draft05_apply_template_tests.override.yaml`): `d05_at_syncblock_mode_default` and `d05_at_syncblock_mode_sync` now succeed; `d05_at_sig_mode_async_missing` raises `InvalidSignature`; `d05_at_pubkey_domain_invalid_async_no_sig` raises `InvalidTemplate`.
   - Python: `ApplyModeTests` is v2-only, and the legacy async subchecks of `SyncPubKeyDomainTests` were removed.
4. **Assumption: legacy keeps the newer pre-flight checks.** The deprecated `apply_template` still checks `templateSpecVersion` (#64), `crit` (with no understood extensions) and the `syncPubKeyDomain` format. These checks apply in both modes in 4.x+#90, so this keeps the behaviour. The alternative is a strict 4.x (no checks).
5. **Generator fix.** The owner key in the derivation now uses IDNA A-labels (#79) and the SRV protocol without `_` (#73), as documented. Before the fix, 22 IDN/SRV runs got wrong expectations. Nothing was changed to fit the implementation.
6. **Regression tool.** In the strict pass, v2 `deleted` plus each `changed` before are compared as deleted records with `_delete: 1` added, and `created` plus each after as new records. Both passes are green.
7. **`compliance/README.md`** still describes this library's harness with `compliance_mode`. It was not updated because `compliance/` must stay unchanged. Should it get a follow-up?
8. **Caller's records.** The strict engine no longer uppercases `type` on the caller's zone records, because it works on a copy (v2 only; legacy unchanged).

## Round 2: user decisions on the approval list (relayed 2026-12-15)
Approved: items 1, 3, 4, 5, 6, 8 (numbering of the coordinator: Q1, Q3, Q4, Q5, Q6, Q8).

- [x] **QA results (Q2).** 254 resolved rows put in unchanged (`.plan/issue-130-integrate-resolved.py`; P3-1 by hand in the old-format file). Where the entry uses library records (`zone_records`/`records`) a row's record is written in that form (same record by the README rules + TTL, e.g. its trailing dot). No row failed against v2. Harness: compliance created/deleted/changed and an augmentation `zone` are compared by the README comparison rules (SPF terms as a set, names/targets normalised) plus TTL and ownership; before, two runs failed only on SPF term order and one on a trailing dot.
- [x] **Legacy runs failing on the newly derived counts (stop item, NEW).** 4 compliance apply cases, tracking run: `d05_identical_spfm_unchanged_kept`, `d05_spfm_exp_same_unchanged`, `d05_spfm_least_restrictive_existing_kept`, `d05_spfm_normalised_duplicate_unchanged`. v2 reports the SPF record as an ownership-only change; the deprecated API returns nothing (0/0). Done provisionally: `skip_legacy` + legacy override with today's legacy counts 0/0 for both runs (`legacy/draft05_process_records_tests.override.yaml`). Needs approval.
- [x] **Run 80 (A).** TDD: the moved case `d05_multi_group_reapply_several_instances` (now project-specific) expects, after step 3: zone = g "new" (instance 9); deleted k1, k2, g1, g2; created g; changed none. Failed, then v2 engine: a group apply with several previous instances is not a group re-apply (all previous instances removed entirely). No other test changed; legacy unchanged. Docs: README.adoc, CLAUDE.md, CHANGELOG, docstrings.
- [x] **Comment B.** template_multi_aware_reapply (moved): comment and its legacy reason corrected (the A record belongs to id2 only, §10.1).
- [x] **C / one definition per template.** 35 cases moved out of compliance (list: `.plan/issue-130-moved.json`, script `.plan/issue-130-move-out.py`): the redirect case and 34 sequences whose steps redefine a template. Old format: `standard-strict/process_records_sequence_tests.yaml` (new, 46 runs), `standard-strict/process_records_tests.yaml` (+2); legacy overrides to `legacy/process_records_sequence_tests.yaml` (+44), `legacy/process_records_tests.yaml` (+2). A `both` case became `<id>__tracking` / `<id>__non_tracking`; apply_template steps became process_records calls with the template's records (same ids, unique_id, multiInstance). The 2 runs of `d05_seq_group_spf_shared_term_two_groups` (no override) have no legacy run any more (old-format strict cases run strict only). `compliance/apply_sequence/apply_template_tests.yaml` and `process_records_tests.yaml` became empty and were removed with their augmentation/override files.
- [x] **Format reshape.** apply_sequence cases: `input.templates`; steps only `template_ref` (schema forbids `template` in steps). Conversion `.plan/issue-130-case-templates.py` (re-parse check: every step resolves to the same template), legacy override steps too. Meta test `test_case_templates` (unique ids per case, no vendored clash, no `template` in steps / override steps); `test_template_refs` resolves case templates first. Ref matching: ids exactly as written; uniqueness/clash case-insensitive.
- [x] **Q7.** `compliance/README.md` had no harness section (my item 7 was wrong); what was stale were the pointers in the augmentation/override headers ("section This library's harness"), now `test/README.md`. compliance/README.md documents the new format and the one-definition rule.
- Fixed on the way: the migration had dropped the comment headers of 19 augmentation/override files (file truncated before read); restored from 5f26bd7.

## Round 2 answers (user, relayed 2026-12-15)
- Q1 (a): keep the legacy overrides that pin today's legacy result 0/0 for the 4 SPF cases.
- Q2: the README-rule comparison of created/deleted/changed and augmentation `zone` is approved.
- Q3 (a): accepted: no legacy run for `d05_seq_group_spf_shared_term_two_groups` (moved, strict only).
- Merge: by the orchestrator after the user's go; not by this agent.

## Round 3 (relayed 2026-12-16)

- **Naming** (user): the draft-05 API lives in the module `domainconnectzone.v2` under the
  unchanged names `DomainConnect`, `process_records`, `get_records_variables`,
  `DomainConnectTemplates` (subclass; only `get_variable_names` differs) and `ApplyResult`. No
  `DomainConnectV2` / `*_v2` names, no aliases. The package keeps the deprecated 4.7.2 names;
  the warnings point to `domainconnectzone.v2.*`. `ApplyResult` is no longer exported from the
  package top level; `InvalidGroupId` stays there. Side fix: `validate_template` no longer emits
  a DeprecationWarning (it called the deprecated `get_variable_names`).
- **Docs from the v4.7.2 view** (user): README.adoc, CHANGELOG 5.0.0, Sphinx, docstrings
  rewritten; no mode-switch talk; the CHANGELOG lists compare against v4.7.2 only (probe results
  against the v4.7.2 tag). CLAUDE.md keeps history, fixes wrong statements.
- **Signatures take the full query string** (user): v2 `apply_template(..., query_string, ...)`
  and `verify_sig(query_string, ignore_signature=False)`; split by
  `qsutil._split_signed_query_string`. Edge cases (user decisions 2026-12-16): `sig`/`key`
  twice -> `InvalidSignature` (even if equal); names matched after percent-decoding, `key` value
  percent-decoded, `sig` raw; malformed name escape -> `InvalidData`. Compliance format/schema:
  only `query_string` (mechanical conversion `qs&sig=..&key=..`); the harness splits it for the
  legacy runs (`harness_utils.signature_kwargs`), verify_signature cases run v2 and legacy.
  `d05_sig_form_decoded` kept as converted (literal spaces), for the QA agent.
- Next (other agent): QA review/annotation and split of the compliance files; then re-split the
  augmentation/override files to match.

## Round 4: QA-reviewed compliance suite (relayed 2026-12-16)

- compliance/ replaced by the QA tree (/home/vscode/qa-review/compliance): topic files, every
  case with `# Spec:` / `# QA:` comments, tags `should` and `async`. Augmentation and legacy
  override files re-split one per compliance file, `<dir>.<base>.augmentation.yaml` /
  `<dir>.<base>.override.yaml` (`.plan/issue-130-qa-split.py`; entries copied as text,
  own `binding:` only where it differs from the file's). Meta test `test_file_layout`.
- Deleted (QA): template_apply_sig_verified, d05_sig_form_decoded, duplicate_skip_txt_case_diff.
- Moved to the project-specific suites with their original expectations: the apply cases
  d05_idn_domain_param_single_label_rejected, d05_idn_domain_param_numeric_tld_rejected,
  d05_ttl_redir_records_negative, exception_redir301_missing_redirect_records (QA) and
  d05_rrset_ttl_redir_rendered_with_template_a (user decision B, provider A 127.0.0.1 kept;
  `.plan/issue-130-move-redir-a.py`) -> standard-strict/process_records_tests.yaml plus legacy
  twins; d05_vt_redirect_domain_single_label, d05_vt_redirect_domain_numeric_tld,
  d05_vt_pubkey_domain_underscore_single_label_rest -> standard-strict/draft05_validate_template_tests.yaml;
  d05_pubkey_unsupported_algorithm -> standard-strict/draft05_public_key_tests.yaml (new).
- Library (TDD, both APIs):
  - Q11: check_sync_pub_key_domain / check_sync_redirect_domain lowercase a str value before
    the check (call sites only; is_valid_domain_name stays strict).
  - Q14: check_record_types (checks.py), called by _process_records after the record crit
    check, on every template record: a type that is not a dc-record-type -> InvalidTemplate
    (lowercase `txt`; `!INVALID` was TypeError).
- User decisions on the stop:
  - A: the QA-corrected TXT cases (duplicate_skip_txt, duplicate_skip_txt_at_vs_empty,
    duplicate_dont_skip_txt_case_diff) stay; issue #133 (template TXT data is presentation
    format). Strict runs in KNOWN_FAILURES (#133); legacy runs: skip_legacy + legacy override
    with today's legacy result, reason "Known failure until #133 ..."
    (`.plan/issue-130-txt-known-failure.py`).
  - B: d05_rrset_ttl_redir_rendered_with_template_a moved out (above).
  - C: stale augmentation lists of d05_srv_replaces_same_owner_case and the three d05_at_sig /
    pubkey_domain_underscore_valid cases updated mechanically to the corrected inputs.
- Banners that no longer fit removed (TXT at the top of apply/host_rendering.yaml, duplicated
  banners in apply/groups.yaml and apply_sequence/reapply_and_ownership.yaml).
