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
| 1 | Worktree, plan file, draft PR | done |
| 2 | Read issue, D6, spec §3, #80 plan, code; corpus scan; collect design questions | done |
| 3 | Design decisions from the user | BLOCKED |
| 4 | Tests (YAML standard-strict, every RR type; legacy if split) failing first | todo |
| 5 | validate.py label check + name key helper; DomainConnectImpl validation and comparisons | todo |
| 6 | Remove #79 known failures; full test run | todo |
| 7 | Regression tool (both passes), corpus impact | todo |
| 8 | CLAUDE.md, README | todo |
| 9 | Finish: merge target, PR ready, CI, merge | todo |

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

## Decisions
(none yet)

## BLOCKED – decision needed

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
