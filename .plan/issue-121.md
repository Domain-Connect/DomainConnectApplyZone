# Issue #121: implementation-agnostic compliance suite

Branch `feat/issue-121-compliance-suite`, worktree `/home/vscode/wt-121`,
based on `spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` @ 2e6a60c.
PR target: the same integration branch.

## Status

- [x] Setup, study of harnesses, YAML suites and DomainConnectProxy dns_transformer
- [x] Baseline: `pytest test/` 2203 passed; `unittest discover ./test` Ran 2203, OK.
      `KNOWN_FAILURES` is empty. Test ids saved for the parity check.
- [x] Checkpoint 1: format proposal approved with the answers below
- [x] Extraction script `tools/extract_compliance_121.py` (one-off), generated `compliance/`, augmentations, legacy overrides
- [x] Harness rewrite (`test/compliance_utils.py`, all YAML harnesses) + meta tests (`test/test_compliance_meta.py`)
- [x] Parity check (superseded by the final numbers below): before 2203 tests, all pass; after 5320 tests, all pass (pytest and unittest discover).
      Every old id is still there (1114 unchanged ids) or mapped (1089: 1036 suffix
      `__tracking`/`__non_tracking` of the mode the case was written for, 53 moved to
      `ProcessRecordsSequenceTests`/`LegacyProcessRecordsSequenceTests` as rebuilt sequences);
      0 missing; 3117 extra ids (other mode of `both` cases, legacy runs of compliance cases).
      Mapping: `.plan/issue-121-lists.md` section F, raw: `.plan/issue-121-parity.json`.
- [x] README in `compliance/`, CLAUDE.md test layout + standing rule, test/README.md
- [x] Checkpoint 2: lists A, B, C approved; Q12 (a); Q13 changed (see answers below)
- [x] Q12: placeholders `providerName: Provider Example`, `serviceName: Test` added to every
      synthesised template (process_records-derived apply cases, original sequence steps and rebuilt
      steps); extraction re-run, same numbers, 5320 tests pass
- [x] Q13/Q14/Q15: all five template files `git mv`ed to `compliance/templates/` (one copy);
      `test_DomainConnect.py` and `TEMPLATE_DIR` point there; `test/test_definitions/templates/` keeps
      only `template.schema`. Cases that loaded a file use `input.template_ref: {providerId, serviceId}`
      (ids as in the file); the mixed-case ids of `template_apply_case_insensitive` stay in the
      augmentation (`inputs.provider_id/service_id`). Schema: exactly one of `template`/`template_ref`.
      New meta test `test_template_refs`. README, CLAUDE.md, test/README.md updated.
- [x] Extraction script deleted (last version in commit before the removal commit).
- [x] Full run: `pytest test/` 5321 passed; `unittest discover ./test` Ran 5321, OK.
      Parity: before 2203 (all pass), after 5321 (all pass); 1114 same id, 1089 mapped
      (1036 suffix, 53 moved to sequence classes), 0 missing, 3118 extra.
- [ ] PR opened, NOT merged: waiting for user review (PR and format details)

## User decisions recorded

- Issue body (2026-12) is the spec.
- **Apply `mode` (sync/async) cases and `syncBlock` cases stay in the compliance set**
  (relayed by the orchestrator; issue body updated accordingly).

## Checkpoint 1 answers (user, relayed)

- Q1: one compliance `apply` suite type; the augmentation names the library entry point (`binding`).
- Q2 (changed): a `both` case runs twice in this library; BOTH runs get suffixed ids
  (`__tracking`, `__non_tracking`), no bare old id. The parity check maps each old id
  to the suffixed id of the mode the case was written for; list mapping + extra ids.
- Q3: rebuild stored-ownership cases as `apply_sequence` under the same id where the
  library exactly reproduces the stored input zone incl. `_dc2`; the rest stay
  project-specific. List for approval.
- Q4: placeholders `providerId: provider.example`, `serviceId: test` OK.
- Q5: compliance zone holds only the REDIR pseudo-record; backing A/AAAA in the augmentation.
- Q6: compliance compares SPF as `v=spf1` + term set; library harness exact;
  `contains` and `spf_terms` stay compliance expectation keys.
