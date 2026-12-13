# Issue #72: numeric ranges after substitution, TTL rejection, optional TTL policy (plan #86, D3)

## Goal
draft-05 §3/§6.2: after substitution `ttl` must match `dc-ttl-value`
(`1*DIGIT`), `priority`/`weight`/`port` must match `dc-uint16-value`
(`%x30-39 *4DIGIT`, 0-65535). Invalid values raise `InvalidData`, never a raw
`ValueError`. Decision D3: invalid TTL is rejected; an optional TTL policy
(range `{min, max}` or raster `{raster: [...]}`) given to `DomainConnect(...)`
and `process_records(...)` moves valid TTLs to the nearest allowed value (raster
tie: lower). Without a policy TTLs are used as given. #74 (RRset TTL, D4) builds
on this; adopting an existing RRset TTL beats the policy (#74's job).

Known failures to remove: all 62 `known_failures.py` entries tagged 72
(`d05_ttl_*`, `d05_mx_priority_*`, `d05_srv_{priority,weight,port}_*`,
`d05_at_ttl_*`). No `expectedFailure  # draft-05 #72` markers exist.

Out of scope: SPFM code paths (`process_spfm_record`, `_spf_*`; #76 agent works
there), RRset TTL reconciliation (#74), template-load validation MUSTs (#81),
missing `ttl` field (`KeyError` today; required fields are #81).

## Facts collected (today's behaviour, both modes)
- Accepted today: ttl `-5`, `'+300'`, `' 300'`, `'0300'`, `'1_000'`, Arabic-Indic
  digits `'٣٠٠'`, `2**31`, `0`; MX/SRV priority/weight/port `-1`, `65536`,
  `'%p%'`=`99999`, `'00010'`, `'+10'`, `' 10'`. All emitted as `int`.
- Rejected today (`InvalidData`): JSON float `300.0`, bool `true`, any literal
  that is not int-like and not a single `%var%`.
- Raw `ValueError` today: a variable whose value is `'abc'`, `''`, `'300.0'`.
- SPFM `ttl: -5` is emitted as `-5` (SPF record TTL), SPFM without `ttl` uses 6000.
- Regression corpus (6566 links): every literal ttl/priority/weight/port is a
  plain non-negative int or digit string, no leading zeros, no whitespace,
  no value out of range. Only non-digit variable values: `''` for port
  (Templates PR 3440) and priority (PR 2436); today `ValueError`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree from target (b16a133), plan file, draft PR | done |
| 2 | Collect design questions, BLOCKED | done (answered) |
| 2b | Merged target b7d2741 (#76) | done |
| 3 | Failing tests: 176 YAML cases (standard-strict) + 14 Python tests (both modes, ctor/policy API) | done |
| 4 | Implement `resolve_numeric_field`, `check_ttl_policy`, `apply_ttl_policy`, SPFM default ttl in main loop | done |
| 5 | 62 known failures removed; pytest 1261 passed, 99 xfailed; unittest discover OK | done |
| 6 | Regression check: legacy 2725/2725, standard-strict 2725/2725 OK | done |
| 7 | CLAUDE.md, docstrings; #81 comment posted; target b7d2741 merged; PR ready, CI, merge | done |

## Design questions (answered, see Decisions)

Q1. Modes. Which modes get the new checks? Legacy outcomes that change: negative
TTL/priority/weight/port, values > 65535, `'+300'`, `' 300'`, `'1_000'`,
non-ASCII digits are accepted today and would be rejected.
- (a) Both modes, the full grammar (CLAUDE.md: numeric ranges apply in both
  modes). The corpus has no such value, so no observed impact.
- (b) Strict gets the full grammar; legacy rejects only negative, out of range
  and non-numeric (as `InvalidData`) but keeps tolerating sign/whitespace/`_`.
- (c) Strict only; legacy only turns the raw `ValueError` into `InvalidData`
  (plain bug fix).
Recommendation: (a).

Q2. Invalid TTL: reject, clamp or default? D3 says reject (`InvalidData`),
although §6.2 says SHOULD NOT reject. Confirm reject, and that it applies to
the mode(s) from Q1. Alternatives: clamp negatives to 0, or replace invalid
TTLs with a default (e.g. 3600). Recommendation: reject (D3), as Q1.

Q3. Leading zeros. Grammar: `dc-ttl-value = 1*DIGIT` allows `'0300'`;
`dc-uint16-value = %x30-39 *4DIGIT` allows `'00080'` (5 chars) but not
`'000080'` (6 chars, value 80).
- (a) Follow the grammar exactly: accept leading zeros, uint16 at most 5 digits,
  output the int (`'0300'` -> 300).
- (b) Accept any number of leading zeros if the value is in range.
- (c) Reject leading zeros (except `'0'`).
Recommendation: (a).

Q4. Whitespace, sign and other forms (`' 300'`, `'300 '`, `'+300'`, `'1_000'`,
non-ASCII digits, `''`, `'300.0'`), in literal template values and in
substituted variable values.
- (a) Reject all (`InvalidData`): only ASCII digits.
- (b) Strip surrounding whitespace first, reject the rest.
Recommendation: (a).

Q5. JSON value types. Spec: "Int" or string representation of "Int".
- Template literal: accept JSON int (not bool) and digit strings; reject float
  (even `300.0`), bool, negative int. Today float/bool are already rejected.
- Parameter values (normally strings): if a caller passes a Python int
  (`{'t': 300}`), accept it as its decimal form; a bool or float is rejected.
Recommendation: as written.

Q6. TTL upper bound. `dc-ttl-value` is unbounded; RFC 2181 §8 limits a TTL to
2147483647 (2^31-1).
- (a) No upper bound (grammar only).
- (b) Reject > 2147483647 with `InvalidData`.
- (c) Clamp to 2147483647 (the value is grammar-valid, §6.2 "nearest supported").
Recommendation: (c). TTL 0 stays valid in every option.

Q7. TTL policy API (applies in both modes, opt-in, recommendation):
- keyword `ttl_policy` on `DomainConnect(...)` (stored as `self.ttl_policy`,
  passed on by `apply_template`) and `process_records(...)`; a plain dict, as in
  the existing tests: `{min: int, max: int}` or `{raster: [int, ...]}`.
- `min` or `max` alone allowed; raster order does not matter (sorted).
- Invalid policy (unknown key, both range and raster, empty raster, negative or
  non-int values, bool, `min > max`) -> `ValueError` when the object is created /
  when `process_records` is called (like `mode`/`compliance_mode`).
- Raster tie -> lower value (D3 proposal, test exists).
Confirm or change.

Q8. Which records get the policy (D3: "records the library creates")?
Recommendation: apply it once, in the main loop of `process_records`, right
after the TTL is validated, to the template record's TTL. That covers all types,
REDIR301/302 expansions (they run through the same loop), and SPFM records
with an explicit `ttl` (a newly created SPF record uses it; a merged SPF record
keeps the existing TTL, unchanged). Existing records are never changed.
Open point: SPFM without `ttl` uses the default 6000, which lives in the SPF
code (#76 is changing it). Options:
- (a) leave the 6000 default unpolicied in #72, and note it for #76/#74;
- (b) in the main loop (not the SPF functions) set `ttl` to 6000 on an SPFM
  record without one before the policy, so the policy covers it too;
- (c) the policy does not apply to SPF records at all.
Recommendation: (b) if the #76 agent agrees the default stays 6000, else (a).

Q9. Template-load check. Should literal values also be checked when a template
is loaded/validated (`DomainConnectTemplates.validate_template` ->
`InvalidTemplate`, `dc-ttl-tmpl`/`dc-uint16-tmpl`)?
- (a) No: apply time only (literals go through the same check after
  substitution and raise `InvalidData`, as the existing tests expect); add the
  literal grammar check to #81's list.
- (b) Also in `validate_template` in #72.
Recommendation: (a).

Q10. Exception for a bad literal at apply time: `InvalidData` (existing tests,
e.g. `ttl: -5` literal) rather than `InvalidTemplate`. Recommendation:
`InvalidData` for all (same as today's `'abc'` literal).

## Decisions (user, 2026-12-13: all recommendations except Q3)
- Q1 (a): both modes, full grammar.
- Q2: invalid TTL -> `InvalidData`, both modes (legacy included).
- Q3 (c): leading zeros rejected for ttl/priority/weight/port; a single `0` is
  valid; `0300`, `00080` rejected. (Grammar raised as spec issue by the user.)
- Q4 (a): ASCII digits only, nothing stripped.
- Q5: template literal: JSON int (not bool) or digit string; float/bool/negative
  rejected. Param value: Python int (not bool) accepted as decimal form;
  bool/float rejected.
- Q6 (c): TTL clamped to 2147483647; 0 is valid.
- Q7: `ttl_policy` dict on `DomainConnect(...)` (self.ttl_policy, passed by
  apply_template) and `process_records(...)`; `{min,max}` (either alone) or
  `{raster:[...]}`; invalid policy -> `ValueError`; raster tie -> lower.
- Q8 (b): policy applied once in the main loop after TTL validation; an SPFM
  record without ttl gets 6000 set in the main loop before the policy (#76
  merged b7d2741 kept: existing SPF keeps its TTL, new takes first SPFM's TTL,
  default 6000).
- Q9 (a): apply time only; literal grammar check added to #81 as a comment.
- Q10: `InvalidData` in all cases.
