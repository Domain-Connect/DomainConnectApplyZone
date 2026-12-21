# Spec findings from implementing draft-05 (DomainConnectApplyZone #86)

Proposed issues for Domain-Connect/spec. Nothing has been posted yet.

================

https://github.com/Domain-Connect/spec/issues/235

## Shared identical record: what happens when the template is removed?

- 10.4.1.3 says an identical record is shared between "the existing configuration" and the new template.
- It doesn't say the record must stay when that template is later removed or replaced.
- We keep it, because the record was there before the template. Worth stating explicitly.


## Re-apply vs. identical records: which rule comes first?

- On re-apply, 10.1 step 5c removes the previous instance, and 10.4.1.3 says identical records are not a conflict.
- If the re-applied template produces exactly the same record, it's unclear whether the record is deleted and written again, or just kept.
- We delete and re-add, so a TTL change in the template takes effect.


## Identical records with a different TTL

- "Byte-identical" covers owner, type, class and RDATA, but not TTL.
- Which TTL should the shared record end up with: the existing one or the template's?
- We keep the existing TTL.

================

https://github.com/Domain-Connect/spec/issues/236

## What may spfRules contain?

- One place says "everything but leading v=spf1 and trailing all". 6.2 says "only mechanism and modifier terms".
- redirect= makes merging meaningless. exp= can only appear once. Unknown modifiers aren't mentioned.
- We reject redirect=, allow one exp=, and allow unknown modifiers.


## When is an existing SPF record "unmergeable"?

- The spec says to treat it like a conflict, but gives no criteria.
- Candidates: more than one SPF record at the host, two exp= terms, redirect=, a missing "all", an "all" that isn't last.
- We treat the first three as unmergeable and merge in the other two cases.


## Empty spfRules

- An empty value (or one that becomes empty after substitution) isn't covered.
- Without a rule, an implementation may write a bare "v=spf1 ~all", which changes mail handling.
- We reject it.


## Validate spfRules before or after variable substitution?

- Not stated. Parameters can inject anything, including "~all".
- Three real templates in the Templates repo pass "include:... ~all" through a parameter, and the editor accepted them.
- We validate after substitution, so these now fail.


## Should "all" be allowed in spfRules after all?

- The current text excludes it, but real templates use it (see above).
- Allowing it means defining how it merges with the record's existing "all".


## When are two SPF terms "the same rule"?

- Needed for de-duplication and for the "least restrictive" rule.
- Not defined: case, "+" vs. no qualifier, macro text, term order.
- We compare case-insensitively, treat "+" as no qualifier, and keep macro letters case-sensitive.


## Is "least restrictive wins" a good idea?

- SPFM says that if several sources give the same rule with different qualifiers, the least restrictive one SHOULD win.
- This can weaken a policy the domain owner set: an existing "-include:x" becomes "include:x" when a template adds it.
- It's also unclear whether "+" (pass) ranks above "?", and whether the existing record counts as a source at all.


## SPF record edited by hand: what happens at the next recompute?

- The SPFM section says providers SHOULD let the user modify the merged SPF record.
- It doesn't say what happens to those edits when a template is later applied or removed and the record is recomputed.
- We keep the user's added terms, and their removals of pre-existing terms. A contributed term the user deleted comes back while its template is still applied.


## Pre-existing SPF terms vs. "rules contributed only by a removed template"

- Rules contributed only by a removed template must not be carried over. But a rule might also have been in the record before any template.
- The draft doesn't say whether such a rule stays when the template that also added it is removed, or whether a qualifier the template loosened goes back.
- We store the record's original terms and restore them.


## Editorial: incomplete sentence in the SPFM section

- "...MUST handle this situation the same way as a conflict and either let the end-user resolve it in the UX."
- The "or" alternative is missing.

================ entered issues till this point

## Minor: unknown extra groupIds