- Q7: TTL mismatch is a warning in compliance; this library's harness fails on it.
- Q8: d05_at_pubkey_domain_invalid_ignore_signature project-specific;
  template_apply_ignore_sig, template_apply_case_insensitive in compliance with
  `mode: async`, augmentation keeps `ignore_signature` in sync mode.
- Q9 (changed): (i) export the trailing-dot cases; the augmentation overrides the
  library input value (original data with the dot). (ii) fill the final zone from
  today's result for the three count-only cases; no approval stop, list them here.
- Q10: first project-specific list OK; the two TypeError cases exported as
  `outcome: error`, `TypeError` in the augmentation.
- Q11: keep file loading via augmentation provider_id/service_id. A meta check
  "inline template == file content" may be proposed at the next checkpoint.
- Next stops before merge: project-specific list with reasons, rebuilt-sequence list
  (Q3), skip_legacy/legacy-entry list.

## Inventory (standard-strict, case counts)

| file | suite_type | cases | notes |
|---|---|---|---|
| process_records_tests.yaml | process_records | 291 | 5 with `_dc2` input, 1 with `_dc` input, 2 `TypeError` |
| process_records_apexcname_tests.yaml | process_records | 8 | APEXCNAME |
| process_records_redir_tests.yaml | process_records | 10 | 9 use `redirect_records` |
| draft05_process_records_tests.yaml | process_records | 759 | 42 `ttl_policy`, 2 `understood_extensions`, 52 `_dc2` input, 3 `_dc` input, 3 counts-only (`records: null` / absent) |
| apply_template_tests.yaml | apply_template | 12 | all load template files; 2 `ignore_signature`; 2 `_dc2` input |
| draft05_apply_template_tests.yaml | apply_template | 40 | 39 inline template; 2 `ttl_policy`; 2 `understood_extensions`; 1 `ignore_signature`; 1 random id |
| draft05_process_records_sequence_tests.yaml | process_records_sequence | 13 | step expectations: `records` 6, `contains` 4, `spf_terms` 13 |
| draft05_validate_template_tests.yaml | validate_template | 571 | 11 with `understood_extensions` |
| draft05_verify_signature_tests.yaml | verify_signature | 24 | already implementation-agnostic |
| draft05_public_key_tests.yaml | public_key | 18 | already implementation-agnostic |
| draft05_template_variables_tests.yaml | template_variables | 20 | not exported (issue) |
| draft05_query_string_tests.yaml | query_string | 22 | not exported (issue) |

Legacy set: 99 cases (75 process_records, 4 apply_template, 1+1 process_records, 4 sequence, 14 template_variables).

## DomainConnectProxy dns_transformer: gaps (beyond pawel-kow/DomainConnectProxy#127)

Needs `pydantic` and `jsonschema`; will run in a scratch venv with `python -I`, not the repo venv.

New gap found, to be worked around in the local config override (not reported upstream):

- **Target names are treated as relative.** `to_fqdn` appends the origin to any
  value without a trailing dot. In this library's zone model, CNAME/MX/SRV/NS data
  are absolute names *without* a trailing dot (`bar.foo.com`, `abc`), so `to_fqdn`
  gives `bar.foo.com.foo.com.`. The override uses `add_trailing_dot` for targets
  (and `to_fqdn` only for owner names, where `@`/relative names are correct).
- Consequence for round-trips: a library zone record whose data already has a
  trailing dot (e.g. `data: "bar.com."`, process_records_tests.yaml) maps to the
  same compliance rdata as `bar.com`. Converting back gives `bar.com`. Such cases
  are lossy; the extraction will detect and list them (see Q9).

## Format proposal (checkpoint 1)

### Layout

```
compliance/
  README.md
  schema/compliance-suite.schema.json     # one JSON schema, oneOf per suite_type
  apply/                                  # single applies
    process_records_tests.yaml
    process_records_apexcname_tests.yaml
    process_records_redir_tests.yaml
    draft05_process_records_tests.yaml
    apply_template_tests.yaml
    draft05_apply_template_tests.yaml
  apply_sequence/draft05_process_records_sequence_tests.yaml
  validate_template/draft05_validate_template_tests.yaml
  verify_signature/draft05_verify_signature_tests.yaml
  public_key/draft05_public_key_tests.yaml
test/test_definitions/
  standard-strict/<same file name>.yaml   # suite_type: augmentation  (+ remaining project-specific cases in today's format)
  legacy/<same file name>.yaml            # suite_type: legacy_override (+ remaining legacy twins of project-specific cases, today's format)
```

