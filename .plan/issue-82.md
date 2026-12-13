# Issue #82: get_records_variables / get_variable_names and groups (plan #86)

## Goal
draft-05 §10.3: the variables a caller must supply for a groupId parameter are
those of all *active* records. Ungrouped records are always active; the groupId
parameter is a list of groups. `get_records_variables(template_records, group)`
and `DomainConnectTemplates.get_variable_names(..., group=...)` should use the
same active-record rule as `process_records` (`get_active_records(...,
compliance_mode=...)`), accept a list of groups (a single string stays
accepted), and stop printing the template record to stdout.

Known failures / expected failures to remove:
- YAML: `d05_vars_group_includes_ungrouped`, `d05_vars_group_list`
- unittest: `test_get_records_variables_single_group_string`,
  `test_get_records_variables_prints_nothing` (test_DomainConnect.py),
  `test_get_variable_names_group_includes_ungrouped`,
  `test_get_variable_names_group_list` (test_DomainConnectTemplates.py)

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree from target (f6fcd96), plan file, draft PR | done |
| 2 | Collect design questions, BLOCKED | in progress |
| 3 | Failing tests (YAML per RR type, strict + legacy as decided; unit tests) | todo |
| 4 | Implement in `get_records_variables` / `get_variable_names` | todo |
| 5 | Remove known failures / expectedFailure decorators, full test run | todo |
| 6 | Regression check (not required: apply_template/process_records/resolve_variables untouched; run anyway if cheap) | todo |
| 7 | CLAUDE.md + docstrings; PR ready, CI, merge | todo |

## Decisions
(none yet)

## BLOCKED – decision needed

### Q1. Ungrouped records with a group: strict-only or both modes?
Today, with `group='g1'`, records without `groupId` are skipped, in both modes.
`process_records` (legacy too) treats ungrouped records as always active, so
the legacy variable list misses variables that a legacy apply needs ->
`MissingParameter` at apply time.
Existing tests disagree:
- `test_get_variable_names_with_group` (test_DomainConnectTemplates.py) pins the
  old behaviour under `compliance_mode=LEGACY` (`{"d": None}`, comment: "Legacy
  behaviour ... contradicts draft-05").
- `test_get_records_variables_single_group_string` (test_DomainConnect.py, an
  expected failure for #82) runs in the default mode (legacy) and expects the
  ungrouped variable `ip` included.
Options:
- (a) Both modes (plain bug fix: legacy list then matches legacy apply).
  Change `test_get_variable_names_with_group` to expect `h` too.
- (b) Strict only. Legacy keeps skipping ungrouped records;
  `test_get_records_variables_single_group_string` must pass
  `compliance_mode=STRICT` (or move to a strict expectation).
Recommendation: (a). The legacy output is not usable for a legacy apply, so it
is a bug rather than an outcome users rely on.

### Q2. List of groups in legacy mode
Today a list never matches (string compare), so `group=['a','b']` gives `{}`.
`test_get_variable_names_group_list` (default mode = legacy) expects ungrouped
`h` plus groups a, b. If Q1 = (a), legacy simply uses the same rule. If Q1 =
(b): should legacy lists (i) be supported as "union of those groups, ungrouped
excluded", or (ii) follow draft-05 (ungrouped included) since there is no
existing outcome to preserve, or (iii) stay unsupported (test moves to strict)?
Recommendation: follows Q1; with (b), option (iii).

### Q3. Empty-string group ids
`get_active_records` handles `''` per mode (from #67): strict drops `''`, so
`group=''` / `['']` means "all records"; legacy treats `''` as a real id
(only records with `groupId: ''`, plus ungrouped if Q1=(a)).
Proposal: just pass through to `get_active_records(..., compliance_mode=...)`,
i.e. same as process_records. OK?

### Q4. `check_group_ids_match` in strict
In strict, `process_records` raises `InvalidGroupId` when a non-empty group id
matches no record. Should `get_records_variables` (and so
`get_variable_names`) do the same in strict?
- (a) Yes, strict only: the variable list reflects exactly what an apply would
  accept; a UI probing an unknown group gets `InvalidGroupId`.
- (b) No: return the ungrouped records' variables without raising.
Recommendation: (a), consistent with process_records; legacy never raises.

### Q5. Built-in entries in `get_variable_names`
`get_variable_names` adds `domain`, `host`, `group` placeholders only when
`group is None`. With lists, should `group=[]` (and strict `['']`) count as
"no group" and add them too, or keep the exact `is None` check?
Recommendation: keep `is None` unchanged (no outcome change).

### Q6. Removing the `print` in `get_record_variables`
Plain bug fix (side effect on stdout) -> both modes. Confirm.

### Q7. Tests per RR type
CLAUDE.md asks for one case per RR type for a pattern. Proposal: add YAML cases
"ungrouped record of type X stays active with group_ids [g1]" for A, AAAA,
CNAME, APEXCNAME, TXT, MX, NS, SRV, CAA (and SPFM, REDIR301 since they carry
variables), in standard-strict, and — if Q1 = (a) — the same set in a new
`test_definitions/legacy/template_variables_tests.yaml` (there is no legacy
template_variables file yet). With Q1 = (b) the legacy file pins the old
behaviour per type instead. OK?
