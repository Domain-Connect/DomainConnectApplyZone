# Issue #63: `crit` must-understand markers (template and record level)

Part of plan #86. Branch `fix/issue-63-crit`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`. #81 (template
validation MUSTs) builds on it.

## Goal
Decision D8 (#63 comment, #86):
1. Understood set: every template property (§6.1) and record field (§6.2) defined
   in draft-05 counts as understood, including properties the caller handles
   (`providerName`, `logoUrl`, `syncRedirectDomain`, `sharedProviderName`, ...),
   plus the REDIR301/REDIR302/APEXCNAME fields the library supports. Callers can
   declare extension names they implement (e.g. `vnd.example.foo`). Any other name
   listed in `crit` and present in the template / record rejects the template.
2. Record-level `crit` is checked on all records, including those excluded by
   groupId filtering; a failure rejects the whole template (spec#233).
Document that a caller relying on (1) must implement the caller-side properties.

Tests (already written in #85, all standard-strict): the 19 cases mapped to 63 in
`test/known_failures.py` (`draft05_apply_template_tests.yaml`,
`draft05_process_records_tests.yaml`). The harnesses already pass
`understood_extensions` to `DomainConnect(...)` and to `process_records(...)` when
a case sets it, and expect `InvalidTemplate`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done |
| 2 | Collect design questions, ask user | done (round 1); Q8 details open |
| 3 | Tests: remove #63 known failures (19); add `CritTests` in test_DomainConnect.py (both modes, per RR type, API, order); see them fail | done (44 failing before impl.) |
| 4 | Implement apply/process_records part (`check_understood_extensions`, `check_template_crit`, `check_record_crit`, constructor + `process_records` keyword) | done; 1 test failing, see BLOCKED Q-T |
| 4b | `validate_template` part (Q8) | BLOCKED (Q8.1) |
| 5 | Full test suite + regression check (both passes) | apply part, after merging e7ee6ff (#72; mechanical conflict, both keywords kept): pytest 1311 passed / 80 xfailed / 1 failed (Q-T); regression legacy 2725/2725, strict 2725/2725 OK |
| 6 | CLAUDE.md | done for apply part; validate_template part pending |
| 7 | Merge target, PR ready, CI, merge | todo |

## Findings
- Baseline at b7d2741: 1009 passed, 161 xfailed.
- No template in the regression corpus (3403 PR snapshots) uses `crit` or any
  `vnd.` name, so the check changes no replayed outcome in either mode.
- Unknown `vnd.*` / unprefixed fields without `crit` are already ignored and never
  copied to the output records (`d05_vnd_field_without_crit_ignored` passes).
- The library reads no template property or record field outside draft-05.
- REDIR301/REDIR302 expansion copies all attributes of the template record
  (including `crit` and `vnd.*`) onto the caller's `redirect_records`.

## Questions round 1 (answered, see Decisions)

**Q1. API for the caller-declared extension names.**
- (a) Keyword `understood_extensions=None` on `DomainConnect(...)` (stored as
  `self.understood_extensions`, used by `apply_template`) and on
  `process_records(...)`. One set covers template properties and record fields.
  This is what the #85 harnesses already pass. **Recommended.**
- (b) As (a), plus a per-call override on `apply_template`.
- (c) Separate sets for template properties and record fields.
Sub-question, value checking: recommend accepting any iterable of `str` (list,
tuple, set, frozenset); a bare `str` or a non-`str` element raises `ValueError`
(so `"vnd.x"` is not read as characters). Names are not restricted to `vnd.`: a
caller may implement a future unprefixed standards-track extension. Alternative:
accept only `vnd.` names, `ValueError` otherwise.

**Q2. Exception.**
- (a) `InvalidTemplate` (the #85 tests expect it; consistent with
  `templateSpecVersion` / `syncBlock`). **Recommended.**
- (b) A new subclass, e.g. `UnsupportedCritical(InvalidTemplate)`, so callers can
  tell "valid template we cannot apply" from "broken template"; still passes the
  tests. Needs a CLAUDE.md exception entry and export.

**Q3. Where the check runs and in what order.**
- `apply_template` pre-flight: template-level `crit` and record-level `crit` of all
  records (group filtering ignored). Recommended position: after
  `templateSpecVersion`, before `syncBlock` (order: `mode`, `templateSpecVersion`,
  `crit`, `syncBlock`, `hostRequired`, signature), so an unsupported template is
  reported before caller-side errors (`HostRequired`, `InvalidSignature`).
- `process_records`: record-level `crit` of all template records, first thing
  after `check_compliance_mode` (before the #66 `check_group_ids_match`, before REDIR
  expansion). With `apply_template` the record check then runs twice (cheap,
  idempotent). Caller-supplied `redirect_records` are not checked (they are the
  caller's own records, not template records).
- Alternative: records checked only in `process_records` (then `HostRequired` /
  `InvalidSignature` win over a record-level crit failure in `apply_template`).
Recommend the first variant.

**Q4. Compliance modes (legacy outcome change).**
- (a) Both modes. CLAUDE.md names `crit` as a check today's behaviour does not
  contradict. Legacy change: a template whose `crit` lists a present name the
  library does not understand was applied before and now raises
  `InvalidTemplate`. No corpus template is affected. **Recommended.** The YAML
  cases run only in `standard-strict`, so I would add a few Python tests with
  `compliance_mode="legacy"` (template and record level) to pin it.
- (b) `standard-strict` only; legacy keeps ignoring `crit`.

**Q5. Exact understood sets.**
- Template level (§6.1, Table 6): `providerId`, `providerName`, `serviceId`,
  `serviceName`, `version`, `templateSpecVersion`, `logoUrl`, `description`,
  `variableDescription`, `syncBlock`, `shared`, `sharedProviderName`,
  `sharedServiceName`, `syncPubKeyDomain`, `syncRedirectDomain`, `multiInstance`,
  `warnPhishing`, `hostRequired`, `crit`, `records`. The deprecated `shared` and
  `warnPhishing` count as understood (defined in draft-05). Confirm.
- Record level: one global set of all §6.2 fields, regardless of the record's
  type: `type`, `groupId`, `essential`, `host`, `name`, `pointsTo`, `ttl`, `data`,
  `txtConflictMatchingMode`, `txtConflictMatchingPrefix`, `priority`, `weight`,
  `port`, `protocol`, `service`, `target`, `spfRules`, `crit` (covers REDIR
  `target` and APEXCNAME `pointsTo`).
  - (a) global set (D8 wording: "every record field defined in §6.2").
    **Recommended.**
  - (b) per-type set (Table 1): e.g. `crit: [priority]` on an A record that has a
    `priority` field rejects, since the library ignores `priority` for A (§6.2.1
    "MUST ignore any recognized field that is not defined for the record's type").
    Custom types would get Generic (`host`, `data`, `ttl`) plus protocol-level fields.

**Q6. Malformed `crit` at apply time.** #81 adds the syntax MUSTs (non-empty, no
variables in record `crit`, entry syntax) to `validate_template`. At apply time:
- (a) Not a list, or a non-string entry: `InvalidTemplate` (a marker that cannot be
  read must not be ignored, fail safe). An empty list and variable-like entries are
  left to #81 (an empty list lists nothing; `"%x%"` is taken literally and is
  understood unless a field of that name is present). **Recommended.**
- (b) Also reject an empty `crit` and variables in record `crit` at apply time.
- (c) Ignore malformed `crit` at apply time entirely (only #81 checks it).

**Q7. "Present"** means the key exists in the template / record, whatever its value
(`null` included). Recommended; alternative: a `null` value counts as absent.

**Q8. Other entry points.** Recommend no `crit` check in
`DomainConnectTemplates.validate_template`, `get_variable_names` or
`get_records_variables`: whether a template can be applied depends on the caller's
extensions, while validation is a syntax check (#81 adds the syntax MUSTs).
Alternative: give `validate_template` an `understood_extensions` argument too.

**Q9. Unknown non-crit `vnd.*` and unprefixed fields** stay ignored and are not
copied to output records (today's behaviour, both modes). Confirm. Note: REDIR
expansion copies them (and `crit`) onto the caller's `redirect_records` before
processing; they do not reach the output. No change proposed.

## Decisions (user, round 1)
- Q1 (a): keyword `understood_extensions=None` on `DomainConnect(...)` (stored,
  used by `apply_template`) and on `process_records(...)`; one set for template
  properties and record fields. Value check: any iterable of `str` (not only
  `vnd.` names); a bare `str` or a non-`str` element raises `ValueError`
  (sub-option confirmed by the user).
- Q2 (a): `InvalidTemplate`.
- Q3: as proposed. `apply_template` pre-flight order: `mode`,
  `templateSpecVersion`, `crit` (template + all records), `syncBlock`,
  `hostRequired`, signature. `process_records` checks record `crit` of all
  template records right after `check_compliance_mode` (before
  `check_group_ids_match` and REDIR expansion). Caller `redirect_records` are
  not checked.
- Q4 (a): both compliance modes; add Python tests with `compliance_mode="legacy"`.
- Q5: template-level list confirmed; record level (a), one global set of all
  §6.2 fields.
- Q6 (a): `crit` not a list or with a non-string entry -> `InvalidTemplate`;
  empty list / variables left to #81.
- Q7: a key is present whatever its value (`null` included).
- Q8 CHANGED: `DomainConnectTemplates.validate_template` also gets an
  `understood_extensions` argument; template- and record-level crit checks apply
  there too. Open details: see BLOCKED below.
- Q9: unknown non-crit fields stay ignored; redirects unchanged.


## Q8 choices (follow from the existing conventions)
- `validate_template(template, understood_extensions=None)`: default None = only
  the draft-05 names, as in `apply_template`. Value checked by
  `check_understood_extensions` (`ValueError`).
- Exception: `InvalidTemplate` (validate_template's convention for structural
  problems; same helpers `check_template_crit` as `apply_template`).
- Position: after the schema validation, before the variable checks.
- Template-level and record-level crit, all records (no groups in validation).
- Overlap with #81: #63 only adds the D8 check plus Q6(a) (`crit` not a list of
  strings -> `InvalidTemplate`, shared `_check_crit`). #81 adds empty `crit`,
  variables in record `crit` and entry syntax (dc-template-property /
  dc-record-field); its known failures `d05_vt_*crit*` stay mapped to 81.
- Tests: `understood_extensions` input key in the validate_template YAML harness;
  new `d05_vt_crit_*` cases in `draft05_validate_template_tests.yaml`
  (standard-strict; DomainConnectTemplates has no compliance_mode).
- Behaviour change: `validate_template` (and so `create_template` /
  `update_template`) now rejects a template whose `crit` lists a present name that
  is not understood. No corpus template uses `crit`.

## BLOCKED – decision needed (round 2)

**Q8.1. Where `validate_template`'s extension names come from.**
`create_template` and `update_template` call `validate_template` internally.
- (a) Only `validate_template(template, understood_extensions=None)`. Then
  `create_template` / `update_template` can never store a template whose `crit`
  lists a present caller extension.
- (b) Constructor `DomainConnectTemplates(template_path=None,
  understood_extensions=None)`, stored as `self.understood_extensions` and used by
  `validate_template`, `create_template` and `update_template`; the
  `validate_template` argument, when not None, replaces the stored set for that
  call. **Recommended** (same pattern as `DomainConnect`).
- (c) An `understood_extensions` argument on `validate_template`,
  `create_template` and `update_template`, no constructor argument.

**Q-T. A new test with a wrong expectation (my mistake, not a crit behaviour).**
`CritTests.test_redirect_records_not_checked` checks that the caller's
`redirect_records` are not crit-checked. It fails only on its count: I expected 1
new record, but a REDIR301 apply returns 2 (the redirect's A record and the
REDIR301 record itself; this is today's behaviour, unchanged by #63). No exception
is raised, so the crit part holds. Recommended: change the expectation to 2.
