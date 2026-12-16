# Domain Connect compliance suite

An implementation-agnostic test suite for the template-apply side of
[Domain Connect](https://www.domainconnect.org/)
([draft-ietf-dconn-domainconnect-05](https://datatracker.ietf.org/doc/draft-ietf-dconn-domainconnect/)).
A DNS provider can run it against its own implementation.

The cases are YAML. A case gives a Domain Connect template, the apply
parameters and a zone of plain DNS records. It expects either **success**,
with the zone after the apply, or **error**. The suite does not prescribe
error names or messages, how many records an implementation adds or deletes
internally, or how it stores which template wrote which record.

## Layout

| Folder | `suite_type` | What a case tests |
|---|---|---|
| `apply/` | `apply` | One template apply on a zone |
| `apply_sequence/` | `apply_sequence` | Several applies in a row on one zone |
| `validate_template/` | `validate_template` | Template syntax check: valid or invalid |
| `verify_signature/` | `verify_signature` | Signature check of the synchronous flow |
| `public_key/` | `public_key` | Assembling the public key from TXT records |
| `templates/` | | Template files referenced by cases (`template_ref`), named `<providerId>.<serviceId>.json`. A case never defines a template with the ids of one of these files |
| `schema/compliance-suite.schema.json` | | JSON schema of all suite files |

Within a folder, each file holds the cases of one topic (for example
`apply/cname_and_ns.yaml` or `validate_template/numeric_fields.yaml`). The file
`description` names the topic.

Every suite file has the top-level keys `version` (`"1.0"`), `suite_type`,
`description` and `tests`, a list of cases. Each case has an `id` that is
unique across the whole suite, and may have a `description`.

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

- `{type: APEXCNAME, rdata: target.example.net.}`: a CNAME at the apex,
  flattened by the provider. Cases with it carry the tag `apexcname`.
- `{type: REDIR301 | REDIR302, rdata: http://...}`: an HTTP redirect, with no
  TTL. Cases with it carry the tag `redirect`. A provider may add A/AAAA records
  to serve a redirect. Those records are provider policy and are not part of
  the expected zone, so remove them before comparing.

A runner that does not support a pseudo-type can skip cases by tag, or map the
pseudo-record to its own representation.

## `apply` cases

```yaml
- id: cname_delete
  description: CNAME deletes all non-NS records at the same host
  kind: both                    # tracking | non-tracking | both
  tags: [apexcname]             # optional
  input:
    domain: foo.com
    host: bar                   # optional; absent or "" = apex
    params: {IP: 192.0.2.1}     # optional variable values
    group_ids: [g1]             # optional groupId parameter
    mode: sync                  # optional: sync (default) or async
    query_string: "a=1&sig=...&key=_dck1"  # optional: the received query string, sig and key included
    dns:                        # optional: TXT answers for the public key lookup
      _dck1.example.net: [["p=1,a=RS256,d=MIIB..."]]
    template:                   # the template, inline ...
      providerId: provider.example
      providerName: Provider Example
      serviceId: test
      serviceName: Test
      records:
        - {type: CNAME, host: '@', pointsTo: abc, ttl: 600}
    # ... or instead: template_ref: {providerId: exampleservice.domainconnect.org, serviceId: template1}
    zone:                       # the zone before the apply
      - {name: bar.foo.com., type: A, ttl: 400, rdata: 192.0.2.9}
  expect:
    outcome: success
    zone:
      - {name: bar.foo.com., type: CNAME, ttl: 600, rdata: abc.}
```

- **Template.** A case gives exactly one of `template` and `template_ref`:
  - `template`: the template inline (template JSON written as YAML).
  - `template_ref: {providerId, serviceId}`: the template is the file
    `templates/<providerId>.<serviceId>.json` of this suite. The ids are
    written exactly as in the file. Install the file in your template store,
    or load it from there.
- Templates of cases that only test record processing use the placeholders
  `providerId: provider.example`, `providerName: Provider Example`,
  `serviceId: test` and `serviceName: Test`. They are not real templates.
- Template `pointsTo`/`target` values are taken as written. A value without a
  trailing dot is an absolute name.
- Template TXT `data` is TXT-DATA in presentation format (draft-05 Section
  6.2), after variable substitution: `"Hello World"` and `Hello World` are the
  same single string, `"a" "b"` is the text `ab`. `apply/txt_data.yaml` tests
  this.
- `dns` lists TXT records as lists of character-strings. Names that are not
  listed do not exist (NXDOMAIN).

## `apply_sequence` cases

```yaml
- id: d05_seq_spfm_reapply_same_rules
  kind: tracking
  input:
    domain: example.com
    zone: []                    # the zone before the first step
    templates:                  # the inline templates of the case
      - providerId: p.example
        providerName: Provider Example
        serviceId: s
        serviceName: Test
        records:
          - {type: SPFM, host: '@', spfRules: 'include:a.example'}
    steps:
      - template_ref: {providerId: p.example, serviceId: s}
        host: ''
        params: {}
      - template_ref: {providerId: p.example, serviceId: s}   # re-apply
        expect:
          outcome: success
          spf_terms:
            example.com.: ['include:a.example', '~all']
```

The steps are applied one after the other to the same zone. A step has the
same input fields as an `apply` case (`host`, `params`, `group_ids`, `mode`,
`query_string`, `dns`), except `domain` and `zone`, which are given once
for the whole sequence. Re-applying a template that is not `multiInstance` on
the same host replaces the earlier instance. A `multiInstance` template adds
another instance.

**One definition per template.** The suite does not cover templates that
change to a different version. Within a case a template (`providerId` +
`serviceId`, compared case-insensitively) has one definition, so the format
keeps the templates out of the steps:

- `input.templates` lists the case's inline templates, each id at most once
  and never the ids of a file in `templates/`.
- A step names its template with `template_ref: {providerId, serviceId}`. It is
  the template of `input.templates` with these ids, else the file
  `templates/<providerId>.<serviceId>.json` (as for an `apply` case). A step
  has no `template`.

## Expectations of `apply` and `apply_sequence`

`expect` describes the result of one apply: the apply of an `apply` case, or
one step of an `apply_sequence` case. The same rules apply to both:

| Key | Meaning |
|---|---|
| `outcome` | `success`: the apply must be accepted. `error`: the apply must be rejected. Required when `expect` is given. |
| `zone` | The **whole** zone after the apply, compared by the comparison rules below. |
| `contains` | Records that must be in the zone after the apply. Other records may be there too. |
| `spf_terms` | Owner name → the terms after `v=spf1` of the **single** SPF record at that name, compared as a set. `null` means there must be no SPF record at that name. Two or more SPF records at the name fail the check. |

- `expect` is optional. Without `expect` the apply must succeed, and nothing
  else is checked.
- **Success.** With `outcome: success`, `zone`, `contains` and `spf_terms` are
  all optional and can be combined. Each one given is checked.
- **Error.** With `outcome: error` the apply must be rejected as a whole, and
  the zone must stay exactly as it was. In a sequence, the next step starts
  from the zone before the failed step. The suite does not check which error
  is raised. `zone`, `contains` and `spf_terms` are not allowed with `error`.

## Comparison rules

The records of the actual zone and the expected records are matched as an
unordered set:

- Owner names, and domain names inside RDATA (CNAME, NS, MX, SRV and APEXCNAME
  targets), are compared case-insensitively in IDNA A-label form, with a
  trailing dot.
- TXT is compared by the concatenation of its character-strings, so where a
  value is split does not matter.
- An SPF record (TXT whose text is `v=spf1` or starts with `v=spf1 `) is
  compared as `v=spf1` plus the **set** of its terms. Term order is ignored.
- A and AAAA addresses are compared in canonical form. MX and SRV numbers are
  compared as integers. Other RDATA is compared after collapsing white space.
- **TTL:** if a record matches but its TTL differs, report a **warning**, not
  a failure. An expected record without `ttl` gets no TTL check.

`zone` passes when every expected record matches exactly one actual record and
no actual record is left over. Provider-added redirect records are removed
first. `contains` passes when every listed record matches an actual record.

## Expectations of the other suite types

- `validate_template`: `input.template` is a template. `expect.valid: true`
  means the template must be accepted. `false` means it must be rejected.
- `verify_signature`: the inputs are `sync_pub_key_domain`, `dns` (as above)
  and `query_string`, the query string as received with `sig` and `key`. The
  implementation takes `sig` and `key` out itself; the signed data is the rest
  of the query string, not reordered, decoded or re-encoded (draft-05 Section
  8.3.4). The public key is published at `{key}.{sync_pub_key_domain}`.
  `expect.valid: true` means the signature must verify. `false` means
  verification must fail.
- `public_key`: `input.txt_records` are the TXT records at the key name, each a
  list of character-strings. `expect.key` is the assembled key material
  (base64 without PEM armour), or `null` when the records give no usable key.

## Kinds

- `tracking`: written for a provider that records which template instance
  wrote which record and uses that on later applies (draft-05 Section 10).
- `non-tracking`: written for a provider that keeps no such state.
- `both`: both kinds of provider must give the same outcome and final zone.

Run all `both` cases, plus the cases whose kind matches your provider.
`validate_template`, `verify_signature` and `public_key` cases have no kind.

## Tags

| Tag | The case uses |
|---|---|
| `apexcname` | the APEXCNAME pseudo-type |
| `redirect` | REDIR301/REDIR302 pseudo-types |
| `spfm` | SPFM template records (SPF merge) |
| `signature` | signature inputs (`query_string`, `dns`) or a template with `syncPubKeyDomain` |
| `multi-instance` | a `multiInstance` template |
| `should` | behaviour the draft only RECOMMENDS or says SHOULD (for example the text of a merged SPF record); a provider may differ and still conform |
| `async` | `mode: async`; draft-05 defines only the synchronous flow, the asynchronous flow comes from DC-SPEC |

Skip the tags your provider does not support.

## Running the suite

1. Load every `*.yaml` file in the suite folders and dispatch on
   `suite_type`. You can validate the files with
   `schema/compliance-suite.schema.json`.
2. Skip cases by `kind` and `tags` as your provider requires.
3. `apply`: build your zone from `input.zone`, apply the template with the
   inputs, then check `expect` by the rules above.
4. `apply_sequence`: install the case's `input.templates`, start from
   `input.zone`, apply the steps in order on the same zone (each with the
   template its `template_ref` names), and check each step's `expect`.
5. `validate_template`, `verify_signature`, `public_key`: call your
   implementation, answering TXT lookups from `dns` / `txt_records`, and check
   `expect.valid` / `expect.key`.
