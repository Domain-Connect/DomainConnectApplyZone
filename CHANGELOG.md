# Changelog

## 5.0.0

Sync with [draft-ietf-dconn-domainconnect-05](https://datatracker.ietf.org/doc/draft-ietf-dconn-domainconnect/)
("draft-05"). **The default is now draft-05 behaviour (`compliance_mode="standard-strict"`).**
Where draft-05 changes an existing outcome, the behaviour of 4.x is still available with
`compliance_mode="legacy"`.

### Changed

#### Breaking changes

- **`compliance_mode` defaults to `"standard-strict"`.** Callers that need the behaviour of 4.x
  must pass `compliance_mode="legacy"` to `DomainConnect(...)`, `process_records`,
  `get_records_variables` and `DomainConnectTemplates.get_variable_names`.

Only in `"standard-strict"` (the new default; `"legacy"` keeps the 4.x behaviour):

- A `group_ids` value that matches no template record's `groupId` raises `InvalidGroupId`
  (legacy applies only the ungrouped records). An empty-string group id counts as not supplied.
- Ownership metadata of multi-aware calls is the list `_dc2` (one entry per template instance;
  a `_dc` read from the zone is converted). Re-apply and the essential cascade work per instance.
  A record whose `_dc2` changes is returned as deleted and added, even if its DNS data is the same.
- A template record identical to an existing record is never a conflict: the existing record
  (with its TTL) is kept and, multi-aware, shared by both templates.
- One TTL per RRset: a new record joining an existing RRset takes the lowest TTL of its existing
  records (e.g. a new SPF record takes the TTL of the other TXT records at its host).
- `spfRules` are validated (RFC 7208 terms; `all`, `redirect=` and `v=` are rejected), an existing
  SPF record that cannot be merged raises `InvalidData`, and multi-aware calls track which
  template added which SPF rule, so removing or re-applying a template removes its rules.
- An SRV `protocol` without the leading `_` (`tcp`) is rejected.

In both modes:

- `validate_template` (and so `create_template` / `update_template`) is stricter: it checks the
  draft-05 syntax rules in code, also without a `template.schema`. 2 of 3641 template versions
  from the Domain Connect Templates repository history fail it.
- `validate_template` raises `InvalidTemplate` (was `InvalidData`) for an invalid `providerId` /
  `serviceId` and for an invalid `syncPubKeyDomain` / `syncRedirectDomain`.
- New dependency `idna>=3.0`.
- Module layout: new modules `checks`, `spfutil`, `ownership` and `exceptions`. Their helpers and
  constants (e.g. `COMPLIANCE_*`, `APPLY_MODE_*`, the `check_*` functions, the SPF helpers) are
  not re-exported from `DomainConnectImpl`: import them from the new modules. All public names
  of 4.7.2 can still be imported from `DomainConnectImpl` and the package; the private helpers
  `_CORE_TYPES`, `_NORMALISE_CASE_PRESERVE`, `_is_int_field` and `_INT_FIELD_RE` are gone.
- The unused `apply_redir` argument was removed from `DomainConnect(...)`.
- `apply_template` has a new `mode` keyword, default `"sync"`: a template with `syncBlock: true`
  now raises `InvalidTemplate` unless `mode="async"` is passed.
- `apply_template` raises `InvalidTemplate` for an unsupported `templateSpecVersion` (only `1`
  is supported) and for a `crit` name that is not understood, and checks `syncPubKeyDomain`
  before a signature is verified.
- Stricter input checks at apply time:
  - `domain` and `host` must be valid names (`InvalidData`);
  - a `%` in a template field that is not `%%` or a `%variable%` raises `InvalidTemplate`;
    parameter values are no longer scanned for variables again;
  - `ttl`, `priority`, `weight` and `port` must be plain numbers after substitution (no leading
    zero; priority/weight/port at most 65535), else `InvalidData`;
  - SRV `protocol` must be `_tcp`, `_udp`, `_sctp` or `_dccp` (`_tls` is rejected) and `service`
    an `_` plus an RFC 6335 service name.
- Conflict rules: a CNAME deletes every other record at its name and every other record deletes
  a CNAME at its name (incl. custom types, SRV, NS; RRSIG, NSEC and KEY may coexist); an SRV
  record replaces only SRV records with the same service, protocol and name.
- SPFM: rules are merged term by term; the same mechanism with different qualifiers is kept once
  with the least restrictive one; several SPFM records at one host give one SPF record; the SPF
  record's ownership entry is always `essential: OnApply`, so changing it never removes a template.
- `qs2dict` percent-decodes names and values (`+` stays a plus) and raises `InvalidData` for a
  malformed escape. Callers that decoded its result themselves must stop doing so.
- `get_records_variables` / `get_variable_names` with a group also return the variables of
  records without `groupId`, accept a list of groups and no longer print.
- A multi-aware re-apply with group ids replaces only the records of these groups (and the
  ungrouped ones) and keeps the instance id.

#### Other changes

- Multi-aware ownership metadata (`_dc`, and `_dc2` in strict) carries the `groupId` of the
  template record, if it has one.
- Names are compared case-insensitively, and a U-label equals its A-label (`bücher` =
  `xn--bcher-kva`), in all conflict rules. Output keeps the form given.
- README.adoc and the Sphinx docs describe the new parameters, the checks before applying,
  the modules and the compliance suite.

### Added

- `compliance_mode` keyword (`"standard-strict"` / `"legacy"`) on `DomainConnect`,
  `process_records`, `get_records_variables` and `DomainConnectTemplates.get_variable_names`.
- `apply_template(mode="sync"|"async")`; in `"async"` a signature is optional but verified if
  `sig` or `key` is passed.
- `ttl_policy` (range or raster) on `DomainConnect` and `process_records`.
- `understood_extensions` for `crit` on `DomainConnect`, `process_records`,
  `DomainConnectTemplates` and `validate_template`.
- `InvalidGroupId` (subclass of `InvalidData`), see above.
- Internationalized domain names (IDNA2008 U-labels) in host, pointsTo and target.
- SRV target `.` ("service not available").
- `compliance/`: an implementation-agnostic draft-05 compliance suite that other implementations
  can run.
- Modules `checks` and `spfutil` with public helpers; README sections on them.

### Fixed

- `get_publickey`: fragment data starting or ending with `n` was cut; multi-string TXT records
  are concatenated; invalid or duplicate fragment indexes give no key. The `key` must be a
  single DNS label.
- `sig` is accepted percent-encoded, percent-decoded or form-decoded.
- `qs2dict` / `qsfilter`: a value containing `=` no longer fails.
- Legacy multi-aware re-apply of an SPFM template no longer loses the SPF record.
- A TTL above 2147483647 is reduced to 2147483647; invalid numbers raise `InvalidData` instead
  of `ValueError`.
- README: template file names are `<providerId>.<serviceId>.json`.

## 4.0.0

- Added full test coverage with standard unit tests.
- New functionality: template repository manipulation class `DomainConnectTemplates`.
