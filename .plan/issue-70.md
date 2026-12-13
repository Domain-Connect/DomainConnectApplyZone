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
2. [x] Decisions
3. [ ] Tests (YAML strict/legacy per decisions; extra cases: case, length, hyphen, variable resolving to bad value)
4. [ ] Helpers in `validate.py` (`is_valid_srv_protocol`, `is_valid_srv_service`), reusable by #81
5. [ ] `process_records` change, remove #70 entries from `known_failures.py`
6. [ ] Regression tool (both passes)
7. [ ] CLAUDE.md, test/README.md
8. [ ] Merge target, ready, CI, merge

## Decisions (user, via coordinator)
- Q1 (a): standard-strict rejects a protocol without "_" (`tcp`); legacy keeps
  accepting `tcp`/`udp`/`sctp`/`dccp` without "_" (the only legacy-specific part).
- Q2 (a): any case accepted (`_TCP`, `_SIP`); output stays lowercase as today
  (protocol without "_", service with "_").
- Q3 (b): service = "_" + RFC 6335 service name: 1-15 characters of
  `[A-Za-z0-9-]`, at least one letter, no leading/trailing/double hyphen.
  (Stricter than draft-05's dc-underscore-label; spec finding recorded by
  the orchestrator.)
- Q4 (a): variables stay supported in both fields; the resolved value is
  checked at apply time. Shared helpers `is_valid_srv_protocol` /
  `is_valid_srv_service` in validate.py for #81. validate_template untouched.
- Q5 (changed): `_sctp`/`_dccp` accepted in BOTH modes; all new rejections
  (`_tls`/`tls`, service without "_", host-name / multi-label service, too
  long, RFC 6335 rules) apply in BOTH modes. Only the Q1 leniency is legacy.
- Q6 (changed): `InvalidTemplate` for a bad literal template value.

## Pending confirmation
- Error type for a bad value that comes from a variable (e.g.
  `protocol: "%p%"` with `p=_tls`, `service: "_%s%"` with `s=-x`).
  Implemented for now as `InvalidData` (like other resolved-value checks,
  e.g. #72 numeric fields): the literal is checked before substitution
  (`InvalidTemplate`) only when it contains no variable; a value with a
  variable is checked after substitution (`InvalidData`). Tests
  `d05_srv_protocol_variable_invalid` / `d05_srv_service_variable_invalid`
  pin this and flip to `InvalidTemplate` if the user says so.
  DO NOT MERGE until confirmed.

## Legacy copies (proposal, applied since mechanical)
The 36 legacy copies of #70-annotated cases in
`legacy/process_records_tests.yaml` differ from their strict counterparts
only in SRV service/protocol values (`foo.com`, `sip`, `sip.example.com`,
`TLS`, `UDP`, ...). Under Q5 most of them would now raise in legacy too, and
with valid values they equal the strict cases, so they no longer pin
behaviour that draft-05 changes. Deleted, together with the
"Legacy counterpart" lines in the strict file and the header note. The Q1
leniency is pinned by a new legacy case with the strict id
`d05_srv_protocol_without_underscore_rejected` in
`legacy/draft05_process_records_tests.yaml` (expects success). The legacy
rejections are covered by Python tests in `test_DomainConnect.py`
(both modes), since they are not draft-05 differences.