Spec issue: [Domain-Connect/spec#237](https://github.com/Domain-Connect/spec/issues/237)

- 10.3 only requires an error when none of the given groupIds matches.
- It doesn't say outright that unknown extra ids are ignored when at least one matches. That only follows from rule 2.
- One sentence would make it explicit. We ignore them.


## Empty vs. missing apply parameters

Spec issue: [Domain-Connect/spec#238](https://github.com/Domain-Connect/spec/issues/238)

- Only "host" says it explicitly (9.3.1): empty or absent means the zone apex. For the other parameters it's open.
- Where the grammar forbids empty values (groupId, providerName, serviceName, key, crit, redirect_uri), the draft doesn't say whether an empty value is an error or the same as "not supplied". For groupId this decides between an error and applying everything. We treat an empty groupId as not supplied.
- Variable values are the opposite case: dc-prop-value allows an empty value, so "var=" is a real value and must not count as missing. One general sentence covering both cases would help.


## dc-key-label: "a-label" is probably meant as "LDH label"

Spec issue: [Domain-Connect/spec#239](https://github.com/Domain-Connect/spec/issues/239)

- The grammar says dc-key-label = a-label / dc-underscore-label.
- In RFC 5890, an A-label is only an IDN label starting with "xn--". Read literally, a plain key like "key1" would be invalid.
- We accept any LDH label (letters, digits, hyphens, 1-63 octets) or an underscore label. The grammar should say that.


## Which fields does %% escaping apply to? (follow-up to #232)

Spec issue: [Domain-Connect/spec#240](https://github.com/Domain-Connect/spec/issues/240)

- The proposal says "every template string field", but the fields aren't listed.
- Fields that are never substituted (groupId, txtConflictMatchingPrefix, ...) shouldn't contain % at all.
- We apply it only to the fields that are substituted.


## Numeric grammar allows leading zeros

Spec issue: [Domain-Connect/spec#241](https://github.com/Domain-Connect/spec/issues/241)

- dc-ttl-value = 1*DIGIT accepts "0300", and dc-uint16-value = %x30-39 *4DIGIT accepts "00080".
- Leading zeros only make room for ambiguity (octal readings, "00080" vs "000080" being valid vs invalid), and nobody needs them.
- Proposal: no leading zeros, i.e. "0" / %x31-39 *DIGIT (uint16 up to 5 digits, max 65535). We reject them already (#72).


## syncRedirectDomain: is "" "not set" or invalid?

Spec issue: [Domain-Connect/spec#242](https://github.com/Domain-Connect/spec/issues/242)

- dc-host-list needs at least one domain name, so "syncRedirectDomain": "" breaks the MUST.
- But the redirect rules say "if syncRedirectDomain is not set ..." and a provider could read "" as not set.
- Proposal: say "" is invalid (or say explicitly that absent and "" are the same). We reject it (#80).


## dc-srv-service is looser than RFC 6335 service names

Spec issue: [Domain-Connect/spec#243](https://github.com/Domain-Connect/spec/issues/243)

- The grammar allows "_" plus 1-62 letters, digits and hyphens, so "_-x-", "_123" or a 40-character name pass.
- RFC 6335 service names are 1-15 characters, at least one letter, no leading, trailing or double hyphen.
- Proposal: reference RFC 6335 section 5.1 for the part after "_". We apply those rules (#70).


## host / pointsTo / target as "domain-name" rules out underscores

Spec issue: [Domain-Connect/spec#244](https://github.com/Domain-Connect/spec/issues/244)

- draft-05 says host/name (after substitution), pointsTo and target are domain-name, i.e. RFC 5890 names.
- Real templates use underscore labels everywhere (_domainkey, _dmarc, ...) and even underscores inside labels (dkim1_key). Single-label relative hosts also don't fit.
- Proposal: a separate "dns-name" rule for record fields that allows underscore labels and underscores inside labels (real DKIM selectors use them), with IDN labels checked per IDNA2008. We accept both (#79).


## TXT: are txtConflictMatchingMode/Prefix required?

Spec issue: [Domain-Connect/spec#245](https://github.com/Domain-Connect/spec/issues/245)

- Table 1 lists both as required for TXT, but Section 6.2 gives the mode a default of None.
- Taken literally, 358 real templates fail on the mode and 1350 on the prefix.
- Proposal: mode optional (default None), prefix required only with mode Prefix. That's what we do (#81).


## dc-conflict-prefix excludes space

Spec issue: [Domain-Connect/spec#246](https://github.com/Domain-Connect/spec/issues/246)

- The grammar is %x21-7E, but real DKIM prefixes look like "v=DKIM1; k=rsa; p=".
- Proposal: allow space (%x20-7E), non-empty. We do (#81).


## "data MUST NOT be present" vs "ignore undefined fields"

Spec issue: [Domain-Connect/spec#247](https://github.com/Domain-Connect/spec/issues/247)

- Section 6.2 says data MUST NOT be present on A/AAAA/CNAME/MX/NS/SRV/SPFM records.
- Section 6.2.1 says fields not defined for a type are ignored.
- Pick one. We ignore it (#81).

## Are variable names case-sensitive?

Spec issue: [Domain-Connect/spec#248](https://github.com/Domain-Connect/spec/issues/248)

- The draft never says. groupId matching is explicitly case-sensitive, variable names aren't mentioned.
- The reserved-name rule uses dc-predefined-param, which is ABNF and so case-insensitive (RFC 5234). So %Domain% collides with "domain", but is it also the built-in %domain%? And %FQDN% doesn't collide at all ("fqdn" isn't a predefined param), so it's a user variable?
- Proposal: say variable names are case-sensitive and the built-ins are exactly %host%, %domain%, %fqdn%; state the collision check is case-insensitive. That's what we do (#81).


================ entered issues till this point (#237-#248)

===> no draft issue (APEXCNAME and REDIR301/302 are not in scope of the draft)

## Table 1 has no rows for APEXCNAME and REDIR301/302

- Required fields for these types aren't listed anywhere.
- We require pointsTo + ttl for APEXCNAME and host + target for REDIR (#81).


## Group re-apply with several existing instances

Not posted (user decision).

- 10.3/10.4 don't say what a group re-apply does when several instances of the template exist on the host (only possible after the template changed from multiInstance to non-multiInstance).
- We treat the application as a new instance that conflicts with all previous instances, so they are removed entirely. One sentence would settle it.


## SPFM merge into another template's essential record

Spec issue: posted as a comment on [Domain-Connect/spec#236](https://github.com/Domain-Connect/spec/issues/236#issuecomment-7783103205)

- 9.4 makes the merged SPF record non-essential, but 10.4.1.2 says modifying an essential record is a conflict indicator.
- When the SPF TXT record is owned by another template with essential: Always, it's unclear whether the merge removes that template, aborts, or just merges.
- We merge and cascade nothing. The spec should say SPFM merges never trigger the essential cascade.


## Invalid TTL at apply time: reject or pick a default?

Spec issue: [Domain-Connect/spec#250](https://github.com/Domain-Connect/spec/issues/250)

- 6.2 says the ttl MUST conform to dc-ttl-value, but also that a provider SHOULD NOT reject the template for an invalid value and should pick the nearest supported value or a default.
- Unclear whether that leniency covers syntax errors (-1, "abc", 1.5) or only out-of-range numbers.
- We reject a syntax error with an error and clamp only values above the maximum.


## Additions from the compliance suite review

Posted as comments on #244, #236 and #247.

- #244: same for a leading "*" (RFC 4592 wildcard) in host/pointsTo, and for uppercase in U-labels ("Bücher"): we accept both, lowercasing first.
- #236: the output text of a merge isn't specified (keep the existing "all" qualifier and term text?). We keep both. An existing record with an invalid term: we treat it as unmergeable (error).
- #247: same clash for property and field names that break the naming syntax. We reject them in template validation.


## CNAME and DNSSEC types

Spec issue: [Domain-Connect/spec#251](https://github.com/Domain-Connect/spec/issues/251)

- 10.4 says a CNAME conflicts with "any other record".
- RFC 2181 10.1 lets RRSIG, NSEC and KEY sit next to a CNAME.
- We let them coexist. 10.4 should name the exceptions.


## SRV conflicts: which "host"?

Spec issue: [Domain-Connect/spec#252](https://github.com/Domain-Connect/spec/issues/252)

- For SRV, the spec doesn't say whether "same host" means name or the full owner _service._proto.name.
- We use the full owner name, so _sip._tcp doesn't remove _xmpp._tcp.


## crit on a record left out by groupId

Spec issue: [Domain-Connect/spec#253](https://github.com/Domain-Connect/spec/issues/253)

- 6.2.1 says crit rejects the template as a whole, 10.3 says inactive records are excluded from all processing.
- We check crit on all records, so the template is rejected. Please confirm.


## Single-label and numeric-TLD domain names

Spec issue: [Domain-Connect/spec#254](https://github.com/Domain-Connect/spec/issues/254)

- The domain-name rule (RFC 5890 based) doesn't exclude a single label or an all-digit TLD.
- We reject both for the domain parameter, syncPubKeyDomain and syncRedirectDomain. Should the spec say so?


## "@" alone in TXT data

Merged into Domain-Connect/spec#256 (TXT data).

- A comment in the Section 3 grammar allows "@" alone in data fields, 9.1.2 lists it only for host, name, pointsTo and target.
- We keep "@" in TXT data as a literal.


## Public key records that don't parse

Spec issue: [Domain-Connect/spec#255](https://github.com/Domain-Connect/spec/issues/255)

- The spec doesn't say what to do with a key record without p=, unknown keys, or an algorithm other than RS256.
- We ignore malformed records and unknown keys, and support RS256 only.


## TXT data in presentation format (#133)

Spec issue: [Domain-Connect/spec#256](https://github.com/Domain-Connect/spec/issues/256) (with the "@" finding)

- 6.2 lets the quotes of a single string be dropped even with spaces, which RFC 1035 doesn't. Escapes and a bare " in that form aren't covered. We decode escapes and keep a bare " literal.
- dc-prop-value says parameters are presentation format, but not how they combine with the template's quoting. We parse after substitution.
- Nobody is named for splitting text over 255 octets, and "starts with" for Prefix isn't defined for multi-string records. We leave splitting to the provider and match on the joined text.


## "@" as a variable value in host/name (#53)

Spec issue: [Domain-Connect/spec#257](https://github.com/Domain-Connect/spec/issues/257)

- 6.2 says host/name after substitution MUST be a domain-name or empty, but 9.3.2 says a rendered "@" is the root. A variable whose value is "@" (e.g. %inboundMXDomain%=@) hits both.
- Real templates rely on it (Resend, dub.co, mailercloud test links pass "@").
- We follow 6.2 and reject it; only a literal "@" in the template means the root. The spec should pick one and say it in 9.3.2.
