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
| 3 | Analyse #69 tests and current code; prototype (uncommitted) to see the impact; collect open questions | done; Q1-Q4 open |
| 4 | Tokenizer interface + failing unit tests | pending |
| 5 | Implement tokenizer; wire into `resolve_variables` and `get_record_variables` | pending |
| 6 | Remove #69 entries from `known_failures.py`; full suite | pending |
| 7 | Regression check, both passes | pending |
| 8 | Docs: CLAUDE.md (`%variable%` syntax), docstrings | pending |
| 9 | Merge target, PR ready, CI green, merge | pending |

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

## BLOCKED – decision needed

### Q1: Which compliance modes does D2 apply to?
The issue does not say; #69 is not blocked by #90 in plan #86.
- (a) Both modes. Consequence: legacy callers also get `%%` and the strict
  variable-name check. No legacy YAML case and no real template in the
  regression tool changes. One code path.
- (b) standard-strict only. Consequence: legacy keeps the old scanner (lone
  `%` -> `InvalidTemplate`, `%%` -> `MissingParameter`, any name accepted);
  two scanners to maintain, and #68/#81/#82 need the mode too.
Recommendation: (a). It is the grammar fix the issue describes as affecting no
existing template, and the regression tool confirms that.

### Q2: #68 overlap. A tokenizer-based `resolve_variables` fixes #68 as a side effect
Building the output from tokens means parameter values are never scanned again
(D2: "Parameter values are inserted as is and not parsed again (#68)"), so all
17 `d05_resubst_*` cases pass and would fail the run as unexpected successes.
- (a) Include it: remove the #68 entries from `known_failures.py` in this PR,
  reference #68 in the PR; #68 is then left with verification/closing (mode
  per Q1 applies equally).
- (b) Keep #68 separate: make the tokenizer-based `resolve_variables` keep
  today's replace-all/re-scan behaviour on purpose so the #68 cases still fail.
  Artificial code that #68 then removes again.
Recommendation: (a).

### Q3: `d05_spfm_macro_merge` (a #78 entry) passes with #69 alone
It is registered for #78 with the note "also needs the %% escape (#69)", but
the current SPFM merge already gives the expected result once `%%` resolves.
It must leave `known_failures.py` or the run fails (unexpected success).
- (a) Remove that one entry in this PR (and adjust the #78 comment);
  `d05_spfrules_invalid_6` stays with #78. #78, finishing in parallel, may then
  get a trivial merge conflict in `known_failures.py`.
- (b) Wait for #78 to land first and merge it in.
Recommendation: (a), unless #78 is about to land.

### Q4: Which fields are "template string fields"?
- (a) Exactly the fields that are variable-substituted today: host/name,
  pointsTo, target, data (TXT and custom types), spfRules, SRV
  protocol/service, and the numeric fields ttl/priority/weight/port when given
  as a string. Fields never substituted today (e.g. `txtConflictMatchingPrefix`,
  `groupId`, `essential`) stay untouched; checking them belongs to #81.
- (b) Also tokenize `txtConflictMatchingPrefix` (a string field; today used
  literally, so a `%` in it would start to raise / be unescaped).
Recommendation: (a).

Also in scope by `known_failures.py` (assumed, say if not): switch
`get_record_variables` to the tokenizer so `%%` is not reported as a variable
and a stray `%` raises `InvalidTemplate` (it already does for an unpaired `%`),
same modes as Q1.

## Decisions
- D2 (issue #69): double-percent escaping, see Goal.
- Variable-name character set: draft-05 §3 `variable-name` ABNF (not open).
