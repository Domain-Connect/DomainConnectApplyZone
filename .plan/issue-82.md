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
| 1 | Worktree from target (f6fcd96), plan file, draft PR #110 | done |
| 1b | Merged target 98b94e2 (#83); known_failures conflict resolved mechanically (both sides removed their entries); pytest 987 passed, 161 xfailed | done |
| 2 | Collect design questions, BLOCKED | done (answered) |
| 3 | Failing tests: 11 RR types x strict+legacy, edge cases, harness `exception`, unit tests (32 new failures, all expected) | done |
| 4 | Implement: str -> [str], strict `check_group_ids_match`, `get_active_records(..., compliance_mode)`, print removed | done |
| 5 | Known failures + 4 expectedFailure markers removed; pytest 954 passed, 170 xfailed; unittest discover OK | done |
| 6 | Regression check: not run, apply_template/process_records/resolve_variables untouched | done (n/a) |
| 7 | CLAUDE.md + docstrings updated; PR ready, CI, merge | done |

## Decisions (user, on the BLOCKED questions: all recommendations)
- Q1 (a): ungrouped records are active in both modes (plain bug fix).
  `test_get_variable_names_with_group` (legacy) now expects `h` too.
- Q2: lists follow Q1 (same rule in both modes).
- Q3: pass the ids to `get_active_records(..., compliance_mode=...)`
  (strict drops `''`; legacy treats `''` as a real id).
- Q4 (a): standard-strict calls `check_group_ids_match` -> `InvalidGroupId`;
  legacy never raises.
- Q5: keep the `group is None` check for the built-in placeholders.
- Q6: remove the `print` in both modes.
- Q7: per-RR-type YAML cases in standard-strict and in a new
  `test/test_definitions/legacy/template_variables_tests.yaml`.

