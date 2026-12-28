"""
Template checks and argument checks (split out of DomainConnectImpl.py,
issue #126): templateSpecVersion, syncBlock, syncPubKeyDomain,
syncRedirectDomain, "crit", and the checks of apply_template /
process_records arguments (mode, ttl_policy,
understood_extensions, domain and host).
"""
from domainconnectzone.exceptions import InvalidTemplate, InvalidData
from domainconnectzone.validate import is_valid_pubkey_domain, \
    is_valid_host_list, is_valid_domain_name, is_valid_record_name, \
    is_valid_record_type, _is_plain_int


# Template specification versions (draft-05 Section 6.1 "templateSpecVersion") this
# library implements.  An absent templateSpecVersion means version 1 (Section 6.1.1).
#: Supported templateSpecVersion values (JSON integers).
SUPPORTED_TEMPLATE_SPEC_VERSIONS = (1,)


# apply_template mode (issue #65, decision D1).  The library is agnostic of the
# Domain Connect flow; the caller states which flow the apply belongs to.
#   "sync":  synchronous flow (default).  Templates with syncBlock true are
#            refused; a template with syncPubKeyDomain requires a valid signature.
#   "async": asynchronous (or another) flow.  syncBlock is ignored; a signature
#            is not required, but is verified if sig or key is passed.
#: apply_template mode: synchronous flow (default).
APPLY_MODE_SYNC = 'sync'
#: apply_template mode: asynchronous (or another) flow.
APPLY_MODE_ASYNC = 'async'
#: All valid apply_template mode values.
APPLY_MODES = (APPLY_MODE_SYNC, APPLY_MODE_ASYNC)


def check_template_spec_version(template):
    """
    Reject a template whose templateSpecVersion is not supported (draft-05 Section 6.1.1).

    The value is a JSON integer (Section 6.1); an absent property means version 1.
    Strings, floats and booleans are rejected even if they look like 1.

    :raises: InvalidTemplate if templateSpecVersion is present and not supported.
    """
    if 'templateSpecVersion' not in template:
        return
    version = template['templateSpecVersion']
    if (not isinstance(version, int) or isinstance(version, bool)
            or version not in SUPPORTED_TEMPLATE_SPEC_VERSIONS):
        raise InvalidTemplate('Unsupported templateSpecVersion {!r}; supported: {}'.format(
            version, ', '.join(str(v) for v in SUPPORTED_TEMPLATE_SPEC_VERSIONS)))


def check_apply_mode(mode):
    """
    Validate an apply_template mode value and return it (issue #65, D1).

    :raises: ValueError if *mode* is not one of APPLY_MODES.
    """
    if not isinstance(mode, str) or mode not in APPLY_MODES:
        raise ValueError('Invalid mode {!r}; expected one of {}'.format(
            mode, ', '.join(repr(m) for m in APPLY_MODES)))
    return mode


def check_sync_block(template, mode):
    """
    Refuse a template with syncBlock true in the synchronous flow (draft-05 Section 6.1,
    issue #65, D1).  Only the JSON boolean true blocks; other values are left
    to template validation.

    :raises: InvalidTemplate if *mode* is "sync" and syncBlock is true.
    """
    if mode == APPLY_MODE_SYNC and template.get('syncBlock') is True:
        raise InvalidTemplate('Template has syncBlock set and must not be applied '
                              'in the synchronous flow (mode={!r})'.format(mode))


def _lowered(value):
    """value.lower() for a str; anything else unchanged (and so invalid)."""
    return value.lower() if isinstance(value, str) else value


def check_sync_pub_key_domain(template):
    """
    Check the template's syncPubKeyDomain, if present, against dc-pubkey-domain
    (draft-05 Section 3, Section 6.1, issue #80): optional leading underscore labels, then an
    IDNA2008 domain name (see validate.is_valid_pubkey_domain).  The value is
    lowercased before the check, as host and domain are at apply time (#79),
    so an uppercase U-label such as 'Bücher' is accepted (QA Q11, #130).  A
    value that is not a string is invalid too.  Used by validate_template and
    by the apply_template pre-flight unless ignore_signature is set, also in
    mode "async" without a signature (#156); both APIs.

    :raises: InvalidTemplate if syncPubKeyDomain is present and invalid.
    """
    if 'syncPubKeyDomain' in template and \
            not is_valid_pubkey_domain(_lowered(template['syncPubKeyDomain'])):
        raise InvalidTemplate('syncPubKeyDomain is not a valid dc-pubkey-domain: '
                              '{!r}'.format(template['syncPubKeyDomain']))


