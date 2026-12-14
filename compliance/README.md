# Domain Connect compliance suite

An implementation-agnostic test suite for the template-apply side of
[Domain Connect](https://www.domainconnect.org/)
([draft-ietf-dconn-domainconnect-05](https://datatracker.ietf.org/doc/draft-ietf-dconn-domainconnect/)).
A DNS provider can run it against its own implementation without knowing the
API or data model of this library.

The cases are YAML. Each case gives an inline Domain Connect template, the
apply parameters and a zone made of plain DNS records. It expects either
**success**, with the zone after the apply, or **error**. Exception names,
messages, record counts and ownership metadata are not part of the suite.

## Layout

| Folder | `suite_type` | What a case tests |
|---|---|---|
| `apply/` | `apply` | One template apply on a zone |
| `apply_sequence/` | `apply_sequence` | Several applies in a row on one zone |
| `validate_template/` | `validate_template` | Template syntax check: valid or invalid |
| `verify_signature/` | `verify_signature` | Signature check of the synchronous flow |
| `public_key/` | `public_key` | Assembling the public key from TXT records |
| `templates/` | | Template files referenced by cases (`template_ref`), named `<providerId>.<serviceId>.json` |
| `schema/compliance-suite.schema.json` | | JSON schema of all suite files |

The file names show where the cases came from in this library
(`process_records_tests.yaml`, `draft05_*`, ...). Every suite file has the
top-level keys `version` (`"1.0"`), `suite_type`, `description` and `tests`.
Case ids are unique across the whole suite.

## Records

A record is `{name, type, ttl, rdata}`:

- `name`: the owner name, a fully-qualified domain name with a trailing dot
  (`www.example.com.`). An SRV owner includes service and protocol
  (`_sip._tcp.example.com.`).
- `type`: the RR type (`A`, `AAAA`, `CNAME`, `MX`, `NS`, `SRV`, `TXT`, `CAA`, `TYPE256`, ...).
- `ttl`: TTL in seconds. It is missing for redirect pseudo-records.
- `rdata`: RDATA in presentation (master file) format. TXT is quoted
  character-strings (`"v=spf1 ~all"`, split into strings of at most 255
  characters). MX is `10 mx.example.net.`. SRV is `priority weight port target.`.

Pseudo-types for features that are not plain DNS:

- `{type: APEXCNAME, rdata: target.example.net.}`: a CNAME at the apex
  (flattened by the provider). Cases with it carry the tag `apexcname`.
- `{type: REDIR301 | REDIR302, rdata: http://...}`: an HTTP redirect, no TTL.
  Cases with it carry the tag `redirect`. The A/AAAA records a provider adds
  to serve the redirect are provider policy, so they are not in the expected
  zone.

A runner that does not support a pseudo-type can skip cases by tag, or map
the pseudo-record to its own representation.

## `apply` cases

```yaml
- id: cname_delete
  description: CNAME deletes all non-NS records at the same host
  kind: both                    # tracking | non-tracking | both
  tags: [apexcname]             # optional
  input:
    domain: foo.com
    host: bar                   # optional; absent or "" = apex
    params: {IP: 192.0.2.1}     # optional
    group_ids: [g1]             # optional groupId parameter
    mode: sync                  # optional: sync (default) or async
    qs: "..."                   # optional: signed query string
    sig: "..."                  # optional: signature
    key: _dck1                  # optional: key (host prefix of the public key)
    dns:                        # optional: TXT answers for the public key lookup
      _dck1.example.net: [["p=1,a=RS256,d=MIIB..."]]
    template:                   # inline Domain Connect template, or template_ref (below)
      providerId: provider.example
      providerName: Provider Example
      serviceId: test
      serviceName: Test
      records:
        - {type: CNAME, host: '@', pointsTo: abc, ttl: 600}
    zone:                       # the zone before the apply
      - {name: bar.foo.com., type: A, ttl: 400, rdata: 192.0.2.9}
  expect:
    outcome: success            # success | error
    zone:                       # success only: the whole zone after the apply
      - {name: bar.foo.com., type: CNAME, ttl: 600, rdata: abc.}
```

- `outcome: error` means the apply must be rejected and the zone must not
  change. Which error it is does not matter.
- Template `pointsTo`/`target` values in the cases are taken as written. A
  value without a trailing dot is an absolute name.
- **Template:** a case gives exactly one of `template` and `template_ref`:
  - `template`: the template inline (JSON as YAML).
  - `template_ref: {providerId: ..., serviceId: ...}`: the template is the file
    `templates/<providerId>.<serviceId>.json` of this suite. The ids are written
    exactly as in the file. Load it from there (or install it in your template
    store under these ids).
- Templates of cases that test record processing only use the placeholders
  `providerId: provider.example`, `providerName: Provider Example`,
  `serviceId: test` and `serviceName: Test`. They are not real templates.
- `dns` lists TXT records as lists of character-strings. Names that are not
  listed do not exist (NXDOMAIN).

## `apply_sequence` cases

```yaml
- id: d05_seq_spfm_reapply_changed_rules
  kind: tracking
  input:
    domain: example.com
    zone: []                    # the zone before the first step
    steps:
      - template: {...}         # or template_ref
        host: ''                # same fields as an apply case input
        params: {}
        group_ids: []
        expect:                 # optional
          outcome: success
          zone: [...]           # the whole zone after the step, or
          contains: [...]       # records that must be in the zone, and/or
          spf_terms:            # owner name -> terms of the one SPF record there
            example.com.: ['include:b.example', '~all']    # null = no SPF record
```

The steps run one after the other on the same zone. A step that ends in an
error leaves the zone as it was. A step without `expect` must succeed.
Re-applying a template that is not `multiInstance` replaces the earlier
instance. A `multiInstance` template adds another instance.

## Kinds

- `tracking`: written for a provider that keeps track of which template
  instance wrote which record (ownership), as draft-05 §10 describes.
- `non-tracking`: written for a provider that keeps no such state.
- `both`: both kinds of provider must give the same outcome and final zone.

Run the cases whose kind matches your provider, plus all `both` cases.

## Other suite types

- `validate_template`: `input.template` is a template. `expect.valid: true` means it
  must be accepted, `false` that it must be rejected.
- `verify_signature`: `input.sync_pub_key_domain`, `input.dns` (as above),
  `input.qs`, `input.sig` and `input.key`. The public key is published at
  `{key}.{sync_pub_key_domain}`. `expect.valid` says whether the signature
  must verify.
- `public_key`: `input.txt_records` are the TXT records at the key name, each a
  list of character-strings. `expect.key` is the assembled key material
  (base64 without PEM armour), or `null` when the records give no usable key.

## Comparison rules

The expected zone and the actual zone are compared as unordered sets:

- Owner names, and domain names inside RDATA (CNAME, NS, MX, SRV and APEXCNAME
  targets), are compared case-insensitively in IDNA A-label form, with a
  trailing dot.
- TXT is compared by the concatenation of its character-strings, so where a
  value is split does not matter.
- An SPF record (TXT whose text is `v=spf1` or starts with `v=spf1 `) is
  compared as `v=spf1` plus the **set** of its terms. Term order is ignored.
- A and AAAA addresses are compared in canonical form. MX and SRV numbers are
  compared as integers. Other RDATA is compared after collapsing white space.
- A TTL mismatch is a **warning**, not a failure.

## Running the suite against another implementation

1. Load every `*.yaml` under this folder and dispatch on `suite_type`.
   Validate the files with `schema/compliance-suite.schema.json` if you like.
2. For `apply`: build your zone from `input.zone`, apply `input.template` with
   the inputs, and compare the outcome and the final zone by the rules above.
3. For `apply_sequence`: do the same step by step on one zone.
4. Skip cases by `kind` and by `tags` (`apexcname`, `redirect`, `spfm`,
   `signature`, `multi-instance`) as your provider requires.

The reference harness of this library is described below. It is a working
example of a runner.

## This library's harness

DomainConnectApplyZone runs this suite through its YAML harnesses
(`test/test_process_records.py`, `test/test_apply_template.py`,
`test/test_process_records_sequence.py`, `test/test_validate_template.py`,
`test/test_verify_signature.py`, `test/test_public_key.py`; shared code in
`test/compliance_utils.py`). It converts compliance records to its own zone
model, calls the library, and checks the final zone twice. First it compares
in its own model, exactly as before (TTL and SPF term order included, so a TTL
mismatch fails here). Then it compares with the compliance rules above.

**Augmentation** (`test/test_definitions/standard-strict/*.augmentation.yaml`)
holds one entry per compliance case, keyed by the case id (`<id>: {}` if
there is nothing to add). The file names its compliance file (`compliance:`)
and the library entry point (`binding: process_records | apply_template`).
An entry can hold:

| Key | Meaning |
|---|---|
| `exception` | exception class of an error outcome |
| `new_count`, `delete_count` | number of new / deleted records returned |
| `ownership` | ownership fields (`_dc2`, legacy `_dc`) of final records, matched by `name`, `type` and `rdata`. If the key is there, records are compared with these fields; if not, without |
| `extra_records` | library-model records in the final zone that are not in the compliance zone (redirect backing A/AAAA records) |
| `inputs` | library-only inputs: `provider_id`/`service_id` (load the template file under these ids instead of the `template_ref` ids, e.g. other letter case), `unique_id`, `ignore_signature`, `redirect_records`, `mode` (overrides the compliance mode) |
| `zone_records`, `records` | the library input zone / expected final records, when the plain-DNS form loses detail (e.g. a target written with a trailing dot) |
| `steps` | per-step augmentation of a sequence (same keys, plus `binding` and `zone_unchanged`) |
| `tracking`, `non-tracking` | parts that apply to one run of a `both` case only |
| `skip_legacy` | the legacy run uses the legacy override of this id |

Cases with `template_ref` are applied with `DomainConnect(providerId,
serviceId, compliance/templates)`, so the library's file lookup is tested; the
project-specific tests load the same files from there.

A `tracking` case runs with `multi_aware=True` and a `non-tracking` case with
`multi_aware=False`. A `both` case runs twice, as `test_<id>__tracking` and
`test_<id>__non_tracking`.

**Legacy** (`compliance_mode="legacy"`, issue #90): every compliance case also
runs in the `Legacy*Tests` classes. If its augmentation has
`skip_legacy: true`, the entry with the same id in
`test/test_definitions/legacy/*.override.yaml` is applied first. An override
has a `reason` and changes only the fields that differ: `input`, `expect` and
`augmentation`. These are merged per key, and `null` removes a key. A
`tracking` / `non-tracking` section applies to that run only. A sequence
override replaces `input.steps` / `augmentation.steps` as a whole.
`validate_template`, `verify_signature` and `public_key` have no legacy run,
because those library functions have no `compliance_mode`.

Meta tests (`test/test_compliance_meta.py`) check the schema, unique ids, one
augmentation per compliance case without orphans, that `skip_legacy` is
set exactly when a legacy override exists, and that every `template_ref` names
a file in `templates/` with the same ids.

## Origin

The suite was extracted once (issue #121) from this library's
`standard-strict` YAML suites, using the DomainConnectProxy `dns_transformer`
with a local configuration override. Cases that depend on a provider policy
choice (TTL policy, the provider's own understood extensions) stayed
project-specific in `test/test_definitions/standard-strict/`. So did cases
whose stored ownership metadata cannot be rebuilt as a sequence of applies.
Cases with stored ownership that could be rebuilt became `apply_sequence`
cases under their old id.
