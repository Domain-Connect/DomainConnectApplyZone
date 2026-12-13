# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

A `.venv` virtualenv already exists in the repo root with all dependencies installed. Use `.venv/bin/python` (or activate it) instead of the system Python.

### Run all tests
```bash
.venv/bin/python -m pytest test/
```

### Run a single test file
```bash
.venv/bin/python -m pytest test/test_DomainConnect.py
```

### Run a single test case
```bash
.venv/bin/python -m pytest test/test_DomainConnect.py::DomainConnectTests::test_method_name
```

### Run tests with coverage
```bash
./run_unittests_with_coverage.sh
# Equivalent to:
.venv/bin/python -m coverage run -m unittest discover ./test && .venv/bin/python -m coverage report -m
```

### Build documentation
```bash
./build_doc.sh
# Equivalent to: cd docs && make html
```

## Architecture

This is a Python library (`domainconnectzone`) implementing the [Domain Connect protocol](https://www.domainconnect.org/) for DNS providers. Its purpose is to apply/delete service templates against a DNS zone.

### Core concepts

- **Zone records**: Dicts with `type`, `name`, `data`, `ttl`, and optional ownership metadata, `_delete`, `_replace` flags. Types: A, AAAA, CNAME, APEXCNAME, NS, TXT, MX, SRV.
- **Ownership metadata** (multi-aware, #87, decision D5): under `standard-strict` it is `_dc2`, a **list** of entries, one per owning template instance: `id`, `providerId`, `serviceId`, `host`, `essential`, `groupId` (#67; only when the template record has one), plus #77 `spfTerms` on SPF records; entries are copied whole, so extra fields are carried along). A legacy `_dc` dict is read as a one-entry list; output always uses `_dc2` (in every standard-strict call, multi-aware or not; if a record has both, `_dc2` wins and `_dc` is dropped). An instance is identified by (`id`, `providerId`, `serviceId`, `host`); an entry by the instance key plus `groupId` (`_dc2_entry_key`, #67 Q1): a record may carry several entries of one instance, one per group that wrote it (identical-record sharing appends once per instance and groupId). Re-apply of a non-multiInstance template removes the previous instance(s) of the same template on the same host; the essential cascade removes exactly the instances that owned a deleted record with `essential: Always`. Removing an instance removes its entry from every record; a record is deleted when its last entry is gone. Return contract (#77, decision Q5(2), reverses #87 Q1): whenever a record's `_dc2` changes (owner added by sharing, owner removed, sentinel dropped), even if its DNS data stays the same, the record as received (original `_dc2`) is in `deleted_records` and the updated record in `new_records` (and `final_records`), so the caller's stored ownership stays current. The `_dc` -> `_dc2` conversion alone is not a change (#77 R2). Legacy is unchanged. Shared identical records (#75): see the conflict rules below; a pre-existing record without owner that becomes shared gets the sentinel entry `{preExisting: true}` first in its `_dc2` (key name in the constant `DC2_PRE_EXISTING_KEY`). The sentinel is not an instance: `_dc2_instance_key` returns `None` for it (so it never matches an instance, not even one without `id`), re-apply/cascade skip it, `_dc2_remove_instances` never removes it, and when it is the only entry left `_dc2` is dropped and the record is unowned again. Every loop over `_dc2` must skip it (`_dc2_is_sentinel`). SPF provenance (#77): see SPFM below. Helpers: `_dc2_from_record`, `_convert_dc_to_dc2`, `_dc2_instance_key`, `_dc2_entry_key`, `_dc2_remove_instances`, `_dc2_remove_entries`, `_dc2_is_sentinel`, `_share_identical_records` in `DomainConnectImpl.py`. Under `legacy` the single `_dc` dict is written and re-apply/cascade match on providerId+serviceId+host (all instances of a template on a host).
- **Templates**: JSON files named `{providerId}.{serviceId}.json` stored in `domainconnectzone/templates/`. They contain record definitions with `%variable%` substitution syntax.
- **Variable grammar** (draft-05 §3, decision D2 in #69; both compliance modes): every substituted template field (host/name, pointsTo, target, data of TXT and custom types, spfRules, SRV protocol/service, ttl/priority/weight/port) is scanned left to right by `tokenize_template_string`: `%%` is a literal `%`, `%variable-name%` is a variable with `variable-name = 1*( ALPHA / DIGIT / "-" / "_" )`, any other `%` raises `InvalidTemplate`. Parameter values are inserted as is and never scanned again (no `%%` unescaping, no re-substitution, #68). A literal `%` in a domain-name field ends in `InvalidData`. `%a%%b%` is two adjacent variables.
- **Groups** (`groupId`, draft-05 §10.3): a template record is *active* for `group_ids` when `group_ids` is empty/None, when it has no `groupId` (ungrouped records are always applied), or when its `groupId` is in `group_ids`. Under `standard-strict`, `process_records` (and so `apply_template`) first calls `check_group_ids_match`, which raises `InvalidGroupId` before anything is changed if `group_ids` has a non-empty id and no record's `groupId` is among them (#66). Unknown extra ids are ignored when another id matches. Empty-string ids: under `standard-strict` they count as not supplied, in the check and in filtering (#67, option b): `['']` applies all records like no groupId parameter, `['', 'g1']` behaves like `['g1']`, `['', 'nope']` raises. Under `legacy` `''` is a real id (`['']` applies the ungrouped records only) and there is no check: a non-matching `group_ids` applies the ungrouped records only. `is_active_record` / `get_active_records` take `compliance_mode=` (default legacy). Shared helpers: `is_active_record`, `get_active_records`, `check_group_ids_match`, `_effective_group_ids` in `DomainConnectImpl.py`. `get_records_variables` / `DomainConnectTemplates.get_variable_names` (#82) list the variables of the active records only, by the same rule in each mode (`get_active_records` with the mode; ungrouped records are included in both modes); `group` is a list of ids or a single string; under `standard-strict` they also call `check_group_ids_match` (`InvalidGroupId`); they print nothing.
- **Group re-apply** (multi-aware, not multiInstance, effective `group_ids` non-empty; draft-05 §10.3.1, #67): the re-apply is additive. Only the previous instance's entries (strict) / records (legacy `_dc`, which also carries `groupId`) whose `groupId` is one of the supplied ids (including ids no template record has any more) or that have no `groupId` are removed; other groups stay untouched and keep their ownership. Both modes: the instance keeps its existing `id` (the caller's `unique_id`, also the uuid `apply_template` generates, is used only when there is no previous instance, or when there are several — then the group entries of all of them are removed). Legacy (#67 follow-up): the ids are collected from the `_dc` of every record of the template on the host (any group); exactly one non-null id is kept; several different ids, or only a missing/null id (counted as None), give `unique_id`; only the `id` in the new `_dc` changes. A full re-apply always writes `unique_id`. A record deleted by a conflict does not cascade into the re-applied instance (strict) / template (legacy) (#67 Q6). With no effective ids it is a full re-apply. multiInstance is unchanged (nothing removed). SPF (strict): terms are stored per (instance, groupId) entry; `_spf_contributions` joins an instance's group entries into one contribution, so the merged record keeps template order.
- **Host resolution**: Template record names are relative to the applied host/domain. `@` means the apex. Variables `%domain%`, `%host%`, `%fqdn%` are always available.
- **`compliance_mode`** (#90): optional keyword on `DomainConnect(...)` (stored as `self.compliance_mode`, passed on by `apply_template`), `process_records(...)`, `get_records_variables(...)` and `DomainConnectTemplates.get_variable_names(...)`. Values: `"standard-strict"` (draft-05) and `"legacy"` (pre-draft-05 behaviour wherever a draft-05 fix changes an existing outcome). Default `"legacy"` until the next major release; any other value raises `ValueError`. Constants and the validator `check_compliance_mode()` live in `DomainConnectImpl.py` (`COMPLIANCE_STANDARD_STRICT`, `COMPLIANCE_LEGACY`, `DEFAULT_COMPLIANCE_MODE`). Mode-dependent behaviour is added only by the issues blocked by #90 (#66, #70, #74, #75, #78, #82, #87); new checks that today's behaviour does not contradict (e.g. `crit`, `syncBlock`, numeric ranges) apply in both modes.

### Module structure

- **[DomainConnectImpl.py](domainconnectzone/DomainConnectImpl.py)** — Main logic. Key entry points:
  - `DomainConnect(provider_id, service_id, template_path)` — loads a template from a file
  - `DomainConnect(template=...)` — loads from a dict directly
  - `.apply_template(zone_records, domain, host, params, ...)` — applies template, mutates zone_records with `_delete` flags and returns new records
    - pre-flight: raises `InvalidTemplate` if `templateSpecVersion` is present and not a supported version (only the JSON integer `1`; absent means `1`, draft-05 §6.1.1, #64). Checked by `check_template_spec_version()` against `SUPPORTED_TEMPLATE_SPEC_VERSIONS`, in both compliance modes; the constructor does not check it
    - `mode` (#65, decision D1): optional keyword, `"sync"` (default) or `"async"` (constants `APPLY_MODE_SYNC`, `APPLY_MODE_ASYNC`, `APPLY_MODES`); any other value raises `ValueError` (`check_apply_mode()`). With `mode="sync"` a template with `syncBlock` set to the JSON boolean `true` raises `InvalidTemplate` (`check_sync_block()`; other values do not block). With `mode="async"` `syncBlock` is ignored. Signatures for a template with `syncPubKeyDomain`: `"sync"` requires a valid `sig`/`key`; `"async"` requires none, but if `sig` or `key` is passed both must be present and valid, else `InvalidSignature`. `ignore_signature=True` skips verification in both modes. Applies in both compliance modes
    - pre-flight order: `mode` validation, `templateSpecVersion`, `syncBlock`, `hostRequired`, signature
  - `.verify_sig(qs, sig, key)` — verifies PKCS1v15/SHA256 signature for async flow
  - `resolve_variables(input_, domain, host, params, recordKey)` — resolves `%var%` substitution
  - `tokenize_template_string(value, field=None)` — the shared variable tokenizer: returns `(kind, text)` tuples with kind `TOKEN_LITERAL` (unescaped text) or `TOKEN_VARIABLE` (name); used by `resolve_variables` and `get_record_variables`
  - `process_records(template_records, zone_records, domain, host, params, group_ids, ..., compliance_mode)` — standalone function used by `apply_template`
  - `get_records_variables(template_records, group, compliance_mode)` — returns the variables of the template's active records for `group` (list of group ids or a single string, see Groups)

- **[DomainConnectTemplates.py](domainconnectzone/DomainConnectTemplates.py)** — `DomainConnectTemplates(template_path)` class for enumerating/validating all templates in a directory. Validates against `template.schema` if present.

- **[sigutil.py](domainconnectzone/sigutil.py)** — `verify_sig`, `generate_sig`, `get_publickey`. Public keys are fetched from DNS TXT records at `{key}.{syncPubKeyDomain}` in a segmented format: `p=<index>,d=<data>` fragments, concatenated in `p` order. Each `d` value is used as given, with only surrounding whitespace stripped (#88). A literal `\n` is not removed. Each TXT record's character-strings are concatenated (records over 255 octets). `get_publickey` returns `None` when a `p` is not plain ASCII digits, a `p` appears twice, a record is not valid UTF-8, or `a`/`t` is not `RS256`/`x509`; records without `p`/`d` and unknown keys are ignored (#83). `is_valid_key_label(key)` checks `dc-key-label`: an LDH label (1–63 octets, no hyphen at either end, `xn--` included) or an underscore label (`_` followed only by letters, digits or hyphens, at most 63 octets; so `_dck_1` is invalid). `DomainConnect.verify_sig` raises `InvalidSignature` for an invalid key before any DNS lookup. Signature contract (D7, #83): `qs` is the raw received query string minus `sig`/`key` (from `qsfilter`, never re-encoded); `sig` is accepted raw (percent-encoded), percent-decoded, or form-decoded (`+` turned into a space) — unambiguous since base64 has no `%` or space. Base64 decoding is strict; a malformed escape or non-base64 character fails verification (`InvalidSignature`). No `compliance_mode`: same behaviour in both modes.

- **[qsutil.py](domainconnectzone/qsutil.py)** — `qs2dict(qs, filter_items)` and `qsfilter(qs, filter_items)` for parsing/filtering query strings (used in the async signature flow). Encoding contract (D7, #84): `qs2dict` strictly percent-decodes names and values per RFC 3986/UTF-8 (`+` stays a literal plus; a malformed `%` escape or invalid UTF-8 raises `InvalidData`). `qsfilter` returns kept parameters raw (never decoded/re-encoded) — its output is the `qs` signing input for `verify_sig`. Both split on the first `=` only and match `filter_items` against the decoded name (`qsfilter` decodes names only). No `compliance_mode`: same behaviour in both modes.

- **[validate.py](domainconnectzone/validate.py)** — Input validation helpers for IP addresses, hostnames, and DNS record fields.

### Exceptions (all in `domainconnectzone` namespace)

`InvalidTemplate`, `HostRequired`, `InvalidSignature`, `MissingParameter`, `InvalidData`, `InvalidGroupId` (subclass of `InvalidData`; under `standard-strict` a `group_ids` parameter that matches no template record's `groupId`, draft-05 §10.3, #66)

### Test layout

Tests live in `test/` and use `unittest`. Test templates are in `test/test_definitions/templates/`. Tests mock DNS lookups (sigutil) with `unittest.mock.patch`. YAML suites are split into two sets:
- `test/test_definitions/standard-strict/`: draft-05 conformance, reusable by other implementations; run with `compliance_mode="standard-strict"`.
- `test/test_definitions/legacy/`: only cases whose expectation is this library's pre-draft-05 behaviour; run with `compliance_mode="legacy"` (#90) in `Legacy*Tests` classes.

| File | Purpose |
|------|---------|
| `test_DomainConnect.py` | Python-specific API tests (constructor, signatures, prompt, validator helpers) |
| `test_DomainConnectTemplates.py` | Template enumeration / validation |
| `test_sigutil.py` | Signature utility module |
| `test_qsutils.py` | Query-string utility module |
| `test_spf.py` | SPF term parser and term-level merge helpers (#78) |
| `test_process_records.py` | YAML-driven harness — scans for `suite_type: process_records` files |
| `test_apply_template.py` | YAML-driven harness — scans for `suite_type: apply_template` files |
| `test_definitions/standard-strict/process_records_tests.yaml` | 291 language-agnostic process_records compliance tests |
| `test_definitions/standard-strict/process_records_apexcname_tests.yaml` | 8 process_records tests for APEXCNAME |
| `test_definitions/standard-strict/process_records_redir_tests.yaml` | 7 process_records tests for REDIR301/REDIR302 |
| `test_definitions/standard-strict/apply_template_tests.yaml` | 12 language-agnostic apply_template compliance tests |
| `test_query_string.py` | YAML-driven harness — `suite_type: query_string` (query-string parsing/filtering, `qsutil`) |
| `test_public_key.py` | YAML-driven harness — `suite_type: public_key` (public key assembly from TXT records, `sigutil.get_publickey`) |
| `test_verify_signature.py` | YAML-driven harness — `suite_type: verify_signature` (signature verification with DNS answers from YAML) |
| `test_validate_template.py` | YAML-driven harness — `suite_type: validate_template` (template syntax validation without schema) |
| `test_template_variables.py` | YAML-driven harness — `suite_type: template_variables` (variables of active records, `get_records_variables`; `expect.variables` or `expect.exception`) |
| `test_process_records_sequence.py` | YAML-driven harness — `suite_type: process_records_sequence` (several applies in a row on one zone) |
| `test_definitions/standard-strict/draft05_*_tests.yaml` | draft-05 conformance tests (#85), one file per suite type; each header documents the draft-05 fields (`ttl_policy`, `understood_extensions`, `mode`, inline `template`, `dns`, `crit`, `vnd.*`, `_dc2`) |
| `test_definitions/legacy/*_tests.yaml` | Legacy set: the original cases whose expectation contradicts draft-05, same ids as their standard-strict counterparts, mirroring the source file names |
| `harness_utils.py` | Shared helpers for the YAML harnesses: set folders, `compliance_kwargs`, `inject_suite_sets`, DNS mock (not a test module) |
| `known_failures.py` | `KNOWN_FAILURES`: standard-strict YAML case id → issue number, wrapped in `unittest.expectedFailure` by all YAML harnesses (never applied to the legacy set) |

The YAML harnesses scan `standard-strict/` and `legacy/` for `*.yaml` files matching their `suite_type` and synthesise one `unittest.TestCase` method per case at import time. Adding a new `*.yaml` file with the right `suite_type` is picked up automatically. The harnesses validate all YAML keys at load time and raise `ValueError` on unknown fields.

Known draft-05 failures (issue #85, plan #86): YAML cases listed in `test/known_failures.py` and plain unittest tests marked `@unittest.expectedFailure  # draft-05 #NN` are expected to fail until issue #NN is implemented. An expected failure that passes is an *unexpected success* and fails the run, so an implementation PR must remove its own entries/markers. The plan is complete when `KNOWN_FAILURES` is empty and no `draft-05` marker is left.

Cases whose pre-draft-05 expectation contradicts draft-05 live twice under the same id: the draft-05 expectation in `standard-strict/` (annotated `# draft-05 (#NN): <reason>`, usually in `KNOWN_FAILURES`), today's behaviour in `legacy/` (annotated `# Legacy behaviour. Under draft-05 (#NN) instead: <reason>`). The issues that change such outcomes (#66, #70, #74, #75, #78, #82, #87) are blocked by #90 (`compliance_mode`): they implement draft-05 under `standard-strict` only, and the legacy set must keep passing. The harnesses always pass `compliance_mode` (`"standard-strict"` for the strict set, `"legacy"` for the legacy set). A new test goes into `legacy/` only if it pins down pre-draft-05 behaviour that draft-05 changes; everything else goes into `standard-strict/`.

Prefer YAML for new tests that describe protocol behaviour, so other implementations can reuse them; keep Python tests for Python-API specifics only.

`harness_utils.py` uses a `try/except ImportError` import idiom so it works both under pytest (package-relative import) and `unittest discover` (top-level import).

### Conflict resolution rules

When applying a template, existing zone records are marked `_delete=1` based on type-specific rules:
- **A/AAAA**: deletes same-host records of same type
- **CNAME**: deletes all non-NS records at that host
- **APEXCNAME**: always targets apex (`@`); deletes A, AAAA, CNAME, MX, TXT, REDIR301, REDIR302 at `@`; uses `pointsTo` field (not `data`) in template records
- **TXT**: deletes based on `txtConflictMatchingMode` (None/All/Prefix)
- **SPFM**: merges `spfRules` into the SPF TXT record at the host (TXT data exactly `v=spf1` or starting with `v=spf1 `, case-insensitive, both modes) and marks the old one `_delete`; with no SPF record it creates `v=spf1 <rules> ~all` (template TTL, default 6000); a merge keeps the existing TTL; nothing changes if all rules are already present (#78; under `standard-strict` the existing record is returned unchanged and handled as an identical record, #75). Under `standard-strict` (draft-05 §6.2, §9.4): `spfRules` are validated after substitution as RFC 7208 terms (light check: known mechanism/modifier name, non-empty argument, valid macro syntax; no IP/CIDR/domain-end checks); empty `spfRules`, `v=...`, `all` and `redirect=` are rejected; unknown modifiers and one `exp=` are accepted. The merge is term-level: new terms not already present (normalised: names case-insensitive, `+` = no qualifier, domain case-insensitive outside macros) are prepended in order, and the record is rebuilt as `v=spf1` + new terms + existing terms (original order/text, single spaces). `InvalidData` for invalid `spfRules` and for an unmergeable existing record (invalid term, `redirect=`, two `exp=`, more than one SPF record at the host) or a merge giving two different `exp=`. A missing `all` or an `all` that is not last is mergeable. Least-restrictive rule (both modes, draft-05 SPFM section): the same mechanism apart from its qualifier (not `all`, not modifiers) is kept once with the least restrictive qualifier (`+`/none > `?` > `~` > `-`), across `spfRules` and the existing record; an existing rule keeps its position and only its text is replaced; on a tie the earlier term stays. Under `legacy`: the same term-level merge and rebuild (also for new records), but no validation and no unmergeable checks; terms that do not parse are compared as exact strings, and the first SPF record at the host is used. Non-essential SPF record (#77, both modes): the ownership entry of an SPFM contribution always has `essential: OnApply` (the template's `essential` on the SPFM record is ignored), so changing or deleting the SPF record never cascades (legacy: the SPF record's `_dc.essential` is `OnApply`). SPF provenance (#77, `standard-strict` multi-aware only): SPFM records are validated and collected in the template loop (one contribution per instance and host, terms de-duplicated) and the SPF records are built at the end by `_spf_recompute` (after re-apply removal, sharing and the cascade). Each contributing instance has its own `_dc2` entry with `essential: OnApply` and `spfTerms` (list of its terms after substitution). Terms not contributed by an instance (pre-existing record, or a record owned only by non-SPFM entries, or added by hand) are the base, stored in the sentinel `{preExisting: true, spfTerms: [...]}` (constant `DC2_SPF_TERMS_KEY`); a record created by a template has no stored base, its implicit base is `["~all"]`. The record is recomputed by folding base and contributions in `_dc2` order with `merge_spf_terms` whenever an SPFM is applied at its host or a contributing instance is removed (re-apply or cascade); so rules of a removed/replaced instance are dropped and a base qualifier loosened by it is restored. Hand edits are absorbed first (`_spf_absorb`): terms only in the record join the base, base terms whose rule was removed by hand leave it, contributed terms removed by hand come back while their instance is applied. If only the term order would differ, the data is kept; a changed record (data or `_dc2`) is delete + add with the existing TTL; with no contribution and no stored base the record is deleted. `_dc2_remove_instances` skips tracked SPF records (`_spf_tracked`). Non-multi-aware calls are unchanged. Helpers (reused by #77): `is_spf_record`, `parse_spf_term`, `spf_term_key`, `parse_spf_rules`, `parse_spf_record`, `merge_spf_terms`, `build_spf_record` in `DomainConnectImpl.py`
- **MX/SRV**: deletes same-host records of same type. An SRV `target` of `.` ("service not available"), literal or after substitution, is accepted and emitted as `data: .` in both compliance modes (draft-05 §6.2, #71)
- **NS**: conflicts with all records of same host or hosts below the delegation point (zone cut)
- **Custom/unknown types** (CAA, TYPE256, etc.): no conflict deletion — record is simply added; `data` supports `%variable%` substitution and `@`/empty resolves to fqdn
- **Identical records** (draft-05 §10.4.1.3, #75): a resolved template record identical to an existing zone record (same type, name and data fields; `ttl`, `_dc`, `_dc2` and flags ignored) is never a conflict.
  - `standard-strict`: after all template records are processed and before the essential cascade (`_share_identical_records`), such a zone record has its conflict `_delete` cleared — even if another record of the same template would conflict with it — the existing record (with its TTL) is kept and the new record is not added; without an owner change it appears only in `final_records`. Multi-aware, the new owner entry is appended to its `_dc2` (once per instance; an unowned record first gets the `preExisting` sentinel), and its previous owners are not cascaded because of it; because its `_dc2` changed, it is reported as delete + add (#77 Q5(2)). A record flagged `_replace` (re-apply of a non-multiInstance template whose only owner was the previous instance) is not matched: it is deleted and the new record added. SPFM: if the rules are already in the SPF record, that record is kept the same way (`process_spfm_record(..., strict=True)` returns it unchanged; multi-aware SPF records are handled by `_spf_recompute` instead, #77).
  - `legacy`: identical records are skipped only in non-multi-aware calls and only if no conflict rule already marked the zone record `_delete` (so e.g. an identical A record is deleted and re-added); multi-aware calls never skip.

### Development rules
- NEVER work directly on `master`. Before making any code or test change, create and switch to a new feature branch (e.g. `fix/issue-<n>-<short-desc>`) — even if nothing will be committed yet.
- The feature branch must be created from a clean `master`: if `master` has uncommitted changes, stop and ask the user — never stash or discard existing work. If already on a branch other than `master`, continue on it only if it belongs to the issue/task being worked on; otherwise stop and ask the user — never switch branches on your own.
- TDD: for bug fixes, first cover the bug with a failing test, then fix.
- TDD: for new functions, first write the interface and a failing test, only then implement.
- if asked to check or develop test, look only in the test code and test definition files. NEVER analyse the code to see how the code bahaves. It is ok or even desired for test code to fail after adding or modifying a test (test driven development).
- if a newly written or modified test fails unexpectedly, do NOT silently correct it — stop and ask the user whether the failure indicates an error in the test itself (wrong expectation) or a real implementation bug that should be fixed. Only correct the test after the user confirms it is wrong.
- when asked to add a test of a certain pattern add a test for each RR type, incl. custom RR type, unless explicitly asked to only consider one RR type. The full set of RR types is: A, AAAA, CNAME, APEXCNAME, TXT, MX, NS, SRV, and at least one custom type (e.g. CAA). Note that SRV uses `name` (not `host`) in template_records, and some patterns (e.g. empty name) may be invalid for SRV due to protocol constraints — use `InvalidData` as the expected outcome in those cases rather than skipping the type.
- develop code only when asked
- when adding support for a new RR type, update **both** `process_records` (the processing/conflict logic in `DomainConnectImpl.py`) **and** `get_records_variables` (the variable extraction function in the same file). Omitting either causes runtime errors or silent variable extraction failures for that type.
- after changing `apply_template`, `process_records`, or `resolve_variables`, run the PR regression-check tool (`tools/pr_regression_check/`, see its README) before considering the change done. It runs a `legacy` and a `standard-strict` pass (both by default; `--compliance-mode` selects one), compares DNS data only (`_dc`/`_dc2` ignored), and exits non-zero if either fails. Treat a new failure in either pass like an unexpectedly failing test: stop and ask the user. Intended draft-05 differences in the strict pass go in `overrides.standard-strict.json` (legacy ones in `overrides.legacy.json`), only after the user confirms; an intended rejection (the link now raises, e.g. `InvalidData`) is recorded as an `expect_error` entry (`--add-to-override-error`). The tool's own unit tests are in `tools/pr_regression_check/test_check_pr_regressions.py`.