def check_record_types(template_records):
    """
    Check that every template record's "type" is a dc-record-type (draft-05
    Section 3, Section 6.2; QA Q14, #130): an uppercase RR type mnemonic,
    case-sensitive, so "txt" is rejected; "TYPE"<n> is allowed, "CLASS"<n>
    is not.  All records are checked, also those inactive by group
    filtering, like "crit".  Used by the apply engine (both APIs).

    :raises: InvalidTemplate if a record's type is missing or invalid.
    """
    for index, record in enumerate(template_records):
        rtype = record.get('type') if isinstance(record, dict) else None
        if not is_valid_record_type(rtype):
            raise InvalidTemplate('Template record {}: type is not a dc-record-type: '
                                  '{!r}'.format(index, rtype))


def check_sync_redirect_domain(template):
    """
    Check the template's syncRedirectDomain, if present, against dc-host-list
    (draft-05 Section 3, Section 6.1, issue #80): IDNA2008 domain names separated by a comma
    with optional spaces (SP only); no empty element.  The value is lowercased
    before the check (uppercase U-labels accepted, QA Q11, #130).  A value
    that is not a string is invalid too.  Used by validate_template; both
    APIs.

    :raises: InvalidTemplate if syncRedirectDomain is present and invalid.
    """
    if 'syncRedirectDomain' in template and \
            not is_valid_host_list(_lowered(template['syncRedirectDomain'])):
        raise InvalidTemplate('syncRedirectDomain is not a valid dc-host-list: '
                              '{!r}'.format(template['syncRedirectDomain']))


# "crit" must-understand markers (draft-05 Section 6.1.1, Section 6.2.1, issue #63, D8).
# Names understood by the library: every template property (Section 6.1) and every
# template record field (Section 6.2) defined in draft-05, including properties a
# caller handles itself (providerName, logoUrl, syncRedirectDomain, ...).  A
# caller relying on this must implement those caller-side properties, as a
# conformant DNS Provider has to anyway.  Record fields form one set for all
# record types (REDIR301/REDIR302 "target", APEXCNAME "pointsTo" included).
# Callers declare further names (e.g. "vnd.example.foo") via
# understood_extensions.
CRIT_KEY = 'crit'
UNDERSTOOD_TEMPLATE_PROPERTIES = frozenset([
    'providerId', 'providerName', 'serviceId', 'serviceName', 'version',
    'templateSpecVersion', 'logoUrl', 'description', 'variableDescription',
    'syncBlock', 'shared', 'sharedProviderName', 'sharedServiceName',
    'syncPubKeyDomain', 'syncRedirectDomain', 'multiInstance',
    'warnPhishing', 'hostRequired', 'crit', 'records',
])
UNDERSTOOD_RECORD_FIELDS = frozenset([
    'type', 'groupId', 'essential', 'host', 'name', 'pointsTo', 'ttl',
    'data', 'txtConflictMatchingMode', 'txtConflictMatchingPrefix',
    'priority', 'weight', 'port', 'protocol', 'service', 'target',
    'spfRules', 'crit',
])


def check_understood_extensions(understood_extensions):
    """
    Validate the caller-declared extension names for "crit" (issue #63, D8)
    and return them as a frozenset.

    :param understood_extensions: None (no extensions) or any iterable of str;
        names need not start with "vnd.".
    :raises: ValueError if the value is a bare str / bytes, not iterable, or
        has a non-str element.
    """
    if understood_extensions is None:
        return frozenset()
    if isinstance(understood_extensions, (str, bytes)):
        raise ValueError('understood_extensions must be an iterable of str, '
                         'not a single string: {!r}'.format(understood_extensions))
    try:
        names = list(understood_extensions)
    except TypeError:
        raise ValueError('understood_extensions must be an iterable of str: {!r}'.format(
            understood_extensions))
    for name in names:
        if not isinstance(name, str):
            raise ValueError('understood_extensions must contain only str: {!r}'.format(name))
    return frozenset(names)


