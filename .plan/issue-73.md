# Issue #73: CNAME exclusivity against custom types, SPFM and SRV owner names (draft-05 §10.4)

Part of plan #86. Branch `fix/issue-73-cname-exclusivity`, from and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` (be7d0d5).
Coordinate with #75 (identical records), #78/#77 (SPFM), #74 (RRset TTL),
#79 (IDN, owner-name comparison: one name-key helper for #79 to swap).

## Goal
§10.4: "A CNAME record conflicts with any other record on the same host,
including another CNAME, and any existing records conflict with a CNAME."
Today `_delete_map['CNAME']` misses custom types, SRV (by full owner name)
and NS-via-map (NS is deleted by `_delete_ns_above`); custom records, SPFM
and SRV never delete an existing CNAME. Known failures (5, #73):
`d05_cname_over_existing_caa`, `d05_cname_over_existing_srv`,
`d05_existing_cname_under_caa`, `d05_existing_cname_under_spfm`,
`d05_existing_cname_under_srv`. `d05_cname_over_existing_ns` passes already
(regression guard, user decision in #73: NS included).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done |
| 2 | Read issue, spec, code; baseline; corpus impact; collect design questions | done |
| 3 | Design decisions from the user (Q1-Q9) | done |
| 4 | Tests (YAML strict, every RR type incl. custom; legacy both-mode cases) failing first | in progress |
| 5 | Implementation (owner-name helper, per-type conflict marking) | todo |
| 6 | Remove #73 known failures; full test run | todo |
| 7 | Regression tool (both passes), corpus impact | todo |
| 8 | CLAUDE.md conflict rules, docs | todo |
| 9 | Finish: merge target, PR ready, CI, merge | todo |

## Baseline (be7d0d5)
pytest: 1467 passed, 49 xfailed. Regression tool: legacy 2725 OK, standard-strict 2725 OK.

## Findings
- Code today: `_delete_map['CNAME']` = A, AAAA, CNAME, MX, TXT, REDIR301/302;
  NS at/above the name is deleted by `_delete_ns_above` (so
  `d05_cname_over_existing_ns` passes). `process_custom_record` deletes
  nothing; `process_srv_record` deletes only SRV with the same `name`;
  `process_spfm_record` and the strict multi-aware SPFM branch (#77) never
  delete a CNAME. APEXCNAME deletes A, AAAA, CNAME, MX, TXT, REDIR at `@`;
  REDIR deletes CNAME and REDIR at its host.
- There is no shared owner-name helper yet: names are compared with inline
  `.lower()` (records are lowercased by `_normalise_record`); `_rrset_key`
  (#74) is the only place building the SRV owner name. Plan: one
  `_name_key(name)` (today `.lower()`; #79 swaps in the IDN-normalised key)
  and `_owner_name(record)` (SRV: `service._proto[.name]`), used by the new
  CNAME rule (and by the self-conflict check if Q5 says so).
- Throw-away prototype (both modes, both directions, SRV full owner name,
  APEXCNAME/REDIR unchanged; diff kept in the scratchpad, reverted):
  - unit tests: exactly the 5 #73 known failures flip to pass; no legacy or
    other strict test changes.
  - regression corpus (2725 PRs, both passes): **0 links change outcome**;
    with logging, the new rule never triggers on any corpus link.
- Template-internal conflicts (`check_conflict_with_self`) compare `name`
  only, not the DNS owner name:
  - CNAME `www` + SRV `name: www` (owner `_sip._tcp.www`): wrongly rejected
    (`InvalidData`), both modes.
  - CNAME `_sip._tcp.www` + SRV `_sip`/`_tcp`/`www`: wrongly accepted.
  - CNAME `www` + SPFM `www`: rejected, except strict multi-aware, where the
    SPF record is built after the loop (#77) and is never self-checked, so
    the template is accepted and the zone gets CNAME + TXT at `www`.
- Side finding (not #73): an SRV template record deletes every existing SRV
  with the same `name`, regardless of service/protocol (applying `_sip._tcp`
  deletes `_xmpp._tcp` at the same name), both modes. §10.4 says "MX and SRV
  records conflict with any other record of the same type on the same host";
  the DNS owner name of an SRV includes `_service._proto`.

## Open questions
None. The questions Q1-Q9 (kept below for reference) are decided.

## Decisions
User, via coordinator, 2026-12-13: all recommendations accepted except Q9.
- Q1 (a): both modes (plain bug fix).
- Q2 (a): full SRV owner name (`service._proto[.name]`) in both directions;
  Q2b (ii): the NS rule uses the full owner name too.
- Q3 (a): APEXCNAME stays as is.
- Q4 (a): normal deletion plus essential cascade, no special case.
- Q5 (a): fix `check_conflict_with_self` in both modes (owner names; SPFM
  host vs CNAME also in the strict multi-aware branch).
- Q6 (a): no NS exception; drop the "non-NS" wording in CLAUDE.md.
- Q7 (a): RRSIG, NSEC and KEY are exempt in both directions.
- Q8 (a): no special rule for identical records.
- Q9 (b) CHANGED: fixed in this PR, both modes: an SRV template record
  conflicts only with SRV records at the same full owner name (service +
  protocol + name).
- Helpers: `_name_key(name)` (the #79 agent plugs its normalised key in
  here) and `_owner_name(record)`.
- (#73 comment) A CNAME conflicts with any other record at the same owner
  name, including NS. The "non-NS" exception in CLAUDE.md goes away.
## Questions asked (decided, see Decisions)

Corpus impact for context: the prototype of the full rule (both modes, both
directions, SRV by full owner name) changes **0 of 2725** regression PRs in
either mode; the new rule never fires on any corpus link.

**Q1 – Modes.** CNAME exclusivity for custom types, SPFM and SRV.
- (a) Both modes: a plain bug fix. Today's output is a zone that RFC 1034
  §3.6.2 / RFC 2181 §10.1 forbid (most DNS servers refuse it), so nobody can
  depend on it. 0 corpus links change.
- (b) standard-strict only, legacy keeps today's behaviour (needs legacy
  YAML cases that pin down the invalid CNAME + CAA output).
- Recommendation: (a).

**Q2 – SRV owner name.** The zone format stores an SRV as `name` +
`service` + `protocol`; its DNS owner name is `service._proto[.name]`
(`name: @` gives `_sip._tcp`).
- (a) Compare the full owner name in both directions: a CNAME at `_sip._tcp`
  deletes the SRV `_sip`/`tcp`/`@`; an SRV template record deletes a CNAME at
  `_sip._tcp[.name]`. A CNAME at `www` does not touch an SRV with `name: www`
  (different owner). This is what the #85 tests expect.
- (b) Compare `name` only (as the rest of the code does today); the #85 tests
  `d05_cname_over_existing_srv` / `d05_existing_cname_under_srv` would have to
  be changed.
- Sub-question Q2b: for the NS rule (`_delete_ns_above`) an SRV uses its
  `name` today. (i) Leave it (the owner `_sip._tcp.foo` is below `foo` anyway,
  only NS at `_tcp.foo`/`_sip._tcp.foo` would be missed). (ii) Use the full
  owner name too, for consistency.
- Recommendation: (a), Q2b (ii).

**Q3 – APEXCNAME.** It is a provider pseudo-type (reserved in draft-05 with
no semantics), not a DNS CNAME. Today it deletes A, AAAA, CNAME, MX, TXT,
REDIR at `@`; nothing deletes an existing APEXCNAME except CNAME/APEXCNAME.
- (a) Leave APEXCNAME as is in #73 (out of scope; RFC 2181 does not apply
  to it; an apex must keep SOA/NS anyway).
- (b) Treat it like a CNAME: it also deletes custom types (CAA, HTTPS...) at
  `@`, and A/AAAA/MX/TXT/custom/SPFM at `@` delete an existing APEXCNAME.
- Recommendation: (a). (REDIR needs nothing: REDIR already deletes a CNAME
  at its host and a CNAME already deletes REDIR.)

**Q4 – Existing CNAME owned by another template (multi-aware).** When a
CAA/SRV/SPFM record of template Y deletes a CNAME owned by template X with
`essential: Always`:
- (a) The normal rule: the deleted record cascades and removes instance X
  (strict: the instances that owned it with `Always`; legacy: the template on
  that host), as for every other conflict today (§10.4.1.2 "remove the full
  template").
- (b) Raise a conflict error instead of deleting.
- Recommendation: (a), no special case.

**Q5 – Template-internal conflicts (`check_conflict_with_self`).** It
compares `name` only and skips the SPF record of strict multi-aware SPFM.
- (a) Fix within #73, both modes: compare DNS owner names (SRV full owner
  name), and check the SPFM host against the template's CNAMEs in the strict
  multi-aware branch too. Effects: CNAME `www` + SRV `name: www` is accepted
  (rejected today); CNAME `_sip._tcp` + SRV `_sip`/`_tcp`/`@` raises
  `InvalidData`; CNAME `www` + SPFM `www` raises in strict multi-aware too
  (accepted today, giving CNAME + TXT).
- (b) Leave `check_conflict_with_self` as is (separate issue).
- Recommendation: (a).

**Q6 – NS.** Decided in #73 (CNAME conflicts with NS too). Today this works
via `_delete_ns_above` (NS at or above the CNAME name), and an NS template
record deletes everything at/below it. No code change; only CLAUDE.md drops
the "non-NS" wording. Confirm no further NS exception is wanted:
- (a) No exception (as decided). (b) Keep NS at the same name.
- Recommendation: (a).

**Q7 – DNSSEC types.** RFC 2181 §10.1 / RFC 4035 §2.5 allow RRSIG and NSEC
(and KEY) next to a CNAME. Custom types accept any type name, so a zone (or
a template) could contain them.
- (a) Exempt RRSIG, NSEC and KEY in both directions: a CNAME does not delete
  them, and they do not delete a CNAME.
- (b) No exception: "any other record".
- Recommendation: (a) (no corpus use; matches RFC 2181's own exception).

**Q8 – Identical records (#75).** The conflict is marked in the per-type
processing, so `_share_identical_records` still runs afterwards and keeps an
identical record whatever marked it. The only way a kept identical record
could sit next to a CNAME is a template containing both at the same owner
name, which the self-conflict check rejects (Q5).
- (a) No special rule. (b) Something else you have in mind.
- Recommendation: (a).

**Q9 – SRV vs SRV (side finding, not #73).** An SRV template record deletes
every SRV with the same `name` regardless of service/protocol (`_sip._tcp`
deletes `_xmpp._tcp`), both modes.
- (a) Leave it out of #73; record it as a separate issue / spec finding.
- (b) Fix it in #73 too (SRV conflicts only with SRV at the same full owner
  name; mode split to decide).
- Recommendation: (a).
