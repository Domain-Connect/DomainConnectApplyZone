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

- **Zone records**: Dicts with `type`, `name`, `data`, `ttl`, and optional `_dc` (template provenance metadata), `_delete`, `_replace` flags. Types: A, AAAA, CNAME, APEXCNAME, NS, TXT, MX, SRV.
- **Templates**: JSON files named `{providerId}.{serviceId}.json` stored in `domainconnectzone/templates/`. They contain record definitions with `%variable%` substitution syntax.
- **Host resolution**: Template record names are relative to the applied host/domain. `@` means the apex. Variables `%domain%`, `%host%`, `%fqdn%` are always available.

### Module structure

- **[DomainConnectImpl.py](domainconnectzone/DomainConnectImpl.py)** — Main logic. Key entry points:
  - `DomainConnect(provider_id, service_id, template_path)` — loads a template from a file
  - `DomainConnect(template=...)` — loads from a dict directly
  - `.apply_template(zone_records, domain, host, params, ...)` — applies template, mutates zone_records with `_delete` flags and returns new records
  - `.verify_sig(qs, sig, key)` — verifies PKCS1v15/SHA256 signature for async flow
  - `resolve_variables(input_, domain, host, params, recordKey)` — resolves `%var%` substitution
  - `process_records(template_records, zone_records, domain, host, params)` — standalone function used by `apply_template`
  - `get_records_variables(template_records, group)` — returns required variable metadata from a template

- **[DomainConnectTemplates.py](domainconnectzone/DomainConnectTemplates.py)** — `DomainConnectTemplates(template_path)` class for enumerating/validating all templates in a directory. Validates against `template.schema` if present.

- **[sigutil.py](domainconnectzone/sigutil.py)** — `verify_sig`, `generate_sig`, `get_publickey`. Public keys are fetched from DNS TXT records at `{key}.{syncPubKeyDomain}` in a segmented format.

- **[qsutil.py](domainconnectzone/qsutil.py)** — `qs2dict(qs)` and `qsfilter(qs, filter_items)` for parsing/filtering query strings (used in the async signature flow).

- **[validate.py](domainconnectzone/validate.py)** — Input validation helpers for IP addresses, hostnames, and DNS record fields.

### Exceptions (all in `domainconnectzone` namespace)

`InvalidTemplate`, `HostRequired`, `InvalidSignature`, `MissingParameter`, `InvalidData`

### Test layout

Tests live in `test/` and use `unittest`. Test templates are in `test/test_definitions/templates/`. Tests mock DNS lookups (sigutil) with `unittest.mock.patch`.

| File | Purpose |
|------|---------|
| `test_DomainConnect.py` | Python-specific API tests (constructor, signatures, prompt, validator helpers) |
| `test_DomainConnectTemplates.py` | Template enumeration / validation |
| `test_sigutil.py` | Signature utility module |
| `test_qsutils.py` | Query-string utility module |
| `test_process_records.py` | YAML-driven harness — scans for `suite_type: process_records` files |
| `test_apply_template.py` | YAML-driven harness — scans for `suite_type: apply_template` files |
| `test_definitions/process_records_tests.yaml` | 265 language-agnostic process_records compliance tests |
| `test_definitions/process_records_apexcname_tests.yaml` | 7 process_records tests for APEXCNAME |
| `test_definitions/process_records_redir_tests.yaml` | 7 process_records tests for REDIR301/REDIR302 |
| `test_definitions/apply_template_tests.yaml` | 12 language-agnostic apply_template compliance tests |
| `test_query_string.py` | YAML-driven harness — `suite_type: query_string` (query-string parsing/filtering, `qsutil`) |
| `test_public_key.py` | YAML-driven harness — `suite_type: public_key` (public key assembly from TXT records, `sigutil.get_publickey`) |
| `test_verify_signature.py` | YAML-driven harness — `suite_type: verify_signature` (signature verification with DNS answers from YAML) |
| `test_validate_template.py` | YAML-driven harness — `suite_type: validate_template` (template syntax validation without schema) |
| `test_template_variables.py` | YAML-driven harness — `suite_type: template_variables` (variables of active records, `get_records_variables`) |
| `test_process_records_sequence.py` | YAML-driven harness — `suite_type: process_records_sequence` (several applies in a row on one zone) |
| `test_definitions/draft05_*_tests.yaml` | draft-05 conformance tests (#85), one file per suite type; each header documents the draft-05 fields (`ttl_policy`, `understood_extensions`, `mode`, inline `template`, `dns`, `crit`, `vnd.*`, `_dc2`) |
| `test_definitions/draft05_aligned_*_tests.yaml` | draft-05 aligned copies (`<id>_d05`) of existing cases that contradict draft-05 |
| `harness_utils.py` | Shared helpers for the two YAML harnesses (not a test module) |
| `known_failures.py` | `KNOWN_FAILURES`: YAML case id → issue number, wrapped in `unittest.expectedFailure` by all YAML harnesses; `CONTRADICTS_DRAFT05`: existing cases expected to fail once the issue is implemented |

The YAML harnesses scan the test directory for `*.yaml` files matching their `suite_type` and synthesise one `unittest.TestCase` method per case at import time. Adding a new `*.yaml` file with the right `suite_type` is picked up automatically. The harnesses validate all YAML keys at load time and raise `ValueError` on unknown fields.

Known draft-05 failures (issue #85, plan #86): YAML cases listed in `test/known_failures.py` and plain unittest tests marked `@unittest.expectedFailure  # draft-05 #NN` are expected to fail until issue #NN is implemented. An expected failure that passes is an *unexpected success* and fails the run, so an implementation PR must remove its own entries/markers. The plan is complete when `KNOWN_FAILURES` is empty and no `draft-05` marker is left.

Existing cases whose expectation contradicts draft-05 stay unchanged until their issue is implemented: each is annotated with a `# draft-05: expected to fail once #NN is implemented` comment, listed in `CONTRADICTS_DRAFT05`, and has an aligned copy `<id>_d05` in `draft05_aligned_*_tests.yaml`. The implementation PR removes the original and its map entry.

Prefer YAML for new tests that describe protocol behaviour, so other implementations can reuse them; keep Python tests for Python-API specifics only.

`harness_utils.py` uses a `try/except ImportError` import idiom so it works both under pytest (package-relative import) and `unittest discover` (top-level import).

### Conflict resolution rules

When applying a template, existing zone records are marked `_delete=1` based on type-specific rules:
- **A/AAAA**: deletes same-host records of same type
- **CNAME**: deletes all non-NS records at that host
- **APEXCNAME**: always targets apex (`@`); deletes A, AAAA, CNAME, MX, TXT, REDIR301, REDIR302 at `@`; uses `pointsTo` field (not `data`) in template records
- **TXT**: deletes based on `txtConflictMatchingMode` (None/All/Prefix)
- **MX/SRV**: deletes same-host records of same type
- **NS**: conflicts with all records of same host or hosts below the delegation point (zone cut)
- **Custom/unknown types** (CAA, TYPE256, etc.): no conflict deletion — record is simply added; `data` supports `%variable%` substitution and `@`/empty resolves to fqdn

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
- after changing `apply_template`, `process_records`, or `resolve_variables`, run the PR regression-check tool (`tools/pr_regression_check/`, see its README) before considering the change done. Treat a new failure like an unexpectedly failing test: stop and ask the user.