File names are kept so ids stay grouped as today.

### Compliance case, suite_type `apply` (from process_records and apply_template)

```yaml
version: "1.0"
suite_type: apply
description: ...
tests:
  - id: cname_delete                  # unchanged id
    description: ...
    kind: both                        # tracking | non-tracking | both
    tags: [apexcname]                 # feature tags, see below; may be absent
    input:
      domain: example.com
      host: ""                        # absent / "" = apex
      params: {IP: 192.0.2.1}
      group_ids: [g1]                 # optional
      mode: sync                      # optional: sync | async
      qs: "..."; sig: "..."; key: _dck1   # optional, signature flow
      dns: {"_dck1.example.net": [["p=1,a=RS256,d=..."]]}  # optional TXT answers
      template:                       # inline Domain Connect template JSON
        providerId: provider.example  # synthesised when the source case had none (Q4)
        serviceId: test
        multiInstance: true           # from multi_instance
        records: [ ...template records, unchanged... ]
      zone:                           # zone before the apply
        - {name: www.example.com., type: CNAME, ttl: 600, rdata: target.example.net.}
    expect:
      outcome: success                # success | error
      zone: [ ...final zone, unordered set... ]   # success only
```

Records are `{name, type, ttl, rdata}`:
- `name`: FQDN with trailing dot.
- `rdata`: presentation format. TXT as quoted character-strings, split at 255.
  MX `10 mx.example.net.`, SRV `prio weight port target.`, owner `_sip._tcp.host.example.com.`.
- Pseudo-types: `{type: APEXCNAME, rdata: target.}` tag `apexcname`;
  `{type: REDIR301|REDIR302, rdata: http://...}` (no ttl) tag `redirect`.
