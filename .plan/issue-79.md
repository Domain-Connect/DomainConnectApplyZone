# Issue #79: IDN U-labels rejected in host, pointsTo and target (draft-05 §3, D6)

Part of plan #86. Branch `fix/issue-79-idn-ulabels`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` (0ff3ad0).
Reuses the #80 helpers in `validate.py` (`_domain_name_alabels`,
`is_valid_domain_name`, `is_valid_underscore_label`). #70 (SRV
protocol/service) also edits `validate.py`.

## Goal
U-labels (and valid A-labels) are accepted in every record field specified as
`domain-name` (host/name after substitution, the `host` apply parameter as it
lands in host/name, CNAME/APEXCNAME/MX/NS `pointsTo`, SRV `target`). Decision
D6: the output keeps the form given (no punycode conversion; documented as the
caller's job), U-labels are validated per IDNA2008 (`idna` package), and
conflict / identical-record detection compares names in a normalised form
(`bücher` == `xn--bcher-kva`). Known failures to remove (19, all #79):
`d05_idn_*` in `test/known_failures.py`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR #118; target be7d0d5 (#70) merged in | done |
| 2 | Read issue, D6, spec §3, #80 plan, code; corpus scan; collect design questions | done |
| 3 | Design decisions from the user (Q1-Q14) | done |
| 4 | Tests: 174 new YAML `d05_idn_*` cases (standard-strict), `IdnRecordNameTests` (legacy + helpers); failing before impl. | done |
| 5 | validate.py `is_valid_record_name`, `domain_name_key`; Impl `check_domain_and_host`, literal checks, normalised comparisons | done |
| 6 | Removed 19 #79 known failures; B1: 27 literal-name tests now expect InvalidTemplate; B2 test fixed; pytest 1671 passed / 30 xfailed; unittest discover OK (30 expected failures) | done |
| 7 | Regression tool: overrides recorded (B3); legacy 2725/2725, standard-strict 2725/2725 OK | done |
| 8 | CLAUDE.md, README.adoc | done |
| 9 | Finish: target be7d0d5 merged, PR #118 ready, CI, merge | in progress |

## Findings
- Validators today (`validate.py`): `is_valid_host_other`, `is_valid_host_cname_or_ns`,
  `is_valid_host_srv`, `is_valid_name_srv`, `is_valid_pointsTo_host` all use
  `(?!-)[A-Z\d_-]{1,63}(?<!-)` per label (IGNORECASE), `len(name) > 253` on the
  string as given; wildcard `*` / `*.` only leftmost in host; pointsTo may end
  with one `.`; single labels and numeric last labels pass; underscores allowed
  anywhere in a label. `is_valid_pointsTo_host` is also used for the SRV
  `service` field (#70 will replace that).
- `domain` and `host` apply parameters are never validated on their own; they
  are validated only where they land in a validated field (`@` in pointsTo,
  `%domain%`, `%fqdn%`, the host prefix of host/name). `apply_template`
  lowercases both.
- Output names/data are lowercased today (new records go through
  `_normalise_record`; `WWW` -> `www`, `Target.Example.NET` -> `target.example.net`).
  Zone records are lowercased into a working copy.
- Name comparisons are `.lower()` string compares in many places:
  process_txt/redir/spfm/srv/ns/other/apexcname, `_delete_ns_above`,
  `check_conflict_with_self`, `_find_identical_zone_record` /
  `_share_identical_records` (all fields as strings), SPF host grouping
  (`spfm_seen`, `spf_contributions`, `_spf_recompute`), `_rrset_key` (#74).
- Corpus (regression cache: 6566 links, 3641 distinct templates):
  - No non-ASCII and no `xn--` in any template host/name/pointsTo/target, zone
    record name/data, or `host` parameter. One `domain` value has a trailing
    NBSP (`example.com\xa0`, PR 1073).
  - Values reaching the validators: no label with `--` in positions 3-4, no name
    over 200 chars.
  - Underscores: 582 pointsTo values with underscore labels; 38 pointsTo and 29
    host values with an underscore inside a label (`dkim1_key._domainkey`,
    `_dmarc.example_com._d.rcs-dmarc.uk`, `dk-d_70caacf149...`).
  - pointsTo: 174 values with a trailing dot, single-label values in 4 PRs
    (`ABCD1234` 966, `abc123` 1325, `east-2` 1026, `super-secret` 876).
  - `domain` values failing `is_valid_domain_name`: 6 links (`''` x3 in PRs
    1650/1704/3563, `example.com    ` 1241, `example.com\xa0` 1073, `sub` 1102).
  - `host` parameter `@` in 13 links (accepted today).
- Baseline: pytest 1469 passed / 59 xfailed; 17 of 19 `d05_idn_*` cases xfail,
  `d05_idn_alabel_host` and `d05_idn_invalid_ulabel_rejected` already pass.

## Spec findings (for the orchestrator)
- draft-05 says host/name after substitution and pointsTo/target MUST be
  `domain-name` (RFC 5890 IDN). That excludes underscore labels (`_dmarc`,
  `_domainkey`, used by thousands of real templates) and labels with an
  underscore inside (`dkim1_key`), which real templates also use. Also a
  relative host is a single label, and pointsTo may end with `.`.

## Decisions (user, via coordinator, 2026-12-13; revised)
- Q1 (a) (replaces an earlier (b), which was a misunderstanding): keep today's
  shape (wildcard only leftmost in host, one trailing dot allowed in
  pointsTo/target, single labels and all-digit last labels allowed, `@`/empty as
  today). Per label: a label containing `_` keeps today's rule
  `[A-Za-z0-9_-]{1,63}` with no hyphen at either end; every other label must
  pass #80's per-label check (NR-LDH, valid `xn--` A-label, IDNA2008 U-label).
  63 octets per label, 253 per name, in A-label form. #80's whole-name extras
  (>= 2 labels, numeric TLD, no trailing dot) do NOT apply to record fields.
- Q11 (d): whole underscore labels anywhere, and underscores inside a label
  (`dkim1_key`) stay accepted (follows from Q1 (a)).
- Q2 (a): `str.lower()` before the IDNA2008 check, no other mapping.
- Q3 (c): `domain` validated in both modes; `host` validated like host/name,
  `@` allowed.
- Q14 (a): `domain` is checked with #80's full `is_valid_domain_name` after
  lowercasing, both modes, `InvalidData` (6 corpus links expected to fail:
  PRs 1650, 1704, 3563 `''`; 1241 trailing spaces; 1073 trailing NBSP; 1102
  `sub`). Q11 (d) spec finding confirmed and recorded by the orchestrator.
- Q4 (a): normalised comparison for owner names and domain-name data fields;
  `_dc`/`_dc2` instance host not normalised. The #73 agent adds an owner-name
  helper `_name_key(name)`; plug the normalised key into it (coordinate via
  merges).
- Q5 (a): both modes.
- Q6: a bad name written literally in the template -> `InvalidTemplate`; a bad
  value known only at runtime (after substitution, or from domain/host) ->
  `InvalidData`. Same split as #70.
- Q7: SRV `service` uses #70's `is_valid_srv_service`; already done by #70
  (merged at be7d0d5, merged into this branch), so #79 does not touch it.
- Q8-Q10, Q12: moot / follow from Q1 (a). Q13 (a): a field without variable is
  checked before substitution (`InvalidTemplate`); fields with a variable or
  `@`, the domain/host parameters (checked first in `process_records`) and the
  joined length -> `InvalidData`.
- Regression: run the tool; on any failure STOP with BLOCKED, grouped by
  cause, NO overrides.

## Questions asked in round 1 (Q1-Q7) and round 2 (Q8-Q13), answered above


**Q1. Label rule for record fields** (host/name after substitution, SRV name and
`_proto.name`, CNAME/APEXCNAME/MX/NS pointsTo, SRV target).
- (a) **Recommended.** Keep today's structure (wildcard leftmost in host, one
  trailing dot in pointsTo/target, single labels and numeric last labels allowed,
  `@`/empty as today). Per label:
  - a label containing `_` keeps today's rule `[A-Za-z0-9_-]{1,63}`, no hyphen
    at either end (needed by real templates, see findings);
  - every other label must pass the #80 per-label check (`_domain_name_alabels`):
    NR-LDH, a valid `xn--` A-label, or an IDNA2008 U-label. New rejections:
    invalid A-labels (`xn--zz`) and other labels with `--` in positions 3-4
    (`ab--c`), no real template affected;
  - label <= 63 and name <= 253 octets counted in A-label form (today: characters
    as given; same for ASCII).
- (b) The full #80 `domain-name` rule (>= 2 labels, last label not all digits,
  no trailing dot, no underscore). Not workable: relative hosts are single
  labels, and thousands of templates use underscores / trailing dots.
- (c) Minimal: accept any label with a non-ASCII char if IDNA2008-valid, keep
  everything else exactly as today (no A-label check, lengths as given).

**Q2. Case of U-labels.** IDNA2008 rejects uppercase non-ASCII (`Bücher`).
- (a) **Recommended.** Lowercase (`str.lower()`) before the IDNA2008 check, no
  other UTS46 mapping: `Bücher` is accepted and output as `bücher`, exactly like
  ASCII today (`WWW` -> `www`; the output is lowercased anyway). Same result
  whether the U-label comes from the template, a variable or the host/domain
  parameter (`apply_template` already lowercases those).
- (b) Strict as #80: `Bücher` in a template field / variable value is rejected
  (`InvalidData`); via the `host`/`domain` parameter of `apply_template` it is
  still accepted (lowercased first), via `process_records` it is rejected.

**Q3. `domain` (and `host`) apply parameter.**
- (a) **Recommended.** As today: not validated on their own, only where they
  end up in a validated field (`@`/`%domain%`/`%fqdn%` in pointsTo/target, host
  prefix of host/name), which now accepts U-labels. No real link changes.
- (b) Also validate `domain` with `is_valid_domain_name` (#80 rule), strict only:
  6 regression links change (PRs 1650, 1704, 3563 `''`; 1241 trailing spaces;
  1073 trailing NBSP; 1102 `sub`) -> would need strict expect_error overrides.
  `host` validated like host/name (`@` stays allowed, 13 links).
- (c) As (b) in both modes (legacy overrides too).

**Q4. Scope of the normalised comparison** (compare key: per label lowercase,
non-ASCII labels converted to the A-label; a name that cannot be converted is
compared lowercased as today).
- (a) **Recommended.** Owner names (zone `name` vs template host/name, incl.
  SRV, NS zone cut, CNAME exclusivity, TXT/MX/A/AAAA/custom/REDIR/APEXCNAME
  conflicts, conflict-with-self, SPF host grouping, RRset TTL grouping) and the
  domain-name data fields (CNAME/APEXCNAME/MX/NS data, SRV target) in
  identical-record detection. Not the `host` in `_dc`/`_dc2` instance identity
  (re-apply/cascade): a template applied with host `bücher` and re-applied with
  host `xn--bcher-kva` counts as a different instance. When an identical record
  is kept, the zone's form stays.
- (b) As (a), plus `_dc`/`_dc2` `host` compared normalised in re-apply and
  cascade (more code in the multi-aware paths, both modes).

**Q5. Modes.**
- (a) **Recommended.** Both modes: accepting valid U-labels is a bug fix; the
  normalised comparison only changes outcomes when one side holds a U-label
  (which no real link does), e.g. a zone record `bücher` vs a template
  `xn--bcher-kva` would now conflict in legacy too.
- (b) Acceptance in both modes, normalised comparison strict only.
- (c) Everything strict only (legacy keeps rejecting U-labels).

**Q6. Error type.** (a) **Recommended.** `InvalidData` as today for every
rejected name. (b) Something else.

**Q7. SRV `service` field.** It is validated with `is_valid_pointsTo_host` today;
#70 replaces that check.
- (a) **Recommended.** Leave `service` on today's ASCII rule (keep the old
  regex for it) so #79 does not widen it; #70 owns it.
- (b) Let it follow the new pointsTo rule (accepts U-labels in service until #70).

## Round 2 questions (moot after the Q1 (a) revision)

**Q8. Relative host/name: what is checked?** A template host is relative
(`www`, `_dmarc`, `@`), one label in most real templates.
- (a) **Recommended.** Check the owner name as it ends up in the zone: the
  resolved relative name joined with the applied `host` and `domain`
  (`www` -> `www.[host.]domain`; `@` -> `[host.]domain`). Single-label relative
  hosts are fine; >= 2 labels and the numeric-TLD rule then test the domain; 253
  octets is the real fqdn limit. SRV: `name` the same way (the `_service._proto`
  prefix is #70's / Q7).
- (b) Check the relative name on its own: every single-label host (`www`,
  `_dmarc`, `mail`) is rejected. Breaks almost every template.

**Q9. Host ending with "." (absolute owner name).** `resolve_variables` turns
`foo.example.com.` (under the domain) into the relative `foo`; an absolute name
outside the domain keeps its dot (today accepted).
- (a) **Recommended.** Check the name without that one dot (it marks an
  absolute name, as the spec says for host/name); a name outside the applied
  domain stays as today (no new rejection for being outside the zone).
- (b) Reject a host that still ends with "." after resolution.

**Q10. pointsTo/target with a trailing dot** (174 values, e.g.
`1.dkim.amazonses.com.`). The spec says pointsTo is fully qualified "whether or
not it ends with a '.'".
- (a) **Recommended.** Strip one trailing dot before the check (output keeps the
  form given). No real link changes for this.
- (b) Reject (literal #80 rule): those links fail.

**Q11. Underscores** (#80's domain-name has none). Real data: 582 pointsTo
values with underscore labels (`sel._domainkey.x.com`,
`_abc.acm-validations.aws`), ~2974 TXT and ~1845 CNAME template hosts with `_`
(`_dmarc`, `sel._domainkey`), 38 pointsTo and 29 host values with `_` inside a
label (`dkim1_key._domainkey`, `_dmarc.example_com._d.rcs-dmarc.uk`), 5 links with
an underscore `host` parameter (`_token.app`).
- (a) **Recommended.** Allow dc-underscore-labels (`_` + LDH, `is_valid_underscore_label`,
  RFC 8552) as whole labels in any position in host/name, host parameter,
  pointsTo, target; an underscore inside an otherwise normal label
  (`dkim1_key`, `example_com`) is rejected. Not allowed in `domain`.
- (b) As (a) but underscore labels only as leading labels (`_dmarc.x` ok,
  `sel._domainkey` rejected): breaks DKIM CNAMEs.
- (c) Literal #80: no underscore anywhere. Thousands of links fail.
- (d) As (a) and also keep underscores inside labels (today's rule for such
  labels).

**Q12. Wildcard host** (`*`, `*.sub`; 37 real template records). #80's rule has
no wildcard.
- (a) **Recommended.** Keep: `*` allowed only as the leftmost label of
  host/name (and the `host` parameter? today not reachable: see Q13), the rest
  checked by the rule.
- (b) Reject wildcards.

**Q13. Q6 split for host/name and pointsTo/target.**
- (a) **Recommended**, as #70: a field with no variable is checked before
  substitution -> `InvalidTemplate` if its own text is bad (bad label, mid-label
  underscore, single-label literal pointsTo such as `abc123`, too long on its
  own). A field with a variable, and anything caused by `domain`/`host`
  (checked first, `InvalidData`) or by the joined length -> `InvalidData`.
  `@` and `%domain%`/`%fqdn%`/`%host%` count as variables (runtime values).
- (b) Simpler: decide after substitution only by "did the field contain a
  variable or `@`".
- Also: `domain`/`host` are validated at the start of `process_records` (so
  `apply_template` and direct callers get it), before any record; `host` `@`
  and `''` allowed; `host` may contain a leading `*`? (recommend: no wildcard in
  the `host` parameter).

## Round 3 question (answered: Q14 (a))

**Q14. Rule for the `domain` parameter** (validated in both modes, `InvalidData`).
Corpus links whose `domain` is not plain: `''` (PRs 1650, 1704, 3563),
`example.com    ` (1241), `example.com\xa0` (1073), `sub` (1102).
- (a) **Recommended.** #80's full `is_valid_domain_name` (IDNA2008 labels, no
  underscore, >= 2 labels, last label not all digits, no trailing dot, 63/253
  octets in A-label form; lowercased first per Q2). The domain is a zone apex,
  so `sub`, `com`, `1.2.3.4`, `example.com.` and `_x.example.com` are rejected.
  6 links fail (both modes).
- (b) The record-field per-label rule of Q1 (a), without wildcard; whether
  underscore labels and a trailing dot are allowed would follow that rule too
  (sub-options: (b1) as for pointsTo: underscores and one trailing dot allowed;
  (b2) no underscore, no trailing dot). 5 links fail (`''` x3, the two
  whitespace ones); `sub` passes.

## Implementation notes
- `validate.is_valid_record_name(name, wildcard=False, trailing_dot=False)`;
  the old validators (`is_valid_host_other`, `is_valid_host_cname_or_ns`,
  `is_valid_host_srv`, `is_valid_name_srv`, `is_valid_pointsTo_host`) wrap it.
- `validate.domain_name_key(name)`: lowercase, non-ASCII labels to A-label
  (unconvertible labels stay lowercased). When #73 adds `_name_key`, it should
  call (or be) this.
- `check_domain_and_host(domain, host)` at the start of `process_records`
  (after the mode/ttl_policy/extension checks, before crit).
- `_check_literal_name`: a host/name/pointsTo/target without variable (and not
  `''`/`@`) is checked before substitution -> `InvalidTemplate`.
- Normalised: TXT/REDIR/SPFM/SRV/NS/other conflict rules, `_delete_ns_above`,
  `check_conflict_with_self`, `_rrset_key`, SPF grouping (`spfm_seen` keyed by
  `domain_name_key`; `spf_contributions` keeps the first form as display name;
  `_spf_recompute` handles one owner once), `_find_identical_zone_record` and
  `_share_identical_records` (name, and data of CNAME/APEXCNAME/MX/NS/SRV).
- Not normalised: `_dc`/`_dc2` instance host (Q4 a); `resolve_variables`'
  `endswith('.' + domain + '.')` (a template host written with the domain in
  the other form is not made relative).

## Round 4 (tests and regression) – answered
**B1. 27 existing standard-strict YAML tests now get InvalidTemplate instead of
InvalidData** (all literal values, so Q6 applies): `d05_pct_escape_in_host_*`
(a, aaaa, caa, cname, mx, ns, srv, txt), `d05_pct_escape_in_pointsto_*`
(apexcname, cname, mx, ns), `d05_pct_escape_in_srv_target` (13, from #69:
`%%` in a literal name), and `exception_a_host_too_long`,
`exception_aaaa_host_too_long`, `exception_cname_host_too_long`,
`exception_cname_pointsto_label_too_long`, `exception_cname_pointsto_too_long`,
`exception_custom_invalid_host`, `exception_spfm_invalid_host`,
`exception_srv_empty_label_in_name`, `exception_srv_invalid_target_host`,
`exception_txt_host_with_space`, `exception_wildcard_dot_at`,
`exception_wildcard_dot_star`, `exception_wildcard_middle_label`,
`exception_wildcard_not_leftmost` (14, process_records_tests.yaml).
(a) **Recommended** change their expectation to InvalidTemplate (and the
CLAUDE.md #69 sentence "A literal % in a domain-name field ends in
InvalidData"); (b) keep InvalidData for these and narrow Q6.

**B2. My new test `IdnRecordNameTests.test_legacy_ulabel_accepted_in_host_and_pointsto`
is wrong**: its template puts a CNAME and an SRV at the same name (`bücher`),
which the existing self-conflict rule rejects (same with ASCII names). Fix: CNAME
host `wüw` instead. (Auto mode blocked the edit; needs your OK.)

**B3. Regression tool**: legacy 2718/2725 ok, standard-strict 2718/2725 ok;
the same 7 PRs / 8 links fail in both modes:
- Invalid `domain` parameter (Q14, expected), 6 links: PR 1650, 1704, 3563
  (`''`), 1241 (`'example.com    '`), 1073 (`'example.com\xa0'`), 1102 (`'sub'`).
- Case-insensitive self-conflict, 2 links of PR 1531 (`swai.ai.email`, host
  `''` and `mail`): three CNAMEs `%dkim1%._domainkey`, `%dkim2%...`,
  `%dkim3%...` with all three params `EXAMPLE`. `check_conflict_with_self`
  compared names case-sensitively (the earlier new record is already
  lowercased, the current one is not), so `EXAMPLE._domainkey` vs
  `example._domainkey` slipped through; with lowercase params it raised
  before as well. Now normalised (Q4) -> InvalidData. Options: (a)
  **recommended** accept (a real conflict: three CNAMEs at one owner; record as
  expect_error once you confirm); (b) keep the self-conflict check
  case-sensitive for ASCII and normalise only U-/A-labels.
- No other cause (no underscore/trailing-dot/single-label failures).
No overrides were added.

## Round 4 decisions (user, via coordinator)
- B1 (a): the 27 tests expect InvalidTemplate; CLAUDE.md #69 sentence updated.
- B2: approved; CNAME host `wüw`.
- B3: 6 domain links recorded as expect_error in both modes ("#79 Q14: domain
  parameter validated"). PR 1531's 2 links accepted as correct errors; #73
  (PR #119) was not merged at finish, so recorded here in both modes with
  #73's reason ("#73 Q5: case-insensitive owner names in
  check_conflict_with_self"); #73 re-recording them only overwrites the same
  entries.
- For #73: plug `validate.domain_name_key` into `_name_key` when merging.
