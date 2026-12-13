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
| 1 | Worktree, plan file, draft PR (#102) | done |
| 2 | Baseline at 9545b62: suite 623 passed / 247 xfailed; regression legacy 2725 OK, standard-strict 2725 OK | done |
| 3 | Analyse #69 tests and current code; prototype (uncommitted) to see the impact; collect open questions | done; Q1-Q4 decided |
| 4 | Tokenizer interface + failing unit tests (`VariableTokenizerTests`, `GetRecordsVariablesGrammarTests` per RR type, both modes) | done |
| 5 | Implement tokenizer; wire into `resolve_variables` and `get_record_variables` | done |
| 6 | Remove #69, #68 and `d05_spfm_macro_merge` entries from `known_failures.py`; full suite | done except Q5: 678 passed, 208 xfailed, 1 unexpected success |
| 7 | Regression check, both passes | done: legacy 2725 OK, standard-strict 2725 OK |
| 8 | Docs: CLAUDE.md (`%variable%` syntax), docstrings | done |
| 9 | Comment on #81 (Q4): issuecomment-7668154874 | done |
| 10 | Merge target, PR ready, CI green, merge | pending |

## Analysis (prototype, not committed)
Prototype: a positional tokenizer (`%%` -> `%`, `%[A-Za-z0-9_-]+%` -> variable,
else `InvalidTemplate`); `resolve_variables` builds its output from the tokens,
in both compliance modes. `get_record_variables` left unchanged.
- Full suite: all legacy YAML cases still pass. Unexpected successes:
  - the 19 #69 process_records cases (all #69 entries except the
    template-variables case `d05_vars_escaped_percent_is_not_a_variable`, which
    needs `get_record_variables` switched to the tokenizer);
  - all 17 #68 cases (`d05_resubst_*`);
  - `d05_spfm_macro_merge` (registered for #78).
  `d05_spfrules_invalid_6` still fails (needs the #78 SPF parser).
- Regression tool on the prototype: legacy 2725 OK / 0 failed,
  standard-strict 2725 OK / 0 failed.
- What changes for callers in legacy mode if D2 applies there too: `%%` used to
  raise `MissingParameter` (variable named `""`), now it is a literal `%`;
  variable names outside `variable-name` (e.g. `%a b%`, `%a.b%`) used to be
  substituted from params, now raise `InvalidTemplate`; a lone `%` still raises
  `InvalidTemplate`. None of the 2725 tested real templates is affected.

## Notes
- The SRV `get_record_variables` error path used `template_record['host']`
  and raised `KeyError` instead of `InvalidTemplate` for an unpaired `%`
  (found by `GetRecordsVariablesGrammarTests.test_lone_percent_rejected`).
  Fixed by the rewrite (the message uses host or name).
- `validate_template` already forbids any `%` in `groupId`, `type`,
  `essential`, `txtConflictMatchingMode`, `txtConflictMatchingPrefix`
  (`_NO_VAR_FIELDS` in DomainConnectTemplates.py).

## BLOCKED – decision needed

### Q5: `d05_vt_variable_name_not_in_grammar` (a #81 entry) now passes
`DomainConnectTemplates.validate_template` ends with
`get_variable_names(template)`, which calls `get_records_variables`. With
`get_record_variables` on the shared tokenizer (decided), a TXT `data: '%a b%'`
now raises `InvalidTemplate`, so this #81 validate_template case passes and
fails the run as an unexpected success. This is the reuse the issue describes
("`validate_template` (#81) shares one tokenizer").
- (a) Remove that one #81 entry from `known_failures.py` in this PR (like Q3);
  #81 keeps all its other entries. #81 may later add a dedicated check, but
  the case already holds.
- (b) Keep the entry and change the code so `validate_template` does not see
  the grammar error yet (e.g. catch it there) — artificial, #81 would undo it.
Recommendation: (a).

## Decisions
- D2 (issue #69): double-percent escaping, see Goal.
- Variable-name character set: draft-05 §3 `variable-name` ABNF (not open).
- Q1 (user): D2 applies in **both** compliance modes, one code path.
- Q2 (user): include the #68 fix (no re-scan of parameter values, a side effect
  of the tokenizer). Remove the 17 #68 entries from `known_failures.py` here and
  reference #68 in the PR; #68 is then only checked and closed.
- Q3 (user): remove `d05_spfm_macro_merge` from `known_failures.py` here and
  adjust the #78 comment; `d05_spfrules_invalid_6` stays with #78. #78
  (PR #100) is paused, also touches `known_failures.py`, not merged.
- Q4 (user): tokenize only the fields substituted today (host/name, pointsTo,
  target, data of TXT and custom types, spfRules, SRV protocol/service,
  ttl/priority/weight/port). Never-substituted fields (`txtConflictMatchingPrefix`,
  `groupId`, ...) belong to #81: post a note on #81 saying so.
- `get_record_variables` uses the same tokenizer, both modes.
