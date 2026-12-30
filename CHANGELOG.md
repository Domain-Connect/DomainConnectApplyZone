# Changelog

## Unreleased

- A multi-aware re-apply recognises `None` and `""` as the same host, including in
  stored ownership entries. In v2 this keeps the previous instance id and avoids
  reporting unchanged records as changes (#181).

## 5.0.0

Sync with [draft-ietf-dconn-domainconnect-05](https://datatracker.ietf.org/doc/draft-ietf-dconn-domainconnect/)
("draft-05"). **5.0.0 adds the draft-05 API in the new module `domainconnectzone.v2`, under the
names you know: `DomainConnect`, `process_records`, `get_records_variables` and
`DomainConnectTemplates` (with `get_variable_names`). The API of the package
(`domainconnectzone.DomainConnect`, `process_records`, ...) keeps its 4.7.3 signatures and
pre-draft-05 behaviour and is deprecated.** To move to draft-05, change the imports to
`from domainconnectzone.v2 import ...`, read the returned `ApplyResult` instead of the 3-tuple, and
pass the received query string as `query_string` instead of `qs`, `sig` and `key`. Some changes
apply to the existing API too; they are listed under "Breaking changes". Step by step instructions
are in "Migrating from 4.7.3 to 5.0.0" in `README.adoc`.

### Breaking changes (existing API, compared with 4.7.3)

- The unused `apply_redir` argument of `DomainConnect(...)` was removed.
- `apply_template` raises `InvalidTemplate` for a `templateSpecVersion` other than `1`, and for a
  `crit` name (template or record) that is present and not a draft-05 name.
- A template record `type` must be an uppercase RR type mnemonic (`dc-record-type`); otherwise
  `InvalidTemplate` is raised before anything changes, for every record of the template (4.7.3
  uppercased a lowercase type such as `txt`, and raised `TypeError` for e.g. `!INVALID`).
- `apply_template` checks `syncPubKeyDomain` and raises `InvalidTemplate` for an invalid one, also
  with `ignore_signature=True` (#156; 4.7.3: `InvalidSignature` after the DNS lookup, and no check
  with `ignore_signature`).
- `domain` must be a valid domain name and `host` a valid record name (`InvalidData`).
- The whole owner name of a record (record name plus domain) may have at most 253 octets
  (`InvalidData`, #157).
- TXT `data` in a template is DNS presentation format (draft-05 Section 6.2), decoded after
  variable substitution into the text that zone records hold (character-strings joined, no
  quotes, no escapes). `"Hello World"` gives the text `Hello World` (4.7.3: the text with the
  quote characters), `"a" "b"` gives `ab`, `\059` gives `;`, and a parameter value such as a
  quoted DKIM key `"v=DKIM1; ..." "..."` gives the joined key. Data without a leading quote is
  one string, spaces included, as before; only a backslash in it is now an escape. Malformed
  data (e.g. an unbalanced quote) raises `InvalidTemplate` (literal in the template; also in
  `validate_template`) or `InvalidData` (from a parameter). The library does not split text
  longer than 255 octets.
- A and AAAA `pointsTo` must be a plain IP address (`InvalidData`, #158). 4.7.3 accepted e.g.
  `192.0.2.1/32`, `3221225985` and `192.0.2`.
- `ttl`, `priority`, `weight` and `port` must be plain numbers after substitution: no sign, no
  leading zero, priority/weight/port at most 65535 (`InvalidData`; 4.7.3 accepted e.g. `-1`,
  `0300` and `70000`).
- The data of custom record types (e.g. CAA) must not contain line breaks or other control
  characters, tabs excepted (`InvalidData`, #159).
- SRV: `protocol` `_tls` and a `service` without the leading `_` are rejected. `service` must be
  `_` plus an RFC 6335 service name.
- Conflict rules:
  - a CNAME deletes every other record at its name, and every other record deletes a CNAME at its
    name, custom types included (RRSIG, NSEC and KEY may coexist). 4.7.3 left e.g. a CAA record
    next to a CNAME;
  - an SRV record replaces only SRV records with the same service, protocol and name (4.7.3 also
    deleted SRV records of other services at that name).
- SPFM:
  - the same mechanism with different qualifiers is kept once, with the least restrictive one;
  - several SPFM records at one host give one SPF record (4.7.3: two);
  - the ownership entry of the SPF record is always `essential: OnApply`, so changing or
    deleting it never removes a template.
- A multi-aware re-apply with `group_ids` replaces the previous records of these groups (and the
  ungrouped ones) and keeps the instance id. 4.7.3 kept the old records and added new ones with
  a new id.
- REDIR301/REDIR302 targets keep their case. 4.7.3 lowercased the whole URL, path and query
  included (#162).
- `qs2dict` percent-decodes names and values (`+` stays a plus) and raises `InvalidData` for a
  malformed escape. Callers that decoded its result themselves must stop doing so.
- `get_records_variables` / `DomainConnectTemplates.get_variable_names` with a group also return
  the variables of records without `groupId`, accept a list of groups and no longer print.
- `validate_template` (and so `create_template` / `update_template`) is stricter: it checks the
  draft-05 syntax rules in code, also without a `template.schema`. 2 of 3641 template versions
  from the Domain Connect Templates repository history fail it. It raises `InvalidTemplate` for
  every error (4.7.3: `InvalidData` for an invalid `providerId` or `syncPubKeyDomain`, `KeyError`
  for some missing fields).
- Python 3.11 or later is required. Support for Python 3.6 to 3.10 was removed, because fixes for
  known vulnerabilities in the dependencies are not released for these versions (`dnspython`
  2.9.2 needs Python 3.11). On an older Python, `pip` installs an earlier release.
  The tests now also run on Python 3.13, 3.14 and 3.15. The library follows the Python release
  cycle from now on, see "Supported Python versions" in `README.adoc`.
- New dependency `idna>=3.15`; the dependency `ipy` was removed.
- Raised minimum versions, so that no version with a known vulnerability is allowed:
  `cryptography>=50.0.0` (was 42.0.3), `dnspython>=2.9.2` (was 2.0.0) and `requests>=2.33.0`
  (was 2.31.0).
- Private helpers removed from `DomainConnectImpl`: `_CORE_TYPES`, `_NORMALISE_CASE_PRESERVE`,
  `_is_int_field`. All public names of 4.7.3 can still be imported from `DomainConnectImpl` and
  the package.

### Deprecated

- `domainconnectzone.DomainConnect` (and its `apply_template`), `process_records`,
  `DomainConnectImpl.get_records_variables` and `DomainConnectTemplates.get_variable_names` emit
  a `DeprecationWarning` (`DomainConnect` in its constructor) that names the replacement in
  `domainconnectzone.v2`. They will be removed in a later major release.

### Added

- Module `domainconnectzone.v2`, the draft-05 API (#130):
  - `DomainConnect(provider_id, service_id, template_path, template, redir_template_records,
    ttl_policy, understood_extensions)`;
  - `DomainConnect.apply_template(zone_records, domain, host, params, group_ids, query_string,
    ignore_signature, multi_aware, unique_id, mode)` and `process_records(...)` return an
    `ApplyResult` with `created`, `deleted`, `changed` (a list of `(before, after)` tuples) and
    `final`. A deleted and an added record are one change when the pairing is unambiguous (same
    owner name and type, and the same client `id`, or the same content apart from ownership, or
    the only deleted and added record of that name and type); a record whose only change is its
    ownership is a change, and `after` gets the `id` of `before`. Output records carry no
    `_delete` / `_replace` flags;
  - input zone records may carry an optional client `id` (a str, unique in the zone, else
    `InvalidData`), kept on deleted, changed and final records;
  - `apply_template` and `verify_sig` take `query_string`, the query string exactly as received
    (with `sig` and `key`), and split it: the signed data is the rest, not reordered, decoded or
    re-encoded. `sig` or `key` given more than once raises `InvalidSignature`;
  - `apply_template(mode="sync"|"async")`: in `"sync"` a template with `syncBlock: true` raises
    `InvalidTemplate`; in `"async"` a signature is optional, but verified if the query string
    carries `sig` or `key`. An invalid `syncPubKeyDomain` raises `InvalidTemplate` in both modes
    (#156);
  - `ttl_policy` (range or raster) and `understood_extensions` (extension names for `crit`) on
    `DomainConnect` and `process_records`;
  - `get_records_variables` and `DomainConnectTemplates.get_variable_names` follow draft-05;
  - removing an applied template from a zone that tracks ownership (`_dc2`, #142):
    `remove_template(zone_records, provider_id, service_id, host, group_ids, instance_id)`,
    `remove_template_instance(zone_records, instance_id)` and
    `DomainConnect.remove_template(zone_records, domain, host, group_ids, instance_id)`: the
    instance's ownership entries are removed from every record; records left without owner are
    deleted, shared and pre-existing records stay, SPF records built by SPFM are recomputed;
  - editing records by hand (#143): `edit_records(zone_records, remove, add, cascade=True,
    conflicts="dns")` removes and adds records and returns the whole change: the existing
    records the added ones conflict with (`"dns"`: CNAME exclusivity; `"template"`: the draft-05
    conflict rules; `"none"`), and, with `cascade`, the template instances a deleted record with
    `essential: Always` breaks. Adding a record identical to an existing one keeps that record;
    if a template owns it, it is marked `preExisting`, so it stays when its last template is
    removed;
  - these return an `EditResult`: an `ApplyResult` with `removed_instances`, the template
    instances no longer applied afterwards;
  - `group_ids` that match no template record raise `InvalidGroupId` (new subclass of
    `InvalidData`); an empty-string group id counts as not supplied;
  - multi-aware ownership metadata is the list `_dc2`, one entry per template instance (a `_dc`
    read from the zone is converted); re-apply and the essential cascade work per instance. With
    several previous instances of a template on the host, a group re-apply is a new instance and
    removes all of them;
  - re-applying a template (not `multiInstance`) to the same host keeps the id of its single
    previous instance, with or without `group_ids`; `unique_id` is then not used. Records that
    stay the same (DNS data, TTL and owners) are not reported (#141). The existing API still
    writes `unique_id` on a re-apply without `group_ids`;
  - a template record identical to an existing record is never a conflict: the existing record
    (with its TTL) is kept and, multi-aware, shared;
  - one TTL per RRset: a new record joining an existing RRset takes the lowest TTL of its existing
    records;
  - `spfRules` are validated as RFC 7208 terms, an existing SPF record that cannot be merged
    raises `InvalidData`, and multi-aware calls track which template added which SPF rule;
  - an SRV `protocol` without the leading `_` (`tcp`) is rejected (the existing API accepts it,
    as in 4.7.3);
  - `@` as the `host` argument raises `InvalidData` (draft-05 Section 8.3.2: the host is a
    domain name or empty; #43). The existing API behaves as in 4.7.3: it accepts `@` for
    template records at the apex (`@`), any other record name raises `InvalidData`;
  - a template host or name that is `@` only because of a variable value (`%v%` with `v=@`)
    raises `InvalidData` (draft-05 Section 6.2; #53). Only a literal `@` in the template means
    the root; send an empty value instead. The existing API still treats it as the root.
- In both APIs:
  - `%%` in a template field is a literal `%` (4.7.3: `MissingParameter`);
  - internationalized domain names (IDNA2008 U-labels) in host, pointsTo and target; a U-label
    equals its A-label in all conflict rules (`bücher` = `xn--bcher-kva`); output keeps the form
    given. Names are lowercased before the check, also `syncPubKeyDomain` and
    `syncRedirectDomain` in `validate_template` (`Bücher.de` is accepted);
  - SRV target `.` ("service not available");
  - an absolute wildcard host for the domain (`*.example.com.`) is no longer placed below the
    `host` argument (4.7.3: `*.bar` instead of `*` with host `bar`; #160);
  - multi-aware ownership metadata (`_dc`, `_dc2`) carries the `groupId` of the template record;
  - `is_active_record` / `get_active_records` in `DomainConnectImpl` (draft-05 group rule);
  - `understood_extensions` on `DomainConnectTemplates(...)` and `validate_template`;
  - `DomainConnectTemplates.get_template(provider_id, service_id)` returns one template, or `None`,
    without reading the whole directory (#59);
  - new modules `checks`, `spfutil`, `txtutil`, `ownership`, `exceptions` and `result` with public helpers
    and constants (import them from these modules);
  - `compliance/`: an implementation-agnostic draft-05 compliance suite that other
    implementations can run, split into topic files, each case annotated with the spec
    sections it checks.

### Changed

- A TTL above 2147483647 is reduced to 2147483647.
- README.adoc and the Sphinx docs describe the v2 API, the deprecated API, the checks before
  applying, the modules and the compliance suite.

### Fixed

- `get_publickey`: a TXT record at the key name without both `p` and `d` is ignored, whatever else
  it contains; one with e.g. `a=ES256` made the verification fail (#163).
- `get_publickey`: fragment data starting or ending with `n` was cut; multi-string TXT records
  are concatenated; invalid or duplicate fragment indexes give no key. The `key` must be a
  single DNS label.
- `sig` is accepted percent-encoded, percent-decoded or form-decoded.
- `qs2dict` / `qsfilter`: a value containing `=` no longer fails.
- `process_records` (both APIs) no longer modifies the `template_records` list passed in; calling
  it twice with the same list gave hosts such as `foo.bar.bar` (#138).
- A substituted value that is not a number in `ttl`, `priority`, `weight` or `port` raises
  `InvalidData` instead of `ValueError`.
- Multi-aware re-apply of an SPFM template no longer loses the SPF record.
- `validate_template` no longer fails with `KeyError` on a record missing a required field.
- README: template file names are `<providerId>.<serviceId>.json`.

## 4.0.0

- Added full test coverage with standard unit tests.
- New functionality: template repository manipulation class `DomainConnectTemplates`.
