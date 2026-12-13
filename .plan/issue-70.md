# Issue #70: SRV protocol/service validation (dc-srv-protocol / dc-srv-service)

Part of plan #86. Blocked by #90 (done). #81 builds on it.
Branch: `fix/issue-70-srv-protocol-service`, from and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` (6b58040).

## Goal
draft-05 §3/§6.2:

```
dc-srv-protocol =  "_tcp" / "_udp" / "_sctp" / "_dccp"
dc-srv-service  =  dc-underscore-label   ; "_" 1*( ALPHA / DIGIT / "-" ), max 63 octets
```

Today `process_records` accepts protocol `tcp`/`udp`/`tls` with or without
`_` (rejects `_sctp`/`_dccp`), and validates `service` as a host name
(`is_valid_pointsTo_host`), so `sip`, `foo.com` are accepted.

## Current state
- Tests from #85 already exist: 10 standard-strict cases in
  `KNOWN_FAILURES` (#70), 36 strict cases annotated `draft-05 (#70)` with
  legacy counterparts in `legacy/process_records_tests.yaml`.
- The strict tests already encode: `_sctp`/`_dccp` accepted, `_tls` rejected,
  `tcp` (no underscore) rejected, `sip` / `sip.example.com` / multi-label
  service rejected, all `InvalidData`; variables still work in both fields
  (`service: _%srvservice%`, `protocol: %srvproto%`), checked on the resolved value.
- Output stays as today: protocol lowercased with the `_` stripped
  (`sctp`), service lowercased with its `_`.
- `validate_template` has no SRV checks.

## Corpus impact (regression tool, measured with a throw-away patch, reverted)
- Baseline at 6b58040: legacy 2725 OK, standard-strict 2725 OK.
- With a strict-only check (protocol `_tcp|_udp|_sctp|_dccp` case-insensitive,
  service `_[A-Za-z0-9-]+` <= 63): standard-strict still 2725 OK, 0 changes.
- All 136 SRV applies in the corpus use `_tcp`/`_udp` and an underscore
  service (`_imaps`, `_submissions`, `_autodiscover`, `_submission`,
  `_minecraft`, `_carddavs`, `_caldavs`, `_jmap`, `_pop3s`, `_factorio`,
  `_cfx`). Also accepting `tcp` without underscore changes nothing.
- So no real template changes outcome under any of the options below.

## Steps
1. [x] Worktree, plan, draft PR
2. [ ] Decisions (see BLOCKED)
3. [ ] Tests (YAML strict/legacy per decisions; extra cases: case, length, hyphen, variable resolving to bad value)
4. [ ] Helpers in `validate.py` (`is_valid_srv_protocol`, `is_valid_srv_service`), reusable by #81
5. [ ] `process_records` change, remove #70 entries from `known_failures.py`
6. [ ] Regression tool (both passes)
7. [ ] CLAUDE.md, test/README.md
8. [ ] Merge target, ready, CI, merge

## Decisions
(none yet)

## BLOCKED – decision needed

Q1. Protocol without leading underscore (`tcp`).
  - (a) standard-strict rejects it (`InvalidData`), legacy accepts it. This is
    what the existing #85 test `d05_srv_protocol_without_underscore_rejected` expects.
  - (b) accepted in both modes as a documented leniency (the issue text allows
    this); the #85 test is changed to expect success.
  - Corpus: 0 links affected either way. Recommendation: (a).

Q2. Case of protocol and service.
  ABNF quoted strings are case-insensitive (RFC 5234), DNS labels too.
  - (a) accept any case (`_TCP`, `_SIP`); output stays lowercased as today.
  - (b) lowercase only in strict.
  - Recommendation: (a) (test/README.md already says "case-insensitive").

Q3. Service grammar details.
  - (a) exactly the ABNF: `_` + 1..62 of `[A-Za-z0-9-]` (63 octets total);
    hyphens anywhere, e.g. `_-x-` accepted.
  - (b) (a) plus RFC 6335 service-name rules (1-15 chars, at least one letter,
    no leading/trailing/double hyphen). Stricter than the draft.
  - Recommendation: (a).

Q4. Variables and timing of the check.
  - (a) keep variable support in both fields as a documented extension; check
    the resolved value at apply time (what the #85 test
    `srv_protocol_and_service_variables` expects).
  - (b) reject variables in these fields in standard-strict (`InvalidTemplate`);
    the #85 test changes.
  - Recommendation: (a). Template-load checks of literal values in
    `validate_template` are left to #81; #70 adds the shared helpers in
    `validate.py` so #81 can reuse them.

Q5. Mode split.
  - Accepting `_sctp`/`_dccp` (today `InvalidData`): (a) both modes, as a
    bug fix (nothing that works today changes); (b) strict only.
    Recommendation: (a).
  - Rejecting `_tls`/`tls`, a service without `_`, a host-name or multi-label
    service, an over-long service: strict only (users may rely on it today);
    legacy unchanged. Recommendation: strict only.

Q6. Error type: `InvalidData` (resolved value, as in the #85 tests).
  Recommendation: `InvalidData`. Alternative: `InvalidTemplate` when the
  bad value is a template literal and `InvalidData` only when it came from a
  variable (more work, splits one rule in two).