def _check_crit(element, understood, where):
    """
    Check the "crit" member of one template or template record: every listed
    name that is present in *element* (whatever its value) must be in
    *understood*.  A "crit" that is not a list of strings cannot be read and
    is rejected.  An empty list and the other syntax rules are left to
    template validation (#81).

    :raises: InvalidTemplate
    """
    if CRIT_KEY not in element:
        return
    crit = element[CRIT_KEY]
    if not isinstance(crit, list) or not all(isinstance(n, str) for n in crit):
        raise InvalidTemplate('Invalid crit in {}: {!r} (must be a list of strings)'.format(
            where, crit))
    for name in crit:
        if name in element and name not in understood:
            raise InvalidTemplate('Template not applied: {} lists {!r} in crit, which is '
                                  'not understood'.format(where, name))


def check_record_crit(template_records, understood_extensions=None):
    """
    Record-level "crit" (draft-05 Section 6.2.1, issue #63, D8): checked on all
    template records, including those inactive by group filtering; a failure
    rejects the whole template.

    :param understood_extensions: frozenset (from check_understood_extensions)
        or None.
    :raises: InvalidTemplate
    """
    understood = UNDERSTOOD_RECORD_FIELDS | (understood_extensions or frozenset())
    for i, record in enumerate(template_records):
        if isinstance(record, dict):
            _check_crit(record, understood, 'record {} ({})'.format(i, record.get('type')))


def check_template_crit(template, understood_extensions=None):
    """
    Template-level and record-level "crit" (draft-05 Section 6.1.1, Section 6.2.1,
    issue #63, D8).

    :raises: InvalidTemplate
    """
    understood = UNDERSTOOD_TEMPLATE_PROPERTIES | (understood_extensions or frozenset())
    _check_crit(template, understood, 'template')
    records = template.get('records')
    if isinstance(records, list):
        check_record_crit(records, understood_extensions)


def check_domain_and_host(domain, host, strict=False):
    """
    Validates the applied domain and host (draft-05 Section 3, Section 9; #79, decisions
    Q3 c / Q14 a; both APIs).  Both are lowercased first (Q2).

    - domain must be a domain-name (validate.is_valid_domain_name: IDNA2008
      labels, at least two labels, last label not all digits, no trailing dot,
      63/253 octets in A-label form).
    - host may be None or empty; otherwise it must be a valid record name
      (validate.is_valid_record_name, no wildcard, no trailing dot).  "@" is
      accepted (as the apex) only without *strict*: under draft-05 the host
      parameter is a domain-name or empty (Section 8.3.2, #43).

    :raises: InvalidData if either value is invalid
    """
    if not isinstance(domain, str) or not is_valid_domain_name(domain.lower()):
        raise InvalidData('Invalid domain: {!r}'.format(domain))
    if host is None or host == '' or (host == '@' and not strict):
        return
    if not isinstance(host, str) or not is_valid_record_name(host):
        raise InvalidData('Invalid host: {!r}'.format(host))


def check_ttl_policy(ttl_policy):
    """
    Validate an optional TTL policy (decision D3, #72) and return it.

    A policy is None (no policy), a range ``{'min': int, 'max': int}`` (either
    key may be left out) or a raster ``{'raster': [int, ...]}`` (any order).
    Values are non-negative (non-boolean) integers.

    :raises: ValueError if the policy is invalid
    """
    if ttl_policy is None:
        return None

    def bad(why):
        return ValueError('Invalid ttl_policy {!r}: {}'.format(ttl_policy, why))

    if not isinstance(ttl_policy, dict) or not ttl_policy:
        raise bad('expected {"min": .., "max": ..} or {"raster": [..]}')
    keys = set(ttl_policy)
    if keys == {'raster'}:
        raster = ttl_policy['raster']
        if not isinstance(raster, (list, tuple)) or not raster:
            raise bad('raster must be a non-empty list')
        values = list(raster)
    elif keys <= {'min', 'max'}:
        values = list(ttl_policy.values())
    else:
        raise bad('expected only "min"/"max" or only "raster"')
    for v in values:
        if not _is_plain_int(v) or v < 0:
            raise bad('values must be non-negative integers')
    if 'min' in ttl_policy and 'max' in ttl_policy and ttl_policy['min'] > ttl_policy['max']:
        raise bad('min is greater than max')
    return ttl_policy