- `ttl` optional (absent for REDIR, as in today's data).

Tags (proposal): `apexcname`, `redirect`, `spfm`, `signature` (needs sig/dns), `multi-instance`.
Kind: set by running each case with multi_aware false and true in this library.

### apply_sequence

```yaml
  - id: ...
    kind: tracking
    input:
      domain: example.com
      zone: [...]
      steps:
        - template: {...}
          host: ""; params: {}; group_ids: []
          expect: {outcome: success, zone: [...]}      # or outcome: error (zone unchanged implied)
```

### validate_template, verify_signature, public_key

Unchanged content (already implementation-agnostic), only moved, with `tags` where useful.
`validate_template` keeps `expect.valid`; `verify_signature` `expect.valid`; `public_key` `expect.key`.

### Comparison rules (README)

- Owner names and domain names inside RDATA: case-insensitive, IDNA A-label form, trailing dot.
- TXT: concatenation of the character-strings (split points don't matter).
- A/AAAA: canonical address form. MX/SRV: numbers as integers. Custom types: whitespace-normalised exact.
- SPF (TXT `v=spf1 ...`): see Q6.
- TTL mismatch: warning for third-party runners.

### Strict augmentation (`test/test_definitions/standard-strict/<file>.yaml`)

```yaml
version: "1.0"
suite_type: augmentation
compliance: apply/process_records_tests.yaml   # relative to compliance/
binding: process_records                       # or apply_template (library entry point)
tests:
  cname_delete: {}
  exception_x: {exception: InvalidData}
  multi_x:
    inputs: {unique_id: id1, provider_id: ..., service_id: ..., ignore_signature: true, redirect_records: [...]}
    new_count: 1
    delete_count: 0
    ownership:                    # library-model fields of final records, matched by (name, type, rdata)
      - {name: example.com., type: TXT, rdata: '"foo"', _dc2: [...]}
    extra_records: [...]          # library-only final records, e.g. redirect backing A/AAAA (Q5)
    tracking: {new_count: .., ownership: [...]}      # per-mode parts for `both` cases
    non-tracking: {new_count: ..}
    skip_legacy: true
    steps: [{...}, {...}]         # per-step augmentation for sequences
```

The harness converts the compliance zone to the library model (own converter in
`harness_utils.py`, not the proxy), merges the augmentation, runs the binding, and
compares the converted final zone with `expect.zone`, plus counts/ownership.

### Legacy override (`test/test_definitions/legacy/<file>.yaml`)

```yaml
suite_type: legacy_override
compliance: apply/process_records_tests.yaml
tests:
  srv_xyz:
    # Legacy behaviour. Under draft-05 (#NN) instead: <reason>
    expect: {zone: [...]}            # only the fields that differ (compliance part)
    augmentation: {new_count: 2, ownership: [... _dc ...]}   # only the fields that differ
```

Merge is a shallow per-key override of `expect` and of the augmentation (per step for sequences).

### Meta tests

- every compliance id has exactly one augmentation entry, no orphan augmentation entries;
- `skip_legacy: true` ⇔ a legacy_override entry exists;
- all compliance files validate against the JSON schema;
- every case has `kind` (apply/apply_sequence) and allowed tags.

## Open questions (WAITING)

Q1. **Suite types for single applies.** Options: (a) one type `apply` for both
process_records and apply_template origins, library entry point named in the
augmentation file (`binding`); (b) keep `process_records` / `apply_template` as
compliance suite types. Recommendation: (a), a third-party runner has one entry
point "apply a template to a zone"; the library still calls the same function as today.

Q2. **`both` cases in this library's harness.** Run once (in the mode the case was
written for, keeping today's id) or twice (second run under a new id, e.g.
`test_<id>__tracking`)? Recommendation: twice; today's ids keep today's mode, so
the parity check compares those, and the extra ids are listed separately.

Q3. **Stored ownership input (`_dc2`/`_dc` in input zones; ~63 strict cases).** Options:
(a) automatically reconstruct prior apply steps from the `_dc2` entries (one step
per instance, template records rebuilt from the owned records, `preExisting`
sentinel → plain pre-existing record, `spfTerms` → SPFM step), turn the case into
an `apply_sequence` case under the same id, and accept it only if this library
reproduces the stored input zone (incl. `_dc2`) from the steps; the rest stay
project-specific; (b) keep all of them project-specific.
Recommendation: (a). The reconstructed list (and the rejected ones) comes to you
for approval with the other lists.

Q4. **Synthetic providerId/serviceId.** process_records cases often have none, but an
inline template needs them. Proposal: `providerId: provider.example`,
`serviceId: test`; the library harness passes `provider_id`/`service_id` only from
the augmentation (i.e. as today) in the case's own mode. OK?

Q5. **Redirect backing records.** REDIR301/302 make this library add the provider's
backing A/AAAA records (`redirect_records`, fixed 127.0.0.1 / ::1 in
apply_template). They are provider policy. Options: (a) compliance zone has only
the REDIR pseudo-record; the backing records go to augmentation `extra_records`
(+ `inputs.redirect_records`); (b) keep them in the compliance zone (tag
`redirect` lets runners skip). Recommendation: (a).

Q6. **SPF records and partial expectations.** Today process_records compares SPF
TXT exactly (library order: new terms prepended); the sequence suite compares
term sets (`spf_terms`) and uses `contains` (subset).
(a) Compliance compares a `v=spf1` TXT record as `v=spf1` + term set; the library
harness keeps exact comparison (stricter, as today). For sequence steps with only
`spf_terms`/`contains`, fill `expect.zone` with today's full result (new
assertions, listed for approval).
(b) Same comparison, but keep `contains` and `spf_terms` as compliance expectation keys.
Recommendation: (a) for comparison; (b) for the sequence steps, since filling a
full zone adds assertions the authors did not write.

Q7. **TTL in this library's harness.** Third-party runners: TTL mismatch = warning.
This library's harness: keep TTL an error as today (keeps meaning; parity)?
Recommendation: yes, error in the library harness.

