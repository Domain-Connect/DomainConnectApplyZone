# Issue #69: variable-name grammar and `%%` escape (D2)

Part of plan #86. Branch `fix/issue-69-variable-grammar`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
Implement decision D2 (issue #69, Domain-Connect/spec#232):
- Every template string field is scanned left to right by one shared tokenizer:
  - `%%` is a literal `%`
  - `%variable-name%` is a variable, `variable-name = 1*( ALPHA / DIGIT / "-" / "_" )`
    (draft-05 §3)
  - any other `%` raises `InvalidTemplate`
- Only template text is unescaped; parameter values are inserted as is.
- Domain-name fields (host/name, pointsTo, target) still validate the resolved
  value, so a literal `%` there ends in `InvalidData`.
- `resolve_variables` and `get_record_variables` use the tokenizer; #68, #81, #82
  reuse it.
- Remove the #69 entries from `test/known_failures.py`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | in progress |
| 2 | Baseline: full suite + both regression passes | in progress |
| 3 | Analyse #69 tests and current code; collect open questions | pending |
| 4 | Tokenizer interface + failing unit tests | pending |
| 5 | Implement tokenizer; wire into `resolve_variables` and `get_record_variables` | pending |
| 6 | Remove #69 entries from `known_failures.py`; full suite | pending |
| 7 | Regression check, both passes | pending |
| 8 | Docs: CLAUDE.md (`%variable%` syntax), docstrings | pending |
| 9 | Merge target, PR ready, CI green, merge | pending |

## Open questions
(collected in step 3)

## Decisions
- D2 (issue #69): double-percent escaping, see Goal.
- Variable-name character set: draft-05 §3 `variable-name` ABNF (not open).
