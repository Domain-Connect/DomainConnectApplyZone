# Issue #81: validate_template syntax checks (draft-05 MUSTs)

Part of plan #86, the last issue. Branch `fix/issue-81-validate-template`, from
and targeting `spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`
(54b4431). Builds on #63 (crit), #69 (tokenizer), #70 (SRV), #72 (numeric),
#79 (record names), #80 (sync domains). #73 (CNAME exclusivity) is still open
in parallel; this issue stays out of `process_records`.

## Goal
`DomainConnectTemplates.validate_template` (also used by `create_template` /
`update_template`) enforces the draft-05 §3/§6.1/§6.2/§9.1.2 syntax MUSTs
without an external `template.schema`. Unknown unprefixed / `vnd.` properties
and fields stay accepted (§6.1.1, §6.2.1). Remove the 25 #81 entries from
`test/known_failures.py`.

## Rule list (issue body + comments from #69, #72; plan notes from #63, #70, #79, #80)
Corpus = 3641 distinct template versions from the regression cache (3403 PRs).
"Corpus" column: templates that pass today and fail the rule (prototype).

| # | Rule | Source | Spec | Corpus |
|---|------|--------|------|--------|
| R1 | providerId/serviceId are `dc-id` (`[A-Za-z0-9._-]`, 1-63); required | issue | §3, §6.1 | 0 |
| R2 | groupId is `dc-id`, no variables | issue | §6.2 | 0 |
| R3 | template `crit` not empty; entries `dc-template-property` | issue, #63 Q8 | §6.1 | 0 |
| R4 | record `crit` not empty, no variables; entries `dc-record-field` | issue, #63 Q8 | §6.2 | 0 |
| R5 | `version` is `dc-version` (JSON int >= 1, not bool/string) | issue | §6.1 | 0 |
| R6 | `templateSpecVersion` is `dc-version` | issue | §6.1 | 0 |
| R7 | `logoUrl` is an `https` URI | issue | §6.1 | 0 |
| R8 | providerName/serviceName `dc-display-name` (1-255 Unicode Assignables); required | issue | §3, §6.1 | 0 |
| R9 | description/variableDescription `dc-description-text` (<= 2048) | issue | §3, §6.1 | 0 |
| R10 | variable names: `variable-name` grammar (done by #69) and not a reserved apply param (`dc-predefined-param` except built-ins domain/host; `dc.`/`vnd.` are moot, a variable-name has no dot) | issue | §9.1.2 | 1 (`%key%`) |
| R11 | `type` is `dc-record-type` (uppercase, ends letter/digit, not `CLASS<n>`; or `TYPE<n>`) | issue | §3, §6.2 | 0 |
| R12 | `txtConflictMatchingMode` in None/All/Prefix | issue | §3 | 0 |
| R13 | `txtConflictMatchingPrefix` required with Prefix; `dc-conflict-prefix` (`%x21-7E`, no variables) | issue | §3, §6.2 | 4 (trailing / inner space) |
| R14 | `@` only alone in host/name/pointsTo/target | issue | §3 | 0 |
| R15 | `@` not in A/AAAA/NS pointsTo | issue | §9.1.2 | 0 |
| R16 | record field names `dc-record-field` | issue | §6.2.1 | 0 |
| R17 | required fields per type (Table 1) | issue | §6.2 | 0 (with Q3 a); 358 if TXT mode required |
| R18 | `essential` in Always/OnApply | issue | §3 | 1 (`"No"`) |
| R19 | numeric literals: ttl `dc-ttl-tmpl`, priority/weight/port `dc-uint16-tmpl` (#72 rules) or one `%variable%` | #72 comment | §3, §6.2 | 0 |
| R20 | SRV protocol/service literals (`is_valid_srv_protocol` / `is_valid_srv_service`) | #70 plan | §3, §6.2 | 0 |
| R21 | literal host/name/pointsTo/target names (`is_valid_record_name`, #79); literal A/AAAA IP | #79 plan / extra | §6.2 | 0 |
| R22 | `%` usage in never-substituted fields (`_NO_VAR_FIELDS`, already done) | #69 comment | §3 | 0 (unchanged) |
| X1 | template property names `dc-template-property` | extra | §6.1.1 | 0 |
| X2 | `data` not present on Fully Specified / Computed types other than TXT | extra | §6.2 | 0 |
| X3 | boolean properties (syncBlock, shared, sharedProviderName, sharedServiceName, multiInstance, warnPhishing, hostRequired) are JSON booleans | extra | §6.1 | 0 |
| X4 | literal `spfRules` (no variable) pass `parse_spf_rules` | extra | §6.2 | 0 |
| X5 | string fields (host, name, pointsTo, target, data, spfRules, protocol, service, ...) are JSON strings | extra | §6.2 | 0 |

Unit-test fixture impact: `TestDomainConnectTemplates.template_base` has an SRV
record with `protocol: 'UDP'` and `service: 'foo.com'`; R20 makes
`test_validate_template_success` (and the tests deriving from the fixture)
fail. Needs a fixture change (Q7).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR (#120) | done |
| 2 | Read issue, comments, spec, plans; corpus scan with prototype rules (scratchpad, not committed) | done |
| 3 | Design decisions from the user | done |
| 4 | Tests: 447 new YAML `d05_vt_*` cases; `d05_vt_txt_conflict_prefix_variable` flipped to valid (Q4); harness expects InvalidTemplate only (Q10); fixture SRV `_udp`/`_foo` (Q7); `test_invalid_provider_service_id` -> InvalidTemplate (Q10); 4 new unit tests (Q10-Q12); failing before impl. as expected | done |
| 5 | `validate.py` syntax helpers; `DomainConnectTemplates.py` `check_template_properties`, `check_record_syntax`, `check_template_syntax`; `txtConflictMatchingPrefix` removed from `_NO_VAR_FIELDS` | done |
| 6 | Removed the 25 #81 known failures (KNOWN_FAILURES now empty). Fixtures of `test_update_template_not_found` / `test_create_template_already_exists` got providerName/serviceName (required, Q1). pytest 2199 passed; unittest discover OK | done |
| 7 | Corpus re-check: after Q14 2 of 3641 rejected: PR 779 (R18 essential "No"), PR 2638 (R10 `%key%`); every other rule 0 | done |
| 8 | CLAUDE.md, README.adoc | done |
| 9 | Merge target (incl. #73 when it lands), ready, CI, merge | open |

## Findings
- `validate_template` today: providerId/serviceId charset (InvalidData, no
  length limit; KeyError if missing), sync domains (#80), optional schema, crit
  (#63), `%` in `_NO_VAR_FIELDS` (any type), `_INT_VAR_FIELDS` single-var regex,
  then `get_variable_names` (tokenizer, all records). Stops at the first error.
- Corpus: all 3641 pass today. Prototype new failures: 6 templates total
  (R10 1, R13 4, R18 1). TXT records without `txtConflictMatchingMode`: 358
  templates; without `txtConflictMatchingPrefix`: 1350.
- Spec inconsistencies (for the spec findings list):
  - Table 1 lists `txtConflictMatchingMode` / `txtConflictMatchingPrefix` as
    required for TXT, but §6.2 gives the mode a default (None) and the prefix
    only matters for Prefix.
  - `dc-conflict-prefix` excludes space, but real DKIM prefixes contain spaces
    (`v=DKIM1; k=rsa; p=`).
  - §6.2 "data MUST NOT be present" for Fully Specified / Computed types vs
    §6.2.1 "MUST ignore any recognized field that is not defined for the
    record's type".
  - Table 1 has no APEXCNAME/REDIR rows (library extensions).

## Open questions
None.

## Decisions (user, via coordinator, 2026-12-13)
- Q1: R1-R9, R11, R12, R14-R16, R19, R21 as listed.
- Q2 (b) changed: variables named after any dc-predefined-param except
  domain/host are rejected, matched case-insensitively. PR 2638 (outflare.ai/dkim) fails.
- Q3 (a): TXT requires host, data, ttl; mode optional; prefix required only with Prefix.
- Q4 (b): prefix is %x20-7E, non-empty; sub-question changed: '%' allowed in the
  prefix (grammar), so txtConflictMatchingPrefix leaves `_NO_VAR_FIELDS`.
- Q5 (a): essential only Always/OnApply. PR 779 (mailaura.io) fails.
- Q6 (a): type-specific checks only on types defining the field.
- Q7 (a): strict SRV literals; fixture protocol '_udp', service '_foo'.
- Q8: in X1, X3, X4, X5, X6; out X2, X7.
- Q9 (b): unsupported templateSpecVersion refused (check_template_spec_version).
- Q10 (b): InvalidTemplate for everything incl. providerId/serviceId.
- Q11 (a): first error, message names record index and field.
- Q12 (a): code checks always run; schema first when present.
- Q13 (a): no compliance_mode; validate/create/update_template only.
- Spec findings recorded by the orchestrator.

## Questions asked (answered above)
Corpus = 3641 distinct real template versions from the regression cache. All pass `validate_template` today. With every rule as recommended below, 6 would be rejected (Q2, Q4, Q5). Each question gives options and a recommendation (**R**).

**Q1. Rules with no corpus impact: accept as listed?** These are R1-R9, R11, R12, R14-R16, R19 and R21 in the rule table. The interpretation details are:
- Missing providerId/serviceId/providerName/serviceName/records raises InvalidTemplate (today: KeyError, or not checked).
- providerId/serviceId/groupId: `[A-Za-z0-9._-]{1,63}`, string.
- version/templateSpecVersion: JSON int >= 1 (bool, float and string `"1"` are rejected).
- logoUrl: a string that is a valid URI (validators.url) with scheme https (case-insensitive).
- providerName/serviceName: 1-255 code points. description/variableDescription: at most 2048. All must be Unicode Assignables. My reading of RFC 9839 §4.3: no surrogates, no noncharacters, no C0 controls except TAB/LF/CR, no DEL, no C1.
- crit: template crit is non-empty, entries are `dc-template-property`. Record crit is non-empty, entries are `dc-record-field`, which also rules out variables. Apply-time crit is unchanged (#63 Q6).
- type: `dc-record-type`, case-sensitive (lowercase `a` is rejected; `CLASS1` and `FOO-` are rejected; `TYPE65` is accepted).
- txtConflictMatchingMode: exactly None/All/Prefix.
- `@` must stand alone in the literal parts of host/name/pointsTo/SRV target. This also applies when the field mixes literal text and variables. The REDIR target (a URL) is excluded. `@` is not allowed as A/AAAA/NS pointsTo.
- Record field names are `dc-record-field`: unprefixed alphanumeric, or `vnd.` followed by ALPHA labels.
- ttl/priority/weight/port use the #72 rules: JSON int (not bool) or a digit string, no leading zero, or exactly one `%variable%` (via the tokenizer). uint16 max is 65535. ttl gets no upper bound here (apply clamps it, #72 Q6).
- Literal (variable-free) host/name/pointsTo/target are checked with the #79 helpers. A literal A/AAAA pointsTo must be an IPv4/IPv6 address.
**R: yes, as listed.**

**Q2. Reserved variable names (R10).** One real template uses `%key%`: outflare.ai/dkim, Templates PR 2638.
- (a) Reject every `dc-predefined-param` name except the built-ins `domain`/`host`, with an exact-case match. `dc.`/`vnd.` cannot occur, because a variable-name has no dot. **R**
- (b) As (a), but match case-insensitively (no extra corpus hits).
- (c) No check.

**Q3. TXT required fields.** Table 1 lists txtConflictMatchingMode/Prefix as required, but §6.2 gives the mode a default of None.
- (a) host, data and ttl are required. The mode is optional. The prefix is required only with mode Prefix. Record a spec finding. Corpus: 0. **R**
- (b) Table 1 literally: 358 real templates fail on the mode and 1350 on the prefix.

**Q4. txtConflictMatchingPrefix grammar** (`dc-conflict-prefix` = `%x21-7E`, no space). Four real templates have a space:
- vohtrah.com/mailgun-sender (PR 1131): `k=rsa; p=`
- hyperzod.com/email (PR 3356): `v=DKIM1; k=rsa; p=`
- hyperzod.com/marketing-mail-branded (PR 3323): `v=DKIM1; k=rsa; p=`
- senddio.com/emailconfiguration (PR 2846): `postal-verification `

Options:
- (a) Strict `%x21-7E`, so these 4 are rejected.
- (b) Allow space as well (`%x20-7E`), non-empty, and record a spec finding. **R**
- (c) Check only non-empty and no variables.

Sub-question: `%` in the prefix. Keep today's rule (any `%` is rejected) **R**, or follow the grammar (a lone `%` is allowed).

**Q5. essential grammar (R18).** One real template has `essential: "No"`: mailaura.io/email-sending, PR 779. At apply time this behaves like OnApply.
- (a) Reject. **R**
- (b) Accept.

**Q6. Which records the type-specific checks apply to.** §6.2.1 says to ignore fields that are not defined for the type.
- (a) Type-specific field checks (txtConflict*, priority/weight/port, protocol/service, pointsTo, target, data, spfRules, required fields) run only on the types that define those fields. Protocol-level fields (type, groupId, essential, crit) and field-name syntax are checked on every record. Today's `%` checks (`_NO_VAR_FIELDS`, `_INT_VAR_FIELDS`, which apply to any type) stay as they are. **R**
- (b) Check every field wherever it appears.

**Q7. SRV protocol/service literals (R20).** validate_template has no mode.
- (a) Strict form: `tcp` without `_` is rejected, as in standard-strict apply. Corpus: 0. This needs a unit-test fixture change: `TestDomainConnectTemplates.template_base` SRV `protocol: 'UDP'` becomes `'_udp'`, and `service: 'foo.com'` becomes `'_foo'`. Without the change, `test_validate_template_success` and the tests based on that fixture fail. **R**
- (b) Lenient: `tcp` accepted, as in legacy. The service fixture still has to change.
- (c) No SRV literal checks.

**Q8. Extra rules not in the issue** (all with corpus impact 0). Decide in or out for each:
- X1: template property names must be `dc-template-property` (§6.1.1). **R in**
- X2: `data` present on A/AAAA/CNAME/MX/NS/SRV/SPFM is rejected (§6.2 "MUST NOT be present"). It conflicts with the §6.2.1 ignore rule. **R out**, and record a spec finding.
- X3: boolean properties (syncBlock, shared, sharedProviderName, sharedServiceName, multiInstance, warnPhishing, hostRequired) must be JSON booleans. **R in**
- X4: literal (variable-free) spfRules must pass `parse_spf_rules` (the #78 draft-05 rules). **R in**
- X5: string-typed record fields must be JSON strings (today a non-string host gives a raw TypeError). **R in**
- X6: required fields for the library's own types: APEXCNAME pointsTo+ttl, REDIR301/302 host+target, SPFM host+spfRules (no ttl). **R in**
- X7: warnPhishing "MUST NOT be set in new templates". 22 real templates set it, and it is not a syntax rule. **R out**

**Q9. templateSpecVersion value.**
- (a) Syntax only: `2` passes validate_template and is refused at apply.
- (b) Also refuse unsupported versions, reusing `check_template_spec_version`. Such a template cannot be applied by this library. **R**

**Q10. Error type.**
- (a) InvalidTemplate for all new rules. The existing providerId/serviceId check keeps raising InvalidData, and its new 63-octet limit raises InvalidData too.
- (b) InvalidTemplate for everything, including providerId/serviceId. This updates `test_invalid_provider_service_id` and is consistent with #80 Q4(b). Callers that catch InvalidData for a bad providerId would need a change. **R**

**Q11. First error or all errors.**
- (a) Stop at the first error, as today. The message names the record index and the field. **R**
- (b) Collect every error and raise one InvalidTemplate with an `errors` list.

**Q12. Schema vs code checks.**
- (a) The code checks always run. When a `template.schema` exists, it is validated as well, first (as today). The order is: providerId/serviceId, sync domains, schema, crit, the new checks, then variables. **R**
- (b) The code checks run only when there is no schema.

**Q13. Mode and scope.**
- (a) No compliance_mode, consistent with #80 Q3. The rules apply to validate_template, create_template and update_template only. apply_template, process_records and get_variable_names are unchanged. **R**
- (b) Add compliance_mode to validate_template, with legacy keeping today's checks.

## Questions round 2 (answered)

**Q14. txtConflictMatchingPrefix when the mode is not Prefix.** The corpus check with
the implementation rejects one template more than expected: gb7synq.com/mail
(Templates PR 3081), a TXT record with `txtConflictMatchingMode: All` and
`txtConflictMatchingPrefix: ""`. The implementation checks the prefix grammar
(non-empty, %x20-7E) whenever the field is present on a TXT record. The corpus
has 2 records with a prefix and a mode other than Prefix.
- (a) Check the prefix grammar only when the mode is Prefix; otherwise the
  prefix is ignored (it has no meaning, as with Q6). Corpus: only PR 779 and
  PR 2638 are rejected. **Recommended.**
- (b) Check the prefix whenever it is present on a TXT record (as implemented
  now): PR 3081 is rejected as well.

## Decisions round 2 (user, via coordinator)
- Q14 (a): the prefix is checked only with mode Prefix; PR 3081 passes
  (YAML `d05_vt_txt_prefix_empty_mode_all`, `d05_vt_txt_prefix_invalid_mode_absent`).
- logoUrl via validators.url (localhost rejected): confirmed.
- Fixture edits in test_update_template_not_found / test_create_template_already_exists: accepted.
- Built-in variables: exactly `domain`, `host`, `fqdn`; reserved names
  matched case-insensitively against dc-predefined-param (includes domain,
  host), so `%Domain%`/`%HOST%` are rejected; `fqdn` is not reserved, so
  `%FQDN%` is an ordinary variable (YAML `d05_vt_var_fqdn_other_case`,
  `d05_vt_var_host_other_case`). General case sensitivity of variable names:
  spec finding (orchestrator).

## Final state
- KNOWN_FAILURES is empty; no `@unittest.expectedFailure # draft-05` markers.
- No change to apply_template / process_records / resolve_variables, so the
  regression tool is not required.