Q8. **`ignore_signature` cases** (template_apply_ignore_sig,
template_apply_case_insensitive, d05_at_pubkey_domain_invalid_ignore_signature).
In compliance alone they would be wrong (sync apply of a template with
`syncPubKeyDomain` and no signature must fail). Options: (a) project-specific;
(b) compliance with `mode: async`, augmentation keeps `ignore_signature: true` in
sync mode for the library (changes the compliance meaning slightly);
(c) compliance with a test-hook field `ignore_signature` + tag `ignore-signature`.
Recommendation: (a) for d05_at_pubkey_domain_invalid_ignore_signature (it is about
the library flag), (b) for the two others.

Q9. **Lossy conversions.** (i) library data with a trailing dot (`bar.com.`) vs without
(see gaps); (ii) counts-only cases without a final zone
(d05_multi_group_empty_id_applies_all_types, d05_dc2_conflict_removes_only_that_instance_legacy_dc,
d05_spfm_uppercase_version_recognised). Proposal: (i) keep the trailing-dot cases
project-specific if the round-trip changes the library input; (ii) fill
`expect.zone` from today's result (list for approval) — or keep them project-specific.
Recommendation: (i) project-specific, (ii) fill from today's result.

Q10. **Preliminary project-specific list** (final list with reasons after extraction):
- `ttl_policy` cases (44, provider policy);
- `understood_extensions` cases (process_records 2, apply_template 2, validate_template 11; provider's own extensions);
- d05_at_mode_unknown (`ValueError` for an unknown mode string: API argument check);
- d05_at_dc2_random_id (random instance id normalisation, library model);
- stored-ownership cases not reconstructable (Q3), incl. `_dc` → `_dc2` migration;
- template_variables, query_string (not exported per issue).
`TypeError` cases (invalid record type string) are exported as `outcome: error`,
augmentation `exception: TypeError`. OK?

Q11. **apply_template cases that load a template file** (apply_template_tests.yaml, 12 + 1).
Compliance inlines the file content (`input.template`). Should this library's
harness still load the file (augmentation `inputs: {provider_id, service_id}`,
binding `apply_template` from `TEMPLATE_DIR`), so file lookup incl.
case-insensitive ids stays tested? Recommendation: yes.

## Extraction results (checkpoint 2)

Numbers (details and full lists: `.plan/issue-121-lists.md`, raw: `.plan/issue-121-extraction-report.json`):

- Exported: 1668 cases. apply 1005 (all kind both), apply_sequence 61
  (13 original + 48 rebuilt; kinds: 32 both, 29 tracking), validate_template 560,
  verify_signature 24, public_key 18 (kind not applicable). No case came out `non-tracking`:
  every case written without multi_aware gives the same outcome and DNS zone with it.
- Project-specific: 78 (list A): 45 ttl_policy, 15 understood_extensions, 15 stored ownership
  not rebuildable (4 legacy `_dc` input = migration, 2 instance without id, 9 not reproducible:
  hand edits of SPF records, a stored CNAME `data: '@'`, ...), d05_at_mode_unknown,
  d05_at_dc2_random_id, d05_at_pubkey_domain_invalid_ignore_signature.
- Rebuilt as sequences (Q3): 48 (list B).
- Legacy: 29 legacy twins became overrides (only differing fields, twin reason kept);
  162 cases got a new legacy entry recording today's legacy result (241 runs; list C).
- Lossy (Q9 i): 9 cases, library input / expected records kept in the augmentation (list D).
- Filled (Q9 ii): 2 cases (list E); the third count-only case is project-specific (`_dc` input).
- DomainConnectProxy: with the local override, the proxy output equals the harness converter
  for every record (0 mismatches).
- Library code unchanged (so no regression-check run needed). Test-side only:
  `harness_utils.EXCEPTION_MAP` gained `InvalidGroupId` (exception class of the
  other-mode run of some `both` cases).

## Implementation choices (format details, for review)

- File names: compliance `compliance/<suite_type>/<source file name>`; augmentation
  `standard-strict/<stem>.augmentation.yaml`; legacy `legacy/<stem>.override.yaml`; rebuilt
  sequences `compliance/apply_sequence/<source file name>` with `<stem>.sequence.augmentation.yaml`
  / `<stem>.sequence.override.yaml`. Project-specific cases stay in their old files (old format);
  files left empty were deleted.
- Legacy override entry: `reason` (string), `input`, `expect`, `augmentation`, optional
  `tracking` / `non-tracking` sections for one run of a `both` case; `null` removes a key;
  sequences replace `steps` as a whole.
- Augmentation extras beyond the proposal: `records` / `zone_records` (lossy, Q9 i),
  `zone_unchanged` (sequence step), step-level `binding` (rebuilt `apply_template` cases).
  Ownership compared only when the `ownership` key is present (alternate-mode runs compare DNS only).
- `spf_terms: {name: null}` = no SPF record there (needed by one recorded legacy entry).
- A sequence step without `expect` must succeed.
- validate_template / verify_signature / public_key: no legacy run (those library functions
  have no compliance_mode); augmentation entries must be `{}`.
- Comments: each compliance case keeps the comment block that preceded it in the source
  (section titles, `# draft-05 (#NN)` notes); "Legacy counterpart" lines were dropped.
- Rebuilt steps carry `providerId`/`serviceId` of the stored instance, `essential` from the
  entry, `multiInstance: true` only if the stored zone holds several instances of that template
  or the final template is multiInstance; `unique_id` = stored id (augmentation).

## Open questions (checkpoint 2, WAITING)

Q12. **Placeholder templates lack providerName/serviceName.** draft-05 templates require
`providerName` and `serviceName`; a third-party runner that validates templates would reject the
~1000 process_records-derived cases. Options: (a) add placeholders `providerName: Provider Example`,
`serviceName: Test` to those inline templates (the library harness ignores them for the
process_records binding); (b) leave as is and say in the README that those templates contain only
what the apply needs. Recommendation: (a).

Q13. **Meta check inline template == template file** (invited at Q11). For augmentation entries
with `inputs.provider_id/service_id`, check that the compliance inline template equals the JSON
of `test/test_definitions/templates/<providerId>.<serviceId>.json`. Recommendation: add it.

Approvals needed before merge: lists A, B, C in `.plan/issue-121-lists.md`.

## Checkpoint 2 answers (user, relayed)

- A (78 project-specific), B (48 rebuilt sequences), C (162 recorded legacy entries + 29 twins
  reduced to overrides): approved.
- Q12: (a), placeholders providerName `Provider Example`, serviceName `Test`; re-run extraction. Done.
- Q13 (changed): no meta drift check. Vendor the needed template files into
  `compliance/templates/<providerId>.<serviceId>.json`; cases that load a file today reference the
  vendored file instead of carrying an inline template; this library's harness loads it from that
  folder (file lookup incl. case-insensitive ids stays tested). README and schema must say how a case
  references a vendored template. Template files also used by other tests: list them and STOP to ask
  (move or keep both); otherwise `git mv`.
- After that: delete extraction script, full tests, update lists/numbers, open PR, do NOT merge.

## Open questions (Q13 follow-up, WAITING)

Cases that load a template file today (all in apply_template_tests.yaml: 10 `apply` cases + the
final step of 2 rebuilt sequences) use these five files of `test/test_definitions/templates/`:

| file | other users |
|---|---|
| exampleservice.domainconnect.org.template1.json | `test/test_DomainConnect.py` (constructor test, `self.template_dir`) |
| exampleservice.domainconnect.org.template2.json | `test/test_DomainConnect.py` (4 signature tests via `_test_sig`) |
| exampleservice.domainconnect.org.testmultiinstance.json | project-specific `d05_at_dc2_random_id` (standard-strict/draft05_apply_template_tests.yaml, loads by provider_id/service_id from `TEMPLATE_DIR`) |
| exampleservice.domainconnect.org.templatehostrequired.json | none -> will be `git mv`ed |
| exampleservice.domainconnect.org.templateredir.json | none -> will be `git mv`ed |

(`Test.py` at the repo root also names template1/template2/templateredir but reads
`test/templates`, which does not exist; it is an old manual script, not part of the test run.
`test/test_definitions/templates/template.schema` is not used by these tests.)

Q14. **Shared template files** (template1, template2, testmultiinstance). Options:
(a) move them too (`git mv`) and point the other users at `compliance/templates/`
(`test_DomainConnect.py` `self.template_dir`, and `TEMPLATE_DIR` for the project-specific YAML
harness); `test/test_definitions/templates/` then keeps only `template.schema`;
(b) keep both copies (vendored copy in `compliance/templates/`, original stays for the other tests).
Recommendation: (a), one copy, no drift.

Q15. **How a case references a vendored template** (visible to other implementations). Options:
(a) `input.template_file: exampleservice.domainconnect.org.template1.json` (file name in `compliance/templates/`);
(b) `input.template_ref: {providerId: ..., serviceId: ...}`, meaning the file
`templates/<providerId>.<serviceId>.json`; ids are matched case-insensitively, and
`template_apply_case_insensitive` carries its mixed-case ids (`eXampleservice.domaincOnnect.org`)
in the compliance case, so case-insensitive lookup becomes a compliance requirement;
(c) as (b), but the compliance case always has the ids as in the file; the mixed-case ids of
`template_apply_case_insensitive` stay library-only in the augmentation (`inputs.provider_id`),
so the suite takes no position on case-insensitive lookup.
In all options the schema makes `template` and the reference mutually exclusive (exactly one),
and this library's harness loads the file from `compliance/templates/` via
`DomainConnect(provider_id, service_id, <compliance/templates>)`.
Recommendation: (c) — `template_ref` names the template the way Domain Connect does
(providerId + serviceId) without making the suite rule on case-insensitive lookup.

## Q14/Q15 answers (user, relayed)

- Q14: (a), move all five template files to `compliance/templates/`, point `test_DomainConnect.py`
  and `TEMPLATE_DIR` there; `test/test_definitions/templates/` keeps only `template.schema`.
- Q15: (c), `input.template_ref: {providerId, serviceId}` with ids exactly as in the file; the
  mixed-case ids of `template_apply_case_insensitive` stay in the augmentation. Schema: exactly one
  of `template` / `template_ref`.
- Then: delete the extraction script, full tests, update lists/numbers, open PR, do NOT merge.

## PR review round 1 (user, relayed)

- compliance/README.md: full `expect` semantics (outcome, zone, contains, spf_terms incl. null,
  error = zone unchanged, comparison rules, TTL warning) and the other suite types; no references
  to this project (moved to test/README.md "Running the compliance suite in this library");
  schema `$id` with the project URL removed. Done in 2f7c59b.
- Differences single apply vs sequence step (documented in the README, format unchanged):
  `expect` optional per step (missing = must succeed); a successful apply case requires `zone`, a
  step does not; `contains`/`spf_terms` only in steps. `zone_unchanged` is augmentation-only (the
  compliance format always implies an unchanged zone on error).
- Open (not changed, asked): project references remain inside compliance YAML files: the header
  comment of each file ("Extracted from DomainConnectApplyZone test/test_definitions/standard-strict/..."),
  suite `description`s naming `process_records`/`apply_template`, and carried case comments and
  case descriptions mentioning `_dc2`, `multi-aware`, `unique_id`, legacy.

## PR review round 2 (user answers on round 1, relayed)

1. Neutralise all: done. Headers of all compliance YAML files are three neutral lines; suite
   `description`s are neutral. Case comments and descriptions were rewritten in draft-05 wording
   (exception names -> "is rejected", `(#NN)` / decision references, `multi-aware` -> tracking,
   `_dc2` / sentinel wording -> ownership / pre-existing). Data unchanged (checked: only
   description keys and comments differ). Texts where the meaning may have shifted are listed in
   the round-2 report.
2. Unify the expect rules: done. Schema `applyCase.expect` is just `applyExpect` and optional; on
   success `zone`/`contains`/`spf_terms` all optional and combinable; none on error. `run_apply`
   defaults `expect` to `{outcome: success}`. README states one set of rules for both.
   The check happens in `test/compliance_utils.py`, `_check_success` (called by `run_apply` and
   `run_sequence`). Self tests `ComplianceHarnessSelfTests` in `test/test_compliance_meta.py`:
   wrong `spf_terms` / `contains` in an apply case fail, in all 8 runs (process_records /
   apply_template x standard-strict / legacy x tracking / non-tracking); a case without expect
   passes and fails on a library error.
