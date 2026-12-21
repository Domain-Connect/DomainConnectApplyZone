# Domain Connect Apply-Zone — Test Suite

This directory contains the test suite for the `domainconnectzone` library.

## Files

| File | Purpose |
|------|---------|
| `../compliance/` | **Compliance suite** (#121): implementation-agnostic cases with plain DNS records, the leading test set. See `../compliance/README.md`. |
| `test_definitions/standard-strict/` | `*.augmentation.yaml`: what only this library checks for each compliance case; plus the project-specific strict cases in the format below. |
| `test_definitions/legacy/` | `*.override.yaml`: legacy overrides of compliance cases; plus legacy twins / legacy-only cases of project-specific tests. Not for other implementations. |
| `compliance_utils.py` | Conversion, comparison rules, augmentation/override merging and runners for the compliance suite |
| `test_compliance_meta.py` | Meta tests of the compliance suite, augmentations and legacy overrides |
| `test_definitions/templates/` | Only `template.schema`; the template JSON files moved to `../compliance/templates/` (#121) |
| `test_process_records.py` | Harness for `suite_type: process_records` |
| `test_apply_template.py` | Harness for `suite_type: apply_template` |
| `test_process_records_sequence.py` | Harness for `suite_type: process_records_sequence` (several applies in a row on one zone) |
| `test_template_variables.py` | Harness for `suite_type: template_variables` |
| `test_validate_template.py` | Harness for `suite_type: validate_template` |
| `test_query_string.py` | Harness for `suite_type: query_string` |
| `test_public_key.py` | Harness for `suite_type: public_key` |
| `test_verify_signature.py` | Harness for `suite_type: verify_signature` |
| `harness_utils.py` | Shared helpers for the YAML harnesses |
| `known_failures.py` | `KNOWN_FAILURES`: standard-strict case id → GitHub issue that makes it pass |
| `test_DomainConnect.py` | Python-specific API tests (constructor, signatures, …) |
| `test_zone_edit.py` | v2 removal and hand edits of a tracked zone: `remove_template`, `remove_template_instance`, `DomainConnect.remove_template` (#142), `edit_records` (#143), `EditResult` |
| `test_v2_api.py` | The v2 API (`domainconnectzone.v2`: `DomainConnect`, `process_records`, `ApplyResult`, record ids, pairing, signatures from `query_string`) and the deprecated legacy API (#130) |
| `test_DomainConnectTemplates.py` | Tests for template enumeration / validation |
| `test_sigutil.py` | Tests for the signature utility module |
| `test_qsutils.py` | Tests for the query-string utility module |

---

## Compliance test suites

### What they are

> Since #121 the implementation-agnostic cases live in `../compliance/`
> (format: `../compliance/README.md`). The format described in this section is
> that of the remaining **project-specific** cases in
> `test_definitions/standard-strict/` and `test_definitions/legacy/`.
> Before adding a test, ask whether it adds value to the compliance suite;
> only if not, add it here.

The YAML files in `test_definitions/standard-strict/` are self-contained,
language-agnostic test specifications for
[draft-ietf-dconn-domainconnect-05](https://datatracker.ietf.org/doc/draft-ietf-dconn-domainconnect/).
Any implementation of the Domain Connect zone-apply logic, in any programming
language, can load these files and check its behaviour against them.

The tests cover conflict-deletion rules per record type, variable
substitution, group filtering, multi-aware / multi-instance semantics,
redirect records, SPF merging, template validation, query-string handling,
public-key assembly, signature verification and input validation.

### Two sets: standard-strict and legacy

| Set | Folder | Run with | Expected failures |
|-----|--------|----------|-------------------|
| standard-strict | `test_definitions/standard-strict/` | the v2 API (`domainconnectzone.v2`) | Cases listed in `known_failures.py`, until their issue is implemented |
| legacy | `test_definitions/legacy/` | the deprecated legacy API (`DomainConnect`, `process_records`, ...) | None: every case must pass |

Some cases describe behaviour that draft-05 changes, for example SRV service
names without underscore, deleting and re-adding an identical record, or
`_dc` ownership metadata.  Such a case exists twice under the **same id**:

- In `standard-strict/` with the draft-05 expectation, annotated
  `# draft-05 (#NN): <reason>`.
- In `legacy/`, in a file with the same name, with this library's earlier
  expectation, annotated `# Legacy behaviour. Under draft-05 (#NN) instead: <reason>`.

The library offers the two behaviours as two APIs (issue #130, replacing the
`compliance_mode` switch of #90): the harnesses run the strict set with the
v2 API and the legacy set with the deprecated legacy API (adapters
`api_process_records`, `api_domain_connect`, ... in `harness_utils.py`).  Until the issue that changes an outcome is
implemented, the draft-05 side of the case is tracked in `known_failures.py`.  The harnesses put the legacy cases into separate classes,
`Legacy*Tests` (e.g. `LegacyProcessRecordsTests`).

### Suite type

Each YAML file declares its type at the top level:

```yaml
suite_type: process_records   # or apply_template
```

Test harnesses scan each set's folder for `*.yaml` files and process only
files whose `suite_type` matches the harness.  This means you can add extra
suite files (e.g. `my_custom_records_tests.yaml` with `suite_type:
process_records`) and they will be picked up automatically.  The harnesses
reject unknown keys, so a misspelt field fails at load time.

### Test types

| Suite type | Description |
|------------|-------------|
| `process_records` | Calls the low-level record processor with inline `template_records`. No template file required. |
| `apply_template` | Loads a template file by `provider_id` / `service_id` from `../compliance/templates/` (or takes an inline `template`) and applies it via the high-level API. |
| `process_records_sequence` | Several `process_records` calls in a row on one zone (re-apply, removal of one owner, SPF merging). |
| `template_variables` | The variables a caller must supply for the active records of a template. |
| `validate_template` | Whether a template is syntactically valid (no JSON schema involved). |
| `query_string` | Query-string parsing and filtering for the signature flow. |
| `public_key` | Assembly of a public key from its DNS TXT fragments. |
| `verify_signature` | Signature verification with DNS answers given in the test case. |

The fields of the smaller suite types and the draft-05 additions to
`process_records` / `apply_template` (`ttl_policy`, `understood_extensions`,
`mode`, inline `template`, `dns`, `crit`, `vnd.*`, `_dc2`) are documented in
the header of each `standard-strict/draft05_*_tests.yaml` file.

### Structure of a test case

```yaml
- id: cname_delete                    # unique snake_case identifier
  description: "..."                  # human-readable description

  input:
    zone_records: [...]               # current zone state (list of records)
    template_records: [...]           # records to apply (process_records only)
    domain: foo.com                   # domain being managed
    host: bar                         # sub-domain ("" = apex)
    params: {VAR: value}              # variable substitution map

    # optional (process_records)
    group_ids: ["1"]                  # filter to these group IDs
    multi_aware: false
    multi_instance: false
    provider_id: null
    service_id: null
    unique_id: null
    redirect_records: null            # backing A/AAAA for REDIR types

    # optional (apply_template)
    provider_id: exampleservice.domainconnect.org
    service_id: template1
    ignore_signature: false
    query_string: null                # received query string incl. sig and key
                                      # (split by qsutil for the legacy run)
    multi_aware: false
    unique_id: null

  expect:
    created: [...]                    # v2: records added (library model)
    deleted: [...]                    # v2: records deleted, as received
    changed: [{before: {...}, after: {...}}]   # v2: unambiguous delete+add pairs
    # legacy set (3-tuple API) instead:
    new_count: 1                      # number of records added
    delete_count: 0                   # number of records deleted
    records: [...]                    # expected final zone state (sorted)
    compare_ownership: false          # optional (#130): compare without "_" fields

    # OR, for error cases:
    exception: InvalidData            # expected exception name
```

A `process_records_sequence` case has `input.domain`, `input.zone_records`
and `input.steps`; each step has the `process_records` inputs above
(`template_records`, `host`, `params`, `group_ids`, `multi_aware`,
`multi_instance`, `provider_id`, `service_id`, `unique_id`,
`redirect_records`) and an optional `expect` with `records`, `contains`,
`spf_terms` (SPF terms of the record at a name, as a set), `created` /
`deleted` / `changed`, `new_count` / `delete_count`, `exception` and
`zone_unchanged`.  Sequence records are compared without `_` fields unless
the step sets `compare_ownership: true`; SPF terms are compared as a set.

### Record sorting

When comparing `expect.records` against the actual result, records are sorted
by `(type, name, ttl, data)`.  Test harnesses must apply the same sort before
asserting equality.

### Random instance ids

When `multi_aware: true` and no `unique_id` is given, the implementation
assigns a random instance id (`_dc2[].id`; `_dc.id` in the legacy set).  Test harnesses **must** normalise these
random values to the sentinel string `"<test only: random>"` before comparing
against `expect.records`.

### Exception names

| Name | Meaning |
|------|---------|
| `InvalidData` | Bad record content or format (IP address, DNS name, …) |
| `InvalidTemplate` | Malformed, missing, or inapplicable template |
| `MissingParameter` | A required `%VARIABLE%` was not supplied |
| `HostRequired` | Template requires a host label but none was provided |
| `TypeError` | Unrecognised record type string |
| `InvalidSignature` | Signature missing or not valid |
| `ValueError` | Invalid argument value (e.g. unknown apply `mode`) |

### Zone record fields

| Field | Type | Notes |
|-------|------|-------|
| `type` | string | `A`, `AAAA`, `CNAME`, `MX`, `NS`, `TXT`, `SRV`, `REDIR301`, `REDIR302`, or a custom type (e.g. `CAA`, `TYPE256`) |
| `name` | string | Relative owner name; `"@"` = apex |
| `data` | string | Record data / rdata |
| `ttl` | integer | Time-to-live in seconds |
| `priority` | integer | MX preference / SRV priority |
| `protocol` | string | SRV protocol, lowercase without the leading underscore (e.g. `tcp`) |
| `service` | string | SRV service label with its leading underscore (e.g. `_sip`) |
| `weight` | integer | SRV weight |
| `port` | integer | SRV port |
| `_dc2` | list | Multi-aware ownership entries, one per owning template instance: `id`, `providerId`, `serviceId`, `host`, `essential` (`"Always"` or `"OnApply"`), `groupId` if the record has one |
| `_dc` | mapping | Legacy single-owner form of `_dc2` (legacy set only; accepted as input in standard-strict and read as a one-entry list) |

### Template record fields

Template records use `host` (or `name` for SRV) rather than the resolved
`name`.  Values may contain `%VARIABLE%` tokens and the special token `"@"`.

| Type | Key fields |
|------|-----------|
| A / AAAA / CNAME / NS | `host`, `pointsTo`, `ttl` |
| MX | `host`, `pointsTo`, `ttl`, `priority` |
| TXT | `host`, `data`, `ttl`, `txtConflictMatchingMode`, `txtConflictMatchingPrefix` |
| SRV | `name`, `target`, `protocol` (`_tcp`, `_udp`, `_sctp` or `_dccp`, case-insensitive), `service` (`_` + RFC 6335 service name, e.g. `_sip`: 1-15 letters, digits, hyphens, at least one letter, no leading, trailing or double hyphen; case-insensitive), `priority`, `weight`, `port`, `ttl` |
| SPFM | `host`, `spfRules` |
| REDIR301 / REDIR302 | `host`, `target` |
| Custom (CAA, TYPE\<N\>, …) | `host`, `data`, `ttl` |

---

## Running the compliance suite in this library (#121)

This library runs `../compliance/` (format: `../compliance/README.md`) through its YAML harnesses
(`test/test_process_records.py`, `test/test_apply_template.py`,
`test/test_process_records_sequence.py`, `test/test_validate_template.py`,
`test/test_verify_signature.py`, `test/test_public_key.py`; shared code in
`test/compliance_utils.py`). It converts compliance records to its own zone
model, calls the library, and checks the final zone twice. First it compares
in its own model, exactly as before (TTL and SPF term order included, so a TTL
mismatch fails here; a `zone` given by the augmentation is compared by the
compliance rules plus TTL and ownership, #130). Then it compares with the compliance comparison rules (`compare_zones`), where a TTL mismatch is only a warning.

### Augmentation

**Augmentation** (`test/test_definitions/standard-strict/*.augmentation.yaml`)
holds one entry per compliance case, keyed by the case id (`<id>: {}` if
there is nothing to add). There is one augmentation file per compliance file,
named `<dir>.<base>.augmentation.yaml` after `compliance/<dir>/<base>.yaml`
(legacy overrides: `<dir>.<base>.override.yaml`; checked by
`test_compliance_meta.py`). The file names its compliance file (`compliance:`)
and the library entry point (`binding: process_records | apply_template`); an
entry whose entry point differs has its own `binding`.
An entry can hold:

| Key | Meaning |
|---|---|
| `exception` | exception class of an error outcome |
| `created`, `deleted`, `changed` | the v2 result (#130): lists of compliance records `{name, type, ttl, rdata}` (library-model records where the entry uses `zone_records` / `records`), `changed` as `{before, after}` pairs; compared as lists (order ignored) by the compliance comparison rules (e.g. SPF terms as a set) plus TTL, with `_` fields only if the entry has `ownership`. Derived mechanically from the input and expected zones (migration script in git history); for the runs where that was not possible, judged from the tests and the spec by a separate reviewer and approved by the user. In the legacy run (3-tuple) they are checked as counts, each change counting as one delete plus one create (not for `skip_legacy` cases) |
| `new_count`, `delete_count` | number of new / deleted records returned (legacy overrides; a strict entry without derivable lists) |
| `zone` | the full expected zone (compliance format) of a case or step whose compliance case gives none (#130) |
| `ownership` | ownership fields (`_dc2`, legacy `_dc`) of final records, matched by `name`, `type` and `rdata`. If the key is there, records are compared with these fields; if not, without |
| `extra_records` | library-model records in the final zone that are not in the compliance zone (redirect backing A/AAAA records) |
| `inputs` | library-only inputs: `provider_id`/`service_id` (load the template file under these ids instead of the `template_ref` ids, e.g. other letter case), `unique_id`, `ignore_signature`, `redirect_records`, `mode` (the apply mode of the v2 run; the deprecated API has none) |
| `zone_records`, `records` | the library input zone / expected final records, when the plain-DNS form loses detail (e.g. a target written with a trailing dot) |
| `steps` | per-step augmentation of a sequence (same keys, plus `binding` and `zone_unchanged`: check that a failed step left the zone unchanged; in the compliance format an error always implies an unchanged zone) |
| `tracking`, `non-tracking` | parts that apply to one run of a `both` case only |
| `skip_legacy` | the legacy run uses the legacy override of this id |

Cases with `template_ref` to a vendored file are applied with `domainconnectzone.v2.DomainConnect(providerId,
serviceId, compliance/templates)` (legacy: `DomainConnect`), so the library's file lookup is tested; the
project-specific tests load the same files from there.

A `tracking` case runs with `multi_aware=True` and a `non-tracking` case with
`multi_aware=False`. A `both` case runs twice, as `test_<id>__tracking` and
`test_<id>__non_tracking`.

### Legacy overrides

**Legacy** (the deprecated legacy API, issues #90/#130): every compliance case also
runs in the `Legacy*Tests` classes. If its augmentation has
`skip_legacy: true`, the entry with the same id in
`test/test_definitions/legacy/*.override.yaml` is applied first. An override
has a `reason` and changes only the fields that differ: `input`, `expect` and
`augmentation`. These are merged per key, and `null` removes a key. A
`tracking` / `non-tracking` section applies to that run only. A sequence
override replaces `input.steps` / `augmentation.steps` as a whole.
`validate_template` and `public_key` have no legacy run, because those library
functions have only one behaviour. A `verify_signature` case runs both APIs in
one test: the v2 `verify_sig(query_string)` and the deprecated
`verify_sig(qs, sig, key)` with the query string split by `qsutil`.

Meta tests (`test/test_compliance_meta.py`) check the schema, unique ids, one
augmentation per compliance case without orphans, that `skip_legacy` is
set exactly when a legacy override exists, and that every `template_ref` names
a template of the sequence case's `input.templates` or a file in
`../compliance/templates/` with the same ids. They also check the case-level
templates of a sequence (#130): each template id at most once per case, never
the ids of a vendored file, and no `template` in a step (also not in a legacy
override's steps); the schema forbids `template` in a compliance step.

`expect` of an `apply` case and of a sequence step is checked by the same
function, `_check_success` in `test/compliance_utils.py` (called by
`run_apply` and `run_sequence`): `zone`, `contains` and `spf_terms` are
evaluated in every run (tracking / non-tracking, standard-strict / legacy).
The self tests `ComplianceHarnessSelfTests` in `test_compliance_meta.py` prove
it: an apply case with a wrong `contains` or `spf_terms` must fail.

### Origin

The compliance suite was extracted once (issue #121, script in git history) from this library's
`standard-strict` YAML suites, using the DomainConnectProxy `dns_transformer`
with a local configuration override. Cases that depend on a provider policy
choice (TTL policy, the provider's own understood extensions) stayed
project-specific in `test/test_definitions/standard-strict/`. So did cases
whose stored ownership metadata cannot be rebuilt as a sequence of applies.
Cases with stored ownership that could be rebuilt became `apply_sequence`
cases under their old id.

Issue #130 moved compliance sequences whose steps redefine a template (the
compliance suite does not cover templates that change to a different
version) and the redirect RRset-TTL case `d05_rrset_ttl_redir_rendered_joins_existing`
(provider redirect records) back to the project-specific suites, in the old
format: `standard-strict/process_records_sequence_tests.yaml` /
`standard-strict/process_records_tests.yaml`, with their legacy overrides in
the legacy files of the same names. A case of kind `both` became two cases,
`<id>__tracking` and `<id>__non_tracking`.

Round 4 of #130 brought in the QA-reviewed compliance suite, split into topic
files (each case annotated with `# Spec:` / `# QA:` comments). It deleted three
cases and moved nine to the project-specific suites with their original
expectations: the apply cases `d05_idn_domain_param_single_label_rejected`,
`d05_idn_domain_param_numeric_tld_rejected`, `d05_ttl_redir_records_negative`,
`exception_redir301_missing_redirect_records` and
`d05_rrset_ttl_redir_rendered_with_template_a` to
`standard-strict/process_records_tests.yaml` (legacy twins in
`legacy/process_records_tests.yaml`); three `validate_template` cases to
`standard-strict/draft05_validate_template_tests.yaml`; and
`d05_pubkey_unsupported_algorithm` to `standard-strict/draft05_public_key_tests.yaml`.

---

## Running the tests

The virtualenv `.venv/` in the repository root has all dependencies installed.

```bash
# Run all tests
.venv/bin/python -m pytest test/

# Run process_records compliance tests (verbose)
.venv/bin/python -m pytest test/test_process_records.py -v

# Run apply_template compliance tests (verbose)
.venv/bin/python -m pytest test/test_apply_template.py -v

# Run a single compliance test by ID (standard-strict, then legacy)
.venv/bin/python -m pytest test/test_process_records.py::ProcessRecordsTests::test_cname_delete -v
.venv/bin/python -m pytest test/test_process_records.py::LegacyProcessRecordsTests::test_srv_add -v
.venv/bin/python -m pytest test/test_apply_template.py::ApplyTemplateTests::test_template_apply_basic -v

# Run Python-API tests only
.venv/bin/python -m pytest test/test_DomainConnect.py -v

# Run with coverage
.venv/bin/python -m coverage run -m unittest discover ./test
.venv/bin/python -m coverage report -m
```

---

## Porting the compliance suite to another language

Use `../compliance/` (see `../compliance/README.md`); it is written for other
implementations. Do **not** copy `test_definitions/standard-strict/` (the
augmentations and project-specific cases of this library) or
`test_definitions/legacy/` (this library's pre-draft-05 behaviour).
