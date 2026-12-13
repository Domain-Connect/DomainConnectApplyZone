import json
import os
import collections
import copy
import uuid

from domainconnectzone.sigutil import get_publickey, verify_sig, is_valid_key_label
from domainconnectzone.validate import *

try:
    raw_input = raw_input
except NameError:
    raw_input = input

"""
Zone

A delegated zone typically maps to a registered domain name (foo.com, foo.co.uk).
It is the 'domain' name in the Domain Connect calls.

Zone Records

All records have a 'type'. They also have a name, data and ttl.

The name should should be specified relative to the root zone name. So for a zone 
file in the domain foo.com, the DNS entry for www.bar.foo.com would have a name 
of 'www.bar'. A value of '' or @ in the name field maps to the domain.

The type identifies the type of record. This interface deals with A, AAAA, CNAME, NS,
TXT, MX, and SRV types. These largely map to the types supported in Domain Connect.

The contents of the data field vary by type. When a domain or host entry is allowed 
in the data field, this should be a fully qualified domain name without a trailing 
dot.

ttl is a number, and is straight forward.

Depending on the type, additional fields are required. Unless otherwise stated
all data types are strings.

A: name, data, ttl (int)
AAAA: name, data, ttl (int)
CNAME: name, data, ttl (int)
NS: name, data, ttl (int)
TXT: name, data, ttl (int)
MX: name, data, ttl(int), priority (int)
SRV: name, data, ttl(int), protocol, service, priority (int), weight (int), port (int)

Zone records passed into the interface have optional ownership metadata.
If present, this contains information about the template instance(s) that set
the record. This is useful for DNS Providers that want to remember template
state with records.

compliance_mode "standard-strict" (draft-05, decision D5, issue #87):
'_dc2' is a list of ownership entries, one per template instance that owns the
record. A legacy '_dc' dict is accepted as input and read as a one-entry list;
output uses '_dc2' only. Each entry contains:

id: A unique id identifying the specific template instance
providerId: The original service providerId of the template
serviceId: The original serviceId of the template
host: The original host used when applying the template
essential: The record was written as an essential record from the template (Always or OnApply)

An instance is identified by (id, providerId, serviceId, host). Removing an
instance removes its entry from every record; a record is deleted when its
last entry is gone.

A template record identical to an existing record (draft-05 §10.4.1.3, issue
#75) is not a conflict: the existing record is kept and shared, and the new
instance's entry is appended to its '_dc2'. A pre-existing record without
owner that becomes shared gets the sentinel entry {"preExisting": true} first.
The sentinel is not an instance; it is never removed, and when it is the only
entry left, '_dc2' is dropped and the record is unowned again.

Whenever a record's '_dc2' changes (issue #77), even with unchanged DNS data,
the record as received is returned in deleted_records and the updated record
in new_records, so the caller's stored ownership stays current.

SPF records (issue #77): each instance contributing SPFM rules has its own
entry with essential "OnApply" (the SPF record is non-essential) and
'spfTerms', the list of its terms. Terms not contributed by an instance
(pre-existing, or added by hand) are the base, stored in the sentinel's
'spfTerms'. The SPF record is recomputed from base and contributions whenever
an SPFM record is applied at its host or a contributing instance is removed.

compliance_mode "legacy": '_dc' is a single dictionary with the fields above.
The '_dc' of an SPF record written by SPFM has essential "OnApply" (#77).
"""

# These are the exceptions raised by various calls to this library

class InvalidTemplate(Exception):
    pass


class HostRequired(Exception):
    pass


class InvalidSignature(Exception):
    pass


class MissingParameter(Exception):
    pass


class InvalidData(Exception):
    pass


class InvalidGroupId(InvalidData):
    """
    compliance_mode "standard-strict" (draft-05 §10.3, issue #66): the groupId
    parameter was supplied but no template record carries a groupId that
    matches any of the given identifiers.  A subclass of InvalidData.
    """
    pass


# compliance_mode (issue #90): library-wide behaviour switch.
#   "standard-strict": follows draft-ietf-dconn-domainconnect-05.
#   "legacy":          keeps this library's pre-draft-05 behaviour wherever a
#                      draft-05 fix would change an existing outcome.
# The default is "legacy" until the next major release, then "standard-strict".
COMPLIANCE_STANDARD_STRICT = 'standard-strict'
COMPLIANCE_LEGACY = 'legacy'
COMPLIANCE_MODES = (COMPLIANCE_STANDARD_STRICT, COMPLIANCE_LEGACY)
DEFAULT_COMPLIANCE_MODE = COMPLIANCE_LEGACY


# Template specification versions (draft-05 §6.1 "templateSpecVersion") this
# library implements.  An absent templateSpecVersion means version 1 (§6.1.1).
SUPPORTED_TEMPLATE_SPEC_VERSIONS = (1,)


# apply_template mode (issue #65, decision D1).  The library is agnostic of the
# Domain Connect flow; the caller states which flow the apply belongs to.
#   "sync":  synchronous flow (default).  Templates with syncBlock true are
#            refused; a template with syncPubKeyDomain requires a valid signature.
#   "async": asynchronous (or another) flow.  syncBlock is ignored; a signature
#            is not required, but is verified if sig or key is passed.
APPLY_MODE_SYNC = 'sync'
APPLY_MODE_ASYNC = 'async'
APPLY_MODES = (APPLY_MODE_SYNC, APPLY_MODE_ASYNC)


def check_template_spec_version(template):
    """
    Reject a template whose templateSpecVersion is not supported (draft-05 §6.1.1).

    The value is a JSON integer (§6.1); an absent property means version 1.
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
    Refuse a template with syncBlock true in the synchronous flow (draft-05 §6.1,
    issue #65, D1).  Only the JSON boolean true blocks; other values are left
    to template validation.

    :raises: InvalidTemplate if *mode* is "sync" and syncBlock is true.
    """
    if mode == APPLY_MODE_SYNC and template.get('syncBlock') is True:
        raise InvalidTemplate('Template has syncBlock set and must not be applied '
                              'in the synchronous flow (mode={!r})'.format(mode))


def check_sync_pub_key_domain(template):
    """
    Check the template's syncPubKeyDomain, if present, against dc-pubkey-domain
    (draft-05 §3, §6.1, issue #80): optional leading underscore labels, then an
    IDNA2008 domain name (see validate.is_valid_pubkey_domain).  A value that is
    not a string is invalid too.  Used by validate_template and by the
    apply_template pre-flight whenever a signature is verified; both modes.

    :raises: InvalidTemplate if syncPubKeyDomain is present and invalid.
    """
    if 'syncPubKeyDomain' in template and \
            not is_valid_pubkey_domain(template['syncPubKeyDomain']):
        raise InvalidTemplate('syncPubKeyDomain is not a valid dc-pubkey-domain: '
                              '{!r}'.format(template['syncPubKeyDomain']))


def check_sync_redirect_domain(template):
    """
    Check the template's syncRedirectDomain, if present, against dc-host-list
    (draft-05 §3, §6.1, issue #80): IDNA2008 domain names separated by a comma
    with optional spaces (SP only); no empty element.  A value that is not a
    string is invalid too.  Used by validate_template; both modes.

    :raises: InvalidTemplate if syncRedirectDomain is present and invalid.
    """
    if 'syncRedirectDomain' in template and \
            not is_valid_host_list(template['syncRedirectDomain']):
        raise InvalidTemplate('syncRedirectDomain is not a valid dc-host-list: '
                              '{!r}'.format(template['syncRedirectDomain']))


# "crit" must-understand markers (draft-05 §6.1.1, §6.2.1, issue #63, D8).
# Names understood by the library: every template property (§6.1) and every
# template record field (§6.2) defined in draft-05, including properties a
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
    Record-level "crit" (draft-05 §6.2.1, issue #63, D8): checked on all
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
    Template-level and record-level "crit" (draft-05 §6.1.1, §6.2.1,
    issue #63, D8).

    :raises: InvalidTemplate
    """
    understood = UNDERSTOOD_TEMPLATE_PROPERTIES | (understood_extensions or frozenset())
    _check_crit(template, understood, 'template')
    records = template.get('records')
    if isinstance(records, list):
        check_record_crit(records, understood_extensions)


def check_compliance_mode(compliance_mode):
    """
    Validate a compliance_mode value and return it.

    :raises: ValueError if *compliance_mode* is not one of COMPLIANCE_MODES.
    """
    if not isinstance(compliance_mode, str) or compliance_mode not in COMPLIANCE_MODES:
        raise ValueError('Invalid compliance_mode {!r}; expected one of {}'.format(
            compliance_mode, ', '.join(repr(m) for m in COMPLIANCE_MODES)))
    return compliance_mode


import re as _re

#: draft-05 §3: variable-name = 1*( ALPHA / DIGIT / "-" / "_" )
_VARIABLE_NAME_RE = _re.compile(r'[A-Za-z0-9_-]+')

#: Token kinds returned by :func:`tokenize_template_string`.
TOKEN_LITERAL = 'literal'
TOKEN_VARIABLE = 'variable'


def tokenize_template_string(value, field=None):
    """
    Splits a template string field into literal text and variables
    (draft-05 §3 ``named-variable``, decision D2 in issue #69).

    The value is scanned left to right:

    - ``%%`` is a literal ``%``
    - ``%variable-name%`` is a variable, where
      ``variable-name = 1*( ALPHA / DIGIT / "-" / "_" )``
    - any other ``%`` raises InvalidTemplate

    Only template text is tokenized. Parameter values substituted for the
    variables must not be passed through this function again.

    :param value: The template field value
    :type value: str
    :param field: Name of the field, used in the error message only
    :type field: str

    :return: List of ``(kind, text)`` tuples. ``kind`` is TOKEN_LITERAL
        (``text`` is the unescaped literal text, never empty, and two literal
        tokens never follow each other) or TOKEN_VARIABLE (``text`` is the
        variable name without the ``%`` delimiters).
    :rtype: list(tuple(str, str))

    :raises: InvalidTemplate if a ``%`` is neither ``%%`` nor part of a
        ``%variable-name%``
    """
    tokens = []
    literal = []
    i = 0
    n = len(value)
    while i < n:
        j = value.find('%', i)
        if j == -1:
            literal.append(value[i:])
            break
        literal.append(value[i:j])
        if value.startswith('%%', j):
            literal.append('%')
            i = j + 2
            continue
        m = _VARIABLE_NAME_RE.match(value, j + 1)
        if m is None or not value.startswith('%', m.end()):
            raise InvalidTemplate(
                "Invalid '%' at position {} in {}: {} "
                "(use %% for a literal %, %variable-name% for a variable)".format(
                    j, field if field is not None else 'template field', value))
        text = ''.join(literal)
        if text:
            tokens.append((TOKEN_LITERAL, text))
        literal = []
        tokens.append((TOKEN_VARIABLE, m.group(0)))
        i = m.end() + 1
    text = ''.join(literal)
    if text:
        tokens.append((TOKEN_LITERAL, text))
    return tokens


def _resolve_srv_field(template_record, field, is_valid, domain, host, params):
    """
    Resolves and validates the SRV protocol or service field (#70, both
    compliance modes).  A value written literally in the template (no
    variable) that fails is_valid raises InvalidTemplate; a value that came
    from a variable is checked after substitution and raises InvalidData.

    :return: the resolved value
    """
    orig = template_record[field]
    has_variable = isinstance(orig, str) and any(
        kind == TOKEN_VARIABLE for kind, _ in tokenize_template_string(orig, field))
    if not has_variable:
        if not is_valid(orig):
            raise InvalidTemplate('Invalid SRV {} in template: {!r}'.format(field, orig))
        return orig
    value = resolve_variables(orig, domain, host, params, field)
    if not is_valid(value):
        raise InvalidData('Invalid data for SRV {}: {} (from {})'.format(field, value, orig))
    return value


def check_domain_and_host(domain, host):
    """
    Validates the applied domain and host (draft-05 §3, §9; #79, decisions
    Q3 c / Q14 a; both compliance modes).  Both are lowercased first (Q2).

    - domain must be a domain-name (validate.is_valid_domain_name: IDNA2008
      labels, at least two labels, last label not all digits, no trailing dot,
      63/253 octets in A-label form).
    - host may be None, empty or "@"; otherwise it must be a valid record name
      (validate.is_valid_record_name, no wildcard, no trailing dot).

    :raises: InvalidData if either value is invalid
    """
    if not isinstance(domain, str) or not is_valid_domain_name(domain.lower()):
        raise InvalidData('Invalid domain: {!r}'.format(domain))
    if host is None or host == '' or host == '@':
        return
    if not isinstance(host, str) or not is_valid_record_name(host):
        raise InvalidData('Invalid host: {!r}'.format(host))


def _literal_field_text(value, field):
    """
    Returns the text of a template field written literally (no variable),
    with %% unescaped; None if the field contains a variable or is not a
    string.  Raises InvalidTemplate for a stray % (tokenizer).
    """
    if not isinstance(value, str):
        return None
    tokens = tokenize_template_string(value, field)
    if any(kind == TOKEN_VARIABLE for kind, _ in tokens):
        return None
    return ''.join(text for _, text in tokens)


# Literal checks (#79): a host may hold a leftmost wildcard; a host/name
# written with a trailing "." is absolute, and pointsTo/target may end with
# one "." (draft-05 §6.2).
_LITERAL_HOST_CHECK = lambda t: is_valid_record_name(t, wildcard=True, trailing_dot=True)
_LITERAL_NAME_CHECK = lambda t: is_valid_record_name(t, trailing_dot=True)


def _check_literal_name(template_record, field, record_type, is_valid):
    """
    #79 (Q6, Q13 a): a host/name, pointsTo or target written literally in the
    template is checked before substitution; an invalid one raises
    InvalidTemplate.  Empty and "@" depend on the applied host/domain and are
    checked after substitution only (InvalidData), like fields with a variable.
    """
    text = _literal_field_text(template_record.get(field), field)
    if text is None or text == '' or text == '@':
        return
    if not is_valid(text):
        raise InvalidTemplate('Invalid {} {} in template: {!r}'.format(
            record_type, field, template_record[field]))


def resolve_variables(input_, domain, host, params, recordKey):
    """
    Handles resolution of the variables in an input string from a template.

    Output will be the value of the field for processing the template_row. This
    includes variable substitution, host/name resolution, and filling in defaults.

    Other inputs are the domain/host the template is being applied to. And
    of course the params dictionary containing the keys/values.

    Variable values in a domain connect template can be:

    %domain%
    %host%
    %fqdn% ([host.]domain)
    @ (equal to fqdn)
    key/value from the parameters

    The input is tokenized by tokenize_template_string(): %% is a literal %,
    %variable-name% is a variable and any other % raises InvalidTemplate.
    Parameter values are inserted as is; they are not scanned for variables
    or %% again.

    All variables in the template and the input are case insensitive.

    When the value is the host/name field from a template record there is some
    extra processing.  This is because the host/name in the template are considered
    relative to the domain/host the template is being applied to.

    For example, a domain of foo.com and host of bar with a template host/name of xyz
    will convert relative to the domain as xyz.bar.

    In other words, the output of this will 'normalize" the host relative to the root zone.

    When the value is the pointsTo/target a null or empty value will resolve to the fqdn.

    :param input_: Input string from a template
    :type input_: str
    :param domain: Domain/host the template is being applied to
    :type domain: str
    :param host: Host of the template record
    :type host: str
    :param params: Dictionary containing key/values
    :type params: dict(str, str)
    :param recordKey: Key of the field being processed (e.g. 'name', 'host', etc.)
    :type recordKey: str

    :return: The value of the field after variable substitution and host/name resolution
    :rtype: str

    :raises: InvalidTemplate if a % in the input string is neither %% nor part of a %variable-name%
    :raises: MissingParameter if a required parameter is missing
    """

    # Substitute the variables token by token. Parameter values are inserted
    # as is and never scanned again (draft-05 §9.2.2, issues #68, #69).
    resolved = []
    for kind, text in tokenize_template_string(input_, recordKey):
        if kind == TOKEN_LITERAL:
            resolved.append(text)
            continue

        # Calculate the value
        name = text
        value = None
        if name == 'fqdn':
            if host:
                value = host + '.' + domain
            else:
                value = domain
        elif name == 'domain':
            value = domain
        elif name == 'host':
            value = host
        elif name in params:
            value = params[name]

        if value is None:
            raise MissingParameter("No value for parameter '" + name + "'")

        resolved.append(value)
    input_ = ''.join(resolved)

    # Empty or @ has special meaning for some fields. This processing shall take place after the variables are processed.
    if not input_ or input_ == '' or input_ == '@':

        # In the name/host field, @ in the template is a shortcut to being relative to
        # the host/domain (it is a shortcut for "%fqdn%."). We can return the result
        # in bind format for the full domain name.
        if recordKey in ['name', 'host']:
            if host:
                return host # Same as "host.example.com."
            else:
                return '@'  # Bind format for "example.com."

        # For a pointsTo or target they are never relative; so we fill in the values
        elif recordKey in ['target', 'pointsTo'] and input_ == '@':
            if host:
                return host + '.' + domain
            else:
                return domain



    # If we are processing the name/host field from the template, modify the
    # path to be relative to the host being applied, unless it was fully qualified (ends with a .)
    if recordKey in ['name', 'host']:
        # Detect and temporarily remove a wildcard prefix so the remainder can
        # be resolved against the applied host using the normal rules.
        # A wildcard is only valid as the leftmost label ('*' or '*.something').
        # '*.@' and '*.@' are syntactically forbidden — '@' is not a valid DNS label.
        wildcard_prefix = ''
        remainder = input_
        if input_ == '*':
            wildcard_prefix = '*'
            remainder = ''
        elif input_.startswith('*.'):
            remainder = input_[2:]
            if remainder == '@' or remainder == '':
                raise InvalidData('Invalid wildcard host: ' + input_)
            wildcard_prefix = '*.'

        if wildcard_prefix:
            if not remainder.endswith('.'):
                if host:
                    remainder = remainder + '.' + host if remainder else host
            elif remainder == domain + '.':
                remainder = '@'
            elif remainder.endswith('.' + domain + '.'):
                remainder = remainder[0:len(remainder) - len('.' + domain + '.')]
            # Re-attach the wildcard prefix.  '@' doesn't make sense under a
            # wildcard so keep the host label instead.
            if not remainder or remainder == '@':
                input_ = wildcard_prefix.rstrip('.') if not host else '*.' + host
            else:
                input_ = '*.' + remainder
        else:
            if not input_.endswith('.'):
                if host:
                    input_ = input_ + '.' + host
            elif input_ == domain + '.':
                input_ = '@'
            elif input_.endswith('.' + domain + '.'):
                input_ = input_[0:len(input_) - len('.' + domain + '.')]

    return input_

#: draft-05 §3 dc-ttl-value / dc-uint16-value, as decided in #72 (Q3): ASCII
#: digits only, no leading zero (a single "0" is valid).
_NUMBER_RE = _re.compile(r'(?:0|[1-9][0-9]*)\Z')

#: Largest value of a uint16 field (priority, weight, port; draft-05 §6.2).
UINT16_MAX = 65535

#: Largest TTL (RFC 2181 §8); a larger valid TTL is clamped to it (#72, Q6).
TTL_MAX = 2147483647

#: TTL of an SPFM record without "ttl" (used for a newly created SPF record).
SPFM_DEFAULT_TTL = 6000


def _is_plain_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def resolve_numeric_field(value, field, domain, host, params, maximum=None):
    """
    Resolve a numeric template field (ttl, priority, weight, port) and return
    it as an int (draft-05 §3/§6.2, #72; both compliance modes).

    The template value is a JSON integer (not a boolean), a string of digits,
    or a string that is exactly one ``%variable%``.  A variable's value is a
    string or a (non-boolean) integer.  After substitution the value must be
    ASCII digits without a leading zero (a single ``0`` is valid).

    :param maximum: If given, a larger value raises InvalidData.
    :raises: InvalidData if the value is invalid or above *maximum*
    :raises: InvalidTemplate if a % in the template value is not valid syntax
    :raises: MissingParameter if the variable has no value
    """
    if _is_plain_int(value):
        text = str(value)
    elif isinstance(value, str):
        if '%' in value:
            tokens = tokenize_template_string(value, field)
            if len(tokens) != 1 or tokens[0][0] != TOKEN_VARIABLE:
                raise InvalidData('Invalid {} value (must be an integer or a single '
                                  '%variable%): {!r}'.format(field, value))
            name = tokens[0][1]
            param = params.get(name) if name not in ('fqdn', 'domain', 'host') else None
            if _is_plain_int(param):
                text = str(param)
            elif param is not None and not isinstance(param, str):
                raise InvalidData('Invalid {} value from {}: {!r}'.format(field, value, param))
            else:
                text = resolve_variables(value, domain, host, params, field)
        else:
            text = value
    else:
        raise InvalidData('Invalid {} value (must be an integer or a single '
                          '%variable%): {!r}'.format(field, value))

    if not _NUMBER_RE.match(text):
        raise InvalidData('Invalid {} value {!r} (from {!r}): must be digits without '
                          'a leading zero'.format(field, text, value))
    number = int(text)
    if maximum is not None and number > maximum:
        raise InvalidData('Invalid {} value {} (from {!r}): must not be greater than '
                          '{}'.format(field, number, value, maximum))
    return number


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


def apply_ttl_policy(ttl, ttl_policy):
    """
    Move a valid TTL to the nearest value allowed by *ttl_policy* (§6.2 "best
    effort", D3, #72).  A range clamps to min/max; a raster takes the nearest
    value, the lower one on a tie.  Without a policy the TTL is returned as is.
    """
    if not ttl_policy:
        return ttl
    if 'raster' in ttl_policy:
        return min(sorted(ttl_policy['raster']), key=lambda v: abs(v - ttl))
    if 'min' in ttl_policy and ttl < ttl_policy['min']:
        return ttl_policy['min']
    if 'max' in ttl_policy and ttl > ttl_policy['max']:
        return ttl_policy['max']
    return ttl


# ---------------------------------------------------------------------------
# Owner names and CNAME exclusivity (issue #73, draft-05 §10.4, RFC 2181
# §10.1).  Conflict rules compare DNS owner names: for SRV the owner name is
# _service._proto[.name] (the zone format keeps service and protocol apart
# from 'name').  All owner-name comparisons go through _name_key, so that a
# normalised key (e.g. IDN U-label vs A-label, #79) is plugged in in one place.
# ---------------------------------------------------------------------------

# Types that may share an owner name with a CNAME (RFC 2181 §10.1, RFC 4035
# §2.5): DNSSEC signatures (RRSIG), NSEC and KEY.  Exempt in both directions
# (#73, decision Q7).
CNAME_COEXIST_TYPES = frozenset(['RRSIG', 'NSEC', 'KEY'])


def _name_key(name):
    """Comparison key of a zone-relative DNS name: validate.domain_name_key
    (#79, D6: lowercased, U-labels as A-labels)."""
    return domain_name_key(str(name))


def _srv_owner_prefix(record):
    """'_service._proto' of an SRV record, or None if a field is missing."""
    service = record.get('service')
    protocol = record.get('protocol')
    if not service or not protocol:
        return None
    return '_{}._{}'.format(str(service).lstrip('_'), str(protocol).lstrip('_'))


def _owner_name(record):
    """Comparison key of the DNS owner name of a zone or new record.

    The record's 'name' relative to the zone ('@' for the apex); for an SRV
    record with service and protocol, _service._proto[.name].
    """
    name = str(record.get('name', ''))
    if str(record.get('type', '')).upper() == 'SRV':
        prefix = _srv_owner_prefix(record)
        if prefix is not None:
            name = prefix if name == '@' else prefix + '.' + name
    return _name_key(name)


def _is_at_or_below(owner, ancestor):
    """True if owner name key *owner* is *ancestor* or a name below it."""
    return owner == ancestor or owner.endswith('.' + ancestor)


def _delete_cname_conflicts(new_record, zone_records):
    """Flag the zone records that conflict with *new_record* as a CNAME.

    draft-05 §10.4 (#73, both modes): a CNAME conflicts with every other
    record at the same owner name, and every record conflicts with an
    existing CNAME at its owner name.  RRSIG, NSEC and KEY coexist with a
    CNAME (Q7).  APEXCNAME and REDIR301/REDIR302 keep their own rules (Q3).
    """
    record_type = new_record['type'].upper()
    if (record_type in ('APEXCNAME', 'REDIR301', 'REDIR302') or
            record_type in CNAME_COEXIST_TYPES):
        return
    owner = _owner_name(new_record)
    for zone_record in zone_records:
        zone_record_type = zone_record['type'].upper()
        if ('_replace' in zone_record or
                zone_record_type in CNAME_COEXIST_TYPES or
                (record_type != 'CNAME' and zone_record_type != 'CNAME')):
            continue
        if _owner_name(zone_record) == owner:
            zone_record['_delete'] = 1


def process_txt_record(template_record, zone_records):
    """
    Will process a txt record from a template.

    This results in marking zone_records for deletion, and returning
    the new record.

    A TXT record in the template will delete any CNAME in the zone of the same
    host value.

    It will delete TXT records in the zone according to the txtConflict
    settings.

    :param template_record: The record from the template to process.
    :type template_record: dict
        - keys: 'type', 'host', 'data', 'txtConflictMatchingMode', 'txtConflictMatchingPrefix'

    :param zone_records: A list of all records in the current zone.
    :type zone_records: list
        - elements: dict
        - keys: 'type', 'name', 'data', '_delete' (optional), 'ttl' (optional)

    :return: The processed or new TXT record
    :rtype: dict

    :raises: Exception if either template_record or zone_records is not a valid dictionary
    """


    new_record = {'type': 'TXT',
                  'name': template_record['host'],
                  'data': template_record['data'],
                  'ttl': int(template_record['ttl'])}

    # Handle any conflicting deletes
    for zone_record in zone_records:
        zone_record_type = zone_record['type'].upper()

        # We conflict against TXT or CNAME with the same host

        if (zone_record_type not in ['TXT', 'CNAME'] or
            _name_key(zone_record['name']) != _name_key(template_record['host']) or
            '_replace' in zone_record):
            continue

        # Delete the CNAME
        if zone_record_type == 'CNAME':
            zone_record['_delete'] = 1

        # Delete the TXT according to the matching rules
        elif zone_record_type == 'TXT':
            if 'txtConflictMatchingMode' in template_record:
                matching_mode = template_record['txtConflictMatchingMode']
            else:
                matching_mode = 'None'

            if matching_mode == 'All':
                zone_record['_delete'] = 1
            elif (matching_mode == 'Prefix' and
                  zone_record['data'].startswith(
                    template_record['txtConflictMatchingPrefix'])):
                zone_record['_delete'] = 1

    return new_record

def process_redir_record(template_record, zone_records):
    """
    Will process a REDIR301/REDIR302 record from a template.

    This results in marking zone_records for deletion, and returning
    the new record.

    A REDIR301/REDIR302 record in the template will delete any CNAME in the zone of the same
    host value.

    :param template_record: The record from the template to process.
    :type template_record: dict
        - keys: 'type', 'host', 'target'

    :param zone_records: A list of all records in the current zone.
    :type zone_records: list
        - elements: dict
        - keys: 'type', 'name', 'data', '_delete' (optional), 'ttl' (optional)

    :return: The new REDIR301/REDIR302 record.
    :rtype: dict
        - keys: 'type', 'name', 'data'

    :raises: KeyError if a required key is missing from the provided template_record.
             IndexError if zone_records is empty or indexing goes out of bounds.
    """

    new_record = {'type': template_record['type'],
                  'name': template_record['host'],
                  'data': template_record['target']}

    # Handle any conflicting deletes
    for zone_record in zone_records:
        zone_record_type = zone_record['type'].upper()

        # We conflict against REDIR301/302 or CNAME with the same host

        if (zone_record_type not in ['CNAME', 'REDIR301', 'REDIR302'] or
            _name_key(zone_record['name']) != _name_key(template_record['host']) or
            '_replace' in zone_record):
            continue

        zone_record['_delete'] = 1

    return new_record


# ---------------------------------------------------------------------------
# SPF term parser and term-level merge (issue #78, draft-05 §6.2, RFC 7208).
#
# These helpers know nothing about zone records, so they can be reused to
# recompute a merged SPF record from per-instance rule terms (#77).
#
# Syntax check (decision Q2 in #78, the "lighter" check): a term is a known
# mechanism or modifier name with a non-empty argument where one is needed,
# and every domain-spec / modifier value is a valid RFC 7208 §7.1
# macro-string.  IP addresses, CIDR lengths and domain-end are not checked.
# ---------------------------------------------------------------------------

SPF_VERSION = 'v=spf1'

SpfTerm = collections.namedtuple('SpfTerm', ['qualifier', 'name', 'sep', 'value'])

_SPF_MECHANISMS = ('all', 'include', 'a', 'mx', 'ptr', 'ip4', 'ip6', 'exists')
_SPF_MACRO_LETTERS = 'slodiphv'
_SPF_EXP_MACRO_LETTERS = 'slodiphvcrt'     # c, r, t only in exp= (RFC 7208 §7.2)
_SPF_TERM_RE = _re.compile(r'([+\-~?]?)([A-Za-z][A-Za-z0-9\-_.]*)(.*)\Z', _re.S)
_SPF_MACRO_EXPAND_RE = _re.compile(r'%\{([A-Za-z])[0-9]*[rR]?[.\-+,/_=]*\}|%[%_\-]')
_SPF_MACRO_SPLIT_RE = _re.compile(r'(%\{[^}]*\})')


def _spf_invalid(term, why):
    return InvalidData('Invalid SPF term {!r}: {}'.format(term, why))


def _check_spf_macro_string(term, value, letters):
    """Check *value* is a non-empty RFC 7208 §7.1 macro-string."""
    if not value:
        raise _spf_invalid(term, 'empty argument')
    i = 0
    while i < len(value):
        c = value[i]
        if c == '%':
            m = _SPF_MACRO_EXPAND_RE.match(value, i)
            if not m:
                raise _spf_invalid(term, 'invalid macro')
            if m.group(1) is not None and m.group(1).lower() not in letters:
                raise _spf_invalid(term, 'invalid macro letter {!r}'.format(m.group(1)))
            i = m.end()
        elif '\x21' <= c <= '\x7e':
            i += 1
        else:
            raise _spf_invalid(term, 'invalid character {!r}'.format(c))


def _check_spf_visible(term, value):
    """Check *value* is non-empty visible ASCII (no further checks, decision Q2)."""
    if not value:
        raise _spf_invalid(term, 'empty argument')
    if any(not '\x21' <= c <= '\x7e' for c in value):
        raise _spf_invalid(term, 'invalid character')


def _split_spf_cidr(value):
    """Split "domain-spec/cidr" at the first "/" outside a %{...} macro."""
    depth = False
    for i, c in enumerate(value):
        if c == '{' and i > 0 and value[i - 1] == '%':
            depth = True
        elif c == '}':
            depth = False
        elif c == '/' and not depth:
            return value[:i], value[i:]
    return value, ''


def is_spf_record(data):
    """
    Return True if TXT *data* is an SPF record: exactly "v=spf1" or starting
    with "v=spf1 ", compared case-insensitively (RFC 7208 §4.5).
    """
    if not isinstance(data, str):
        return False
    head = data[:len(SPF_VERSION) + 1].lower()
    return head == SPF_VERSION or head == SPF_VERSION + ' '


def parse_spf_term(term):
    """
    Validate a single SPF term and return its parts.

    :param term: one whitespace-free term, e.g. "-include:_spf.example.net",
        "a/24", "exp=explain.%{d}" (macros already unescaped, i.e. "%{i}",
        not "%%{i}").
    :return: SpfTerm(qualifier, name, sep, value): *qualifier* is "" or one of
        "+-~?" (mechanisms only), *name* is the mechanism or modifier name
        lower-cased, *sep* is "" (no argument), ":" or "/" for mechanisms and
        "=" for modifiers, *value* is the argument text as written.
    :raises: InvalidData if the term is not valid syntax, or is a version
        modifier ("v=...").
    """
    if not isinstance(term, str):
        raise _spf_invalid(term, 'not a string')
    m = _SPF_TERM_RE.match(term)
    if not m:
        raise _spf_invalid(term, 'not a mechanism or modifier')
    qualifier, name, rest = m.group(1), m.group(2).lower(), m.group(3)
    sep, value = rest[:1], rest[1:]

    if sep == '=':
        # modifier: redirect=, exp= or unknown-modifier (name "=" macro-string)
        if qualifier:
            raise _spf_invalid(term, 'a modifier takes no qualifier')
        if name == 'v':
            raise _spf_invalid(term, 'the version is not a term')
        _check_spf_macro_string(term, value,
                                _SPF_EXP_MACRO_LETTERS if name == 'exp' else _SPF_MACRO_LETTERS)
        return SpfTerm(qualifier, name, sep, value)

    if name not in _SPF_MECHANISMS:
        raise _spf_invalid(term, 'unknown mechanism')

    if name == 'all':
        if rest:
            raise _spf_invalid(term, '"all" takes no argument')
    elif name in ('include', 'exists'):
        if sep != ':':
            raise _spf_invalid(term, 'domain-spec required')
        _check_spf_macro_string(term, value, _SPF_MACRO_LETTERS)
    elif name in ('ip4', 'ip6'):
        if sep != ':':
            raise _spf_invalid(term, 'address required')
        _check_spf_visible(term, value)
    elif name == 'ptr':
        if sep == ':':
            _check_spf_macro_string(term, value, _SPF_MACRO_LETTERS)
        elif rest:
            raise _spf_invalid(term, 'invalid argument')
    else:  # a, mx: [":" domain-spec] [dual-cidr-length]
        if sep == ':':
            domain, cidr = _split_spf_cidr(value)
            _check_spf_macro_string(term, domain, _SPF_MACRO_LETTERS)
        elif sep == '/':
            cidr = rest
        elif rest:
            raise _spf_invalid(term, 'invalid argument')
        else:
            cidr = ''
        if cidr:
            _check_spf_visible(term, cidr[1:])
    return SpfTerm(qualifier, name, sep, value)


def _spf_lower_outside_macros(value):
    return ''.join(part if part.startswith('%{') else part.lower()
                   for part in _SPF_MACRO_SPLIT_RE.split(value))


def spf_term_key(term):
    """
    Return the comparison key of a (valid) SPF term for de-duplication
    (decision Q5 in #78): names case-insensitive, "+" equal to no qualifier,
    domain text case-insensitive outside macros (macro letters keep their
    case, an upper-case letter means URL-encoding).  Values of unknown
    modifiers are compared as written.

    :raises: InvalidData if *term* is not valid syntax.
    """
    t = parse_spf_term(term)
    qualifier = '' if t.qualifier == '+' else t.qualifier
    if t.sep == '=' and t.name not in ('redirect', 'exp'):
        value = t.value
    else:
        value = _spf_lower_outside_macros(t.value)
    return (qualifier, t.name, t.sep, value)


def parse_spf_rules(rules):
    """
    Parse and validate the spfRules of an SPFM template record (after variable
    substitution).

    :param rules: whitespace-separated terms.
    :return: list of term strings, in the given order.
    :raises: InvalidData if *rules* has no term, or a term is invalid, is the
        version, an "all" mechanism or a "redirect=" modifier.
    """
    if not isinstance(rules, str):
        raise InvalidData('Invalid spfRules {!r}'.format(rules))
    terms = rules.split()
    if not terms:
        # decision Q10 in #78: an SPFM record must contribute at least one term
        raise InvalidData('Empty spfRules')
    for term in terms:
        t = parse_spf_term(term)
        if t.name == 'all' and t.sep != '=':
            raise _spf_invalid(term, 'spfRules must not contain an "all" term')
        if t.name == 'redirect' and t.sep == '=':
            raise _spf_invalid(term, 'spfRules must not contain "redirect="')
    return terms


def parse_spf_record(data):
    """
    Parse the TXT data of an existing SPF record.

    :param data: TXT data for which is_spf_record() is True.
    :return: list of term strings without the version, in record order.
    :raises: InvalidData if *data* is not an SPF record or a term is invalid.
    """
    if not is_spf_record(data):
        raise InvalidData('Not an SPF record: {!r}'.format(data))
    terms = data.split()[1:]
    for term in terms:
        parse_spf_term(term)
    return terms


def _spf_is_modifier(term, name):
    t = parse_spf_term(term)
    return t.sep == '=' and t.name == name


def _spf_legacy_term_key(term):
    """Comparison key in legacy mode: spf_term_key, or the exact text if the term does not parse."""
    try:
        return spf_term_key(term)
    except InvalidData:
        return ('', None, None, term)


# Qualifier order for the least-restrictive rule (draft-05 SPFM section,
# decision Q14 in #78): pass ("+" or none) < neutral < softfail < fail.
_SPF_QUALIFIER_RANK = {'': 0, '+': 0, '?': 1, '~': 2, '-': 3}


def _spf_rule_key(key):
    """
    The "same rule" key (term key without the qualifier) of a mechanism other
    than "all", or None for modifiers, "all" and terms that do not parse.
    """
    qualifier, name, sep, value = key
    if name is None or sep == '=' or name == 'all':
        return None
    return (name, sep, value)


def merge_spf_terms(existing_terms, new_terms, strict=True):
    """
    Merge *new_terms* into *existing_terms* on term level (decisions Q6, Q11 in #78).

    The result is the new terms not already present (by spf_term_key, in their
    given order, repeated ones once) followed by the existing terms in their
    original order and text.  The result is deterministic; if nothing is added
    or changed it is equal to *existing_terms*.  The inputs are not modified.

    Least-restrictive rule (draft-05 SPFM section, decision Q14 in #78): a
    mechanism other than "all" that is the same rule apart from its qualifier
    is kept once, with the least restrictive qualifier ("+"/none, "?", "~",
    "-" in that order).  An existing rule keeps its position and a winning new
    term replaces only its text; a rule found only among the new terms sits at
    its first occurrence.  On a tie the earlier term stays.  Duplicates inside
    *existing_terms* are compared and replaced at their first occurrence only.

    :param strict: True (standard-strict): every term must be valid syntax and
        the mergeability checks below apply.  False (legacy): no checks; terms
        that do not parse are compared as exact strings.

    :raises: InvalidData (strict only) if a term is invalid, the existing terms
        cannot be merged (contain "redirect=" or more than one "exp="), or the
        merged terms would contain two different "exp=" modifiers.
    """
    existing_terms = list(existing_terms)
    key_of = spf_term_key if strict else _spf_legacy_term_key
    if strict:
        if any(_spf_is_modifier(t, 'redirect') for t in existing_terms):
            raise InvalidData('SPF record with "redirect=" cannot be merged')
        if sum(1 for t in existing_terms if _spf_is_modifier(t, 'exp')) > 1:
            raise InvalidData('SPF record with more than one "exp=" cannot be merged')

    existing_terms = list(existing_terms)
    keys = set(key_of(t) for t in existing_terms)
    # Same rule apart from the qualifier (Q14): where it sits, as
    # (list, index); the first occurrence in the existing terms counts.
    rules = {}
    for i, term in enumerate(existing_terms):
        rule = _spf_rule_key(key_of(term))
        if rule is not None and rule not in rules:
            rules[rule] = (existing_terms, i)
    added = []
    for term in new_terms:
        key = key_of(term)
        rule = _spf_rule_key(key)
        if rule is not None and rule in rules:
            # Least restrictive qualifier wins; on a tie the earlier term stays.
            where, i = rules[rule]
            if (_SPF_QUALIFIER_RANK[key[0]] <
                    _SPF_QUALIFIER_RANK[key_of(where[i])[0]]):
                where[i] = term
            continue
        if key not in keys:
            keys.add(key)
            if rule is not None:
                rules[rule] = (added, len(added))
            added.append(term)
    merged = added + existing_terms

    if strict and len(set(spf_term_key(t) for t in merged
                          if _spf_is_modifier(t, 'exp'))) > 1:
        raise InvalidData('Merged SPF record would contain two different "exp=" modifiers')
    return merged


def build_spf_record(terms):
    """Return the TXT data "v=spf1 <terms...>" joined by single spaces."""
    return ' '.join([SPF_VERSION] + list(terms))


def process_spfm_record(template_record, zone_records, strict=False):
    """
    Will process an spfm record from a template.

    This will result in marking an old SPF record for deletion, and returning
    a new SPF record.

    An spfm record in the template will merge the data in with existing spf TXT
    records, or will create a new spf TXT record.

    An existing SPF record is a TXT record at the host whose data is exactly
    "v=spf1" or starts with "v=spf1 ", compared case-insensitively (both modes).

    standard-strict (draft-05 §6.2, §9.4, issue #78): spfRules are validated as
    RFC 7208 terms (parse_spf_rules) and merged on term level
    (merge_spf_terms); the merged record is rebuilt with build_spf_record.
    InvalidData is raised for invalid spfRules and for an existing SPF record
    that cannot be merged (invalid term, "redirect=", more than one "exp=",
    more than one SPF record at the host).

    legacy: the same term-level merge and rebuild (decision Q11 in #78), but
    no validation and no "unmergeable" checks; terms that do not parse are
    compared as exact strings, and the first SPF record at the host is used.

    :param template_record: The record from the template to process.
    :type template_record: dict
        - keys: 'host', 'spfRules' (required), '_delete' (optional)

    :param zone_records: A list of all records in the current zone.
    :type zone_records: list
        - elements: dict
        - keys: 'type', 'name', 'data', '_delete' (optional), 'ttl' (optional)

    :param strict: True for compliance_mode "standard-strict".  If the rules
        are already in the existing SPF record, that record's content is
        returned unchanged (instead of None), so process_records keeps it as an
        identical record and, multi-aware, records the new owner on it (#75).
    :type strict: bool

    An SPF record flagged '_replace' (re-apply of the instance that wrote it,
    #76, both modes) is the existing record: the rules are merged into its
    data and a record is always returned, even if the data is unchanged; the
    '_replace' record itself is deleted by process_records.

    :return: The new SPF record if one was processed, otherwise None.
        - type: dict or None
        - keys: 'type', 'name', 'data', 'ttl' (if provided in the template_record)

    :raises: KeyError if a required key is missing from the provided template_record.
             InvalidData (standard-strict) as described above.
    """

    host = template_record['host']
    rules = template_record['spfRules']

    spf_records = [zone_record for zone_record in zone_records
                   if zone_record['type'].upper() == 'TXT' and
                   _name_key(zone_record['name']) == _name_key(host) and
                   is_spf_record(zone_record['data'])]

    if strict:
        rule_terms = parse_spf_rules(rules)
        if len(spf_records) > 1:
            raise InvalidData('More than one SPF record at {!r} cannot be merged'.format(host))

        if not spf_records:
            # No SPF record yet: create one using the template TTL
            return {'type': 'TXT',
                    'name': host,
                    'data': build_spf_record(merge_spf_terms([], rule_terms) + ['~all']),
                    'ttl': int(template_record.get('ttl', 6000))}

        zone_record = spf_records[0]
        existing_terms = parse_spf_record(zone_record['data'])
        merged = merge_spf_terms(existing_terms, rule_terms)
        if merged == existing_terms:
            # Every rule is already present: the SPF record stays as it is; it
            # is returned so that it is handled as an identical record (#75).
            # A '_replace' record (#76) is deleted anyway and is replaced by
            # this record.
            return {'type': 'TXT',
                    'name': host,
                    'data': zone_record['data'],
                    'ttl': int(zone_record.get('ttl', 6000))}

        if '_replace' not in zone_record:
            zone_record['_delete'] = 1
        # Keep the existing record's TTL
        return {'type': 'TXT',
                'name': host,
                'data': build_spf_record(merged),
                'ttl': int(zone_record.get('ttl', 6000))}

    # legacy: no validation, same term-level merge (decision Q11 in #78)
    rule_terms = rules.split()
    if not spf_records:
        # If we didn't have an spf record, create one using the template TTL
        return {'type': 'TXT',
                'name': host,
                'data': build_spf_record(
                    merge_spf_terms([], rule_terms, strict=False) + ['~all']),
                'ttl': int(template_record.get('ttl', 6000))}

    zone_record = spf_records[0]
    existing_terms = zone_record['data'].split()[1:]
    merged = merge_spf_terms(existing_terms, rule_terms, strict=False)
    if merged == existing_terms and '_replace' not in zone_record:
        # Every rule is already present
        return None

    # We will delete the old record for spf (a '_replace' record, #76, is
    # deleted anyway and is replaced by the returned record)
    if '_replace' not in zone_record:
        zone_record['_delete'] = 1
    # Store the new record, keeping the existing record's TTL
    return {'type': 'TXT',
            'name': host,
            'data': build_spf_record(merged),
            'ttl': int(zone_record.get('ttl', 6000))}


def process_srv_record(template_record, zone_records):
    """
    Will process an srv record from a template.

    This results in marking zone_records for deletion, and returning the new record

    An srv record in the template will delete all existing srv records with
    the same DNS owner name (_service._proto[.name], #73 decision Q9, both
    modes).  An existing SRV record without service or protocol is matched on
    'name' alone.  An existing CNAME at the owner name is deleted by
    _delete_cname_conflicts.

    :param template_record: The record from the template to process.
    :type template_record: dict
        - keys: 'name', 'target', 'ttl', 'protocol', 'service', 'priority', 'weight', 'port'

    :param zone_records: A list of all records in the current zone.
    :type zone_records: list
        - elements: dict
        - keys: 'type', 'name', 'data', '_delete' (optional), 'ttl' (optional)

    :return: The processed or new SRV record
    :rtype: dict

    :raises: Exception if either template_record or zone_records is not a valid dictionary
    """


    new_record = {'type': 'SRV',
                  'name': template_record['name'],
                  'data': template_record['target'],
                  'ttl': int(template_record['ttl']),
                  'protocol': template_record['protocol']
                  if template_record['protocol'][0] != '_'
                  else template_record['protocol'][1:],
                  'service': template_record['service'],
                  'priority': int(template_record['priority']),
                  'weight': int(template_record['weight']),
                  'port': int(template_record['port'])}

    owner = _owner_name(new_record)
    for zone_record in zone_records:
        if (zone_record['type'].upper() != 'SRV' or
                '_replace' in zone_record):
            continue
        if _srv_owner_prefix(zone_record) is None:
            same = (_name_key(zone_record['name']) ==
                    _name_key(new_record['name']))
        else:
            same = _owner_name(zone_record) == owner
        if same:
            zone_record['_delete'] = 1

    return new_record


def process_ns(template_record, zone_records):
    """
        Will process a NS template record. The host is always set for an NS record
        (it will not be @)

        This will delete any record conflicting with the name of the host.

        :param template_record: The record from the template to process.
        :type template_record: dict
            - keys: 'type', 'host', 'pointsTo', 'ttl'

        :param zone_records: A list of all records in the current zone.
        :type zone_records: list
            - elements: dict
            - keys: 'type', 'name', 'data', '_delete' (optional), 'ttl' (optional)

        :return: The processed or new NS record
        :rtype: dict

        :raises: Exception if either template_record or zone_records is not a valid dictionary
    """
    
    # Add the new record
    new_record = {'type': template_record['type'].upper(),
                  'name': template_record['host'],
                  'data': template_record['pointsTo'],
                  'ttl': int(template_record['ttl'])}

    # Delete any record in the zone that conflicts with this new record.
    #
    # If the new record is at bar, delete bar, foo.bar, www.foo.bar, but not
    # xbar.  Owner names: an SRV _sip._tcp is below an NS at _tcp (#73, Q2b).
    template_record_name = _name_key(template_record['host'])

    for zone_record in zone_records:
        if (_is_at_or_below(_owner_name(zone_record), template_record_name) and
                '_replace' not in zone_record):
            zone_record['_delete'] = 1

    return new_record


def process_custom_record(template_record, zone_records):
    """
    Will process a custom (non-core) DNS record type from a template.

    Custom record types are any IANA-registered RR type names or TYPE<N>
    designations (per RFC 3597) that are not one of the named core types
    (A, AAAA, CNAME, MX, TXT, SRV, SPFM, NS).

    The record data is carried in the 'data' field in canonical presentation
    format.  An empty value or "@" in 'data' resolves to the applied fqdn
    ([host.]domain).

    No other existing zone records are deleted (the new record is simply
    added), except an existing CNAME at the same owner name, which
    process_records deletes with _delete_cname_conflicts (#73).

    :param template_record: The record from the template to process.
    :type template_record: dict
        - keys: 'type', 'host', 'data', 'ttl'

    :param zone_records: A list of all records in the current zone.
    :type zone_records: list
        - elements: dict
        - keys: 'type', 'name', 'data', '_delete' (optional), 'ttl' (optional)

    :return: The new custom record.
    :rtype: dict
    """
    record_type = template_record['type'].upper()

    return {'type': record_type,
            'name': template_record['host'],
            'data': template_record['data'],
            'ttl': int(template_record['ttl'])}


_delete_map = {
    'A': ['A', 'AAAA', 'CNAME', 'REDIR301', 'REDIR302'],
    'AAAA': ['A', 'AAAA', 'CNAME', 'REDIR301', 'REDIR302'],
    'MX': ['MX', 'CNAME'],
    'CNAME': ['A', 'AAAA', 'CNAME', 'MX', 'TXT', 'REDIR301', 'REDIR302'],
    'APEXCNAME': ['A', 'AAAA', 'CNAME', 'MX', 'TXT', 'REDIR301', 'REDIR302'],
    'REDIR301': ['A', 'AAAA', 'CNAME'],
    'REDIR302': ['A', 'AAAA', 'CNAME'],
}

def process_other_record(template_record, zone_records):
    """
    Will process all other record types from a template. This includes A, AAAA,
    MX, and CNAME.

    This results in marking zone_records for deletion.

    :param template_record: The record from the template to process.
    :type template_record: dict
        - keys: 'type', 'host', 'pointsTo' (or 'data'), 'ttl', 'priority' (optional for MX)

    :param zone_records: A list of all records in the current zone.
    :type zone_records: list
        - elements: dict
        - keys: 'type', 'name', '_delete' (optional), 'data', 'ttl' (optional), 'priority' (optional for MX)

    :return: The processed or new record
    :rtype: dict

    :raises: Exception if either template_record or zone_records is not a valid dictionary
    """


    record_type = template_record['type'].upper()

    # Add the new record
    new_record = {'type': record_type,
                  'name': template_record['host'],
                  'data': template_record['pointsTo'],
                  'ttl': int(template_record['ttl'])}

    if record_type == 'MX':
        new_record['priority'] = int(template_record['priority'])

    # Mark records in the zone for deletion
    for zone_record in zone_records:
        zone_record_type = zone_record['type'].upper()
        
        if zone_record_type in _delete_map[record_type] and \
            _name_key(zone_record['name']) == _name_key(template_record['host']) and \
            '_replace' not in zone_record:
            zone_record['_delete'] = 1

    return new_record


def process_apexcname_record(template_record, zone_records):
    """
    Process an APEXCNAME record from a template.  APEXCNAME always targets the
    zone apex (@) and behaves like a CNAME for conflict resolution purposes.

    :param template_record: The record from the template to process.
    :type template_record: dict
        - keys: 'type', 'pointsTo', 'ttl'; optional 'host' (must be '@' if present)

    :param zone_records: A list of all records in the current zone.
    :type zone_records: list

    :return: The new APEXCNAME record.
    :rtype: dict
    """
    new_record = {'type': 'APEXCNAME',
                  'name': '@',
                  'data': template_record['pointsTo'],
                  'ttl': int(template_record['ttl'])}

    for zone_record in zone_records:
        zone_record_type = zone_record['type'].upper()
        if zone_record_type in _delete_map['APEXCNAME'] and \
                zone_record['name'] == '@' and \
                '_replace' not in zone_record:
            zone_record['_delete'] = 1

    return new_record


def _same_name(a, b):
    """True if two owner names are the same name (#79, D6: compared in
    normalised form, so a U-label equals its A-label)."""
    return domain_name_key(a) == domain_name_key(b)


def check_conflict_with_self(new_record, new_records):
    """Raise InvalidData if new_record conflicts with a record of the same template.

    CNAME and APEXCNAME conflict with any other record at the same owner
    name; NS with any other record at or below its owner name (and the other
    way round).  Owner names are DNS owner names (SRV: _service._proto[.name],
    #73 decision Q5, both modes).  RRSIG, NSEC and KEY may coexist with a
    CNAME (#73, Q7).
    """
    new_type = new_record['type'].upper()
    new_owner = _owner_name(new_record)
    for other in new_records:
        other_type = other['type'].upper()
        other_owner = _owner_name(other)

        error = False
        if ((new_type in ('CNAME', 'APEXCNAME') or
                other_type in ('CNAME', 'APEXCNAME')) and
                other_owner == new_owner and
                not ('APEXCNAME' not in (new_type, other_type) and
                     (new_type in CNAME_COEXIST_TYPES or
                      other_type in CNAME_COEXIST_TYPES))):
            error = True

        if (new_type == 'NS' and other_type != 'NS' and
                _is_at_or_below(other_owner, new_owner)):
            error = True

        if (other_type == 'NS' and new_type != 'NS' and
                _is_at_or_below(new_owner, other_owner)):
            error = True

        if error:
            raise InvalidData(f"Template record {new_record['type']} {new_record['name']} conflicts with other tempate record {other['type']} {other['name']}")

_CORE_TYPES = {'A', 'AAAA', 'CNAME', 'APEXCNAME', 'MX', 'NS', 'SRV', 'TXT', 'SPFM',
               'REDIR301', 'REDIR302'}

# Maps RR type → list of fields whose string values must NOT be lowercased
# during normalisation.
#
# Special patterns:
#   '*'  — applies to every RR type.
#   '?'  — applies to every non-core (custom) RR type.
#
# Rationale for exceptions:
#   TXT  — record data is free-form text; case is semantically significant
#           (e.g. SPF rules, DKIM keys, human-readable values).
#   '?'  — custom type data is opaque; the library cannot know whether case
#           matters, so it is preserved.
_NORMALISE_CASE_PRESERVE = {
    'TXT': ['data'],
    '?':   ['data'],  # custom (non-core) types
}


def _normalise_record(record):
    """Return a normalised copy of record.

    - 'type' is uppercased.
    - All other string field values are lowercased, except for fields listed in
      _NORMALISE_CASE_PRESERVE for the record's RR type (e.g. 'data' for TXT
      and custom RR types).
    - Non-string values and the '_dc' provenance dict are left untouched.

    Used to build a normalised working copy of zone_records at the start of
    process_records, and to normalise newly computed records before the
    duplicate-skip check, so that case differences between zone and template
    inputs do not produce spurious duplicates.
    """
    rtype = str(record.get('type', '')).upper()
    is_custom = rtype not in _CORE_TYPES

    preserve = set(['type', '_dc'])
    for pattern, fields in _NORMALISE_CASE_PRESERVE.items():
        if pattern == '*':
            preserve.update(fields)
        elif pattern == '?' and is_custom:
            preserve.update(fields)
        elif pattern == rtype:
            preserve.update(fields)

    result = {}
    record['type'] = record['type'].upper()
    for k, v in record.items():
        if isinstance(v, str) and k not in preserve:
            result[k] = v.lower()
        else:
            result[k] = v
    return result

_RECORD_COMPARE_SKIP = {'_delete', '_replace', 'ttl', "_dc"}
# standard-strict (#87): the _dc2 ownership list is internal metadata as well.
_RECORD_COMPARE_SKIP_STRICT = _RECORD_COMPARE_SKIP | {'_dc2'}


# ---------------------------------------------------------------------------
# _dc2 ownership list (decision D5, issue #87; standard-strict only)
#
# A zone record may carry '_dc2': a list of ownership entries, one per template
# instance that owns the record.  Each entry is a dict with 'id', 'providerId',
# 'serviceId', 'host' and 'essential'.  Follow-up issues add fields to the
# entries (#67 'groupId', #77 the SPF contribution); entries are copied as
# whole dicts, so unknown fields are carried along unchanged.
# ---------------------------------------------------------------------------

# Sentinel entry (issue #75, decision Q1/1a): a pre-existing record without
# owner that becomes shared with a template instance gets this entry first in
# its '_dc2'.  It is not an instance: it is never removed by re-apply or
# cascade, never matched by an instance key, and when it is the only entry
# left, '_dc2' is dropped so the record is unowned again.
DC2_PRE_EXISTING_KEY = 'preExisting'


def _dc2_sentinel():
    """Return a new sentinel entry for a pre-existing, unowned record."""
    return {DC2_PRE_EXISTING_KEY: True}


def _dc2_is_sentinel(entry):
    """True if *entry* is the pre-existing sentinel, not an instance."""
    return isinstance(entry, dict) and entry.get(DC2_PRE_EXISTING_KEY) is True


def _dc2_from_record(record):
    """Return a deep copy of the ownership list of *record*, or None.

    '_dc2' is used if present; otherwise a non-null legacy '_dc' dict is read
    as a one-entry list.  A record with neither has no owners (None).
    """
    if '_dc2' in record and record['_dc2'] is not None:
        return copy.deepcopy(list(record['_dc2']))
    if isinstance(record.get('_dc'), dict):
        return [copy.deepcopy(record['_dc'])]
    return None


def _convert_dc_to_dc2(record):
    """Replace a legacy '_dc' of *record* by '_dc2' (in place).

    If the record has both, '_dc2' wins and '_dc' is dropped.  The list is a
    deep copy, so changes do not reach the caller's records.
    """
    owners = _dc2_from_record(record)
    record.pop('_dc', None)
    if owners is not None:
        record['_dc2'] = owners
    else:
        record.pop('_dc2', None)


def _dc2_instance_key(entry):
    """Identity of the template instance of an ownership entry.

    With an 'id' this is effectively the id; entries without an id fall back
    to providerId + serviceId + host.  The pre-existing sentinel is not an
    instance and has no key (None), so it never equals the key of an
    instance, not even of one without id.
    """
    if _dc2_is_sentinel(entry):
        return None
    return (entry.get('id'), entry.get('providerId'),
            entry.get('serviceId'), entry.get('host'))


def _dc2_entry_key(entry):
    """Identity of an ownership entry (#67, decision Q1 a).

    The instance key plus the entry's groupId (None without one): a record
    may carry several entries of one instance, one per group that wrote it.
    The sentinel has no key (None).
    """
    if _dc2_is_sentinel(entry):
        return None
    return _dc2_instance_key(entry) + (entry.get('groupId'),)


def _dc2_remove_instances(zone_records, instance_keys, flag, skip=None):
    """Remove the entries of the instances *instance_keys* from every record.

    See _dc2_remove_entries.
    """
    if not instance_keys:
        return
    _dc2_remove_entries(zone_records,
                        lambda e: _dc2_instance_key(e) in instance_keys,
                        flag, skip)


def _dc2_remove_entries(zone_records, removed, flag, skip=None):
    """Remove the entries for which *removed* is True from every record.

    Records already marked '_delete' or '_replace' are left alone.  A record
    that loses its last entry is marked with *flag* ('_delete' or '_replace')
    and keeps its '_dc2' as it was in the zone.  A record that keeps at least
    one entry stays, with the shortened '_dc2'; its DNS data is unchanged, so
    it is reported in final_records only.  Records without '_dc2' are never
    touched.

    The pre-existing sentinel (#75) is never removed.  A record whose only
    remaining entry is the sentinel is kept, and its '_dc2' is dropped: it is
    unowned again.

    Records for which *skip* returns True are left alone (SPF records with
    SPF provenance are recomputed by _spf_recompute instead, #77).
    """
    for zone_record in zone_records:
        if '_delete' in zone_record or '_replace' in zone_record:
            continue
        if skip is not None and skip(zone_record):
            continue
        owners = zone_record.get('_dc2')
        if not owners:
            continue
        remaining = [e for e in owners
                     if _dc2_is_sentinel(e) or not removed(e)]
        if len(remaining) == len(owners):
            continue
        if any(not _dc2_is_sentinel(e) for e in remaining):
            zone_record['_dc2'] = remaining
        elif remaining:
            # only the sentinel is left: the record is unowned again
            del zone_record['_dc2']
        else:
            zone_record[flag] = 1 if flag == '_delete' else True


# Record types whose 'data' is a domain name (#79, D6, Q4 a)
_DOMAIN_NAME_DATA_TYPES = {'CNAME', 'APEXCNAME', 'MX', 'NS', 'SRV'}


def _compare_value(record, key):
    """The value of record[key] as compared for identical records: a string;
    the owner name and the domain-name data (CNAME, APEXCNAME, MX, NS, SRV
    target) in normalised form, so a U-label equals its A-label (#79)."""
    value = str(record.get(key, ''))
    if key == 'name' or (key == 'data' and
                         str(record.get('type', '')).upper() in _DOMAIN_NAME_DATA_TYPES):
        return domain_name_key(value)
    return value


def _find_identical_zone_record(new_record, zone_records,
                                skip=_RECORD_COMPARE_SKIP):
    """Return the zone record identical to new_record, or None.

    Both new_record and all entries in zone_records are expected to have been
    passed through _normalise_record first so that case differences do not
    produce false mismatches.

    Only matches records that are not already marked for deletion or replacement:
    - A '_delete' flag means either conflict handling marked the record (i.e. it
      genuinely conflicts and should be replaced) or a previous template record
      in the same run already removed it.  In both cases the new record must
      still be added.
    - A '_replace' flag means the record is a placeholder and must not block an
      add.

    Comparison builds the superset of keys present in either record, excludes
    the fields in _RECORD_COMPARE_SKIP (internal flags and ttl), then compares
    all remaining values as strings.
    """
    for zr in zone_records:
        if '_delete' in zr or '_replace' in zr:
            continue
        keys = (set(new_record) | set(zr)) - skip
        if all(_compare_value(new_record, k) == _compare_value(zr, k)
               for k in keys):
            return zr
    return None


def _share_identical_records(new_records, zone_records, multi_aware):
    """standard-strict (#75, draft-05 §10.4.1.3): keep identical records.

    Each new record that is identical (_RECORD_COMPARE_SKIP_STRICT: ttl and
    ownership metadata ignored) to a zone record not flagged '_replace' is not
    a conflict, regardless of the conflict rules: the zone record's conflict
    '_delete' flag is cleared, the existing record (with its TTL) is kept and
    the new record is dropped.  Multi-aware, the new owner entry is appended
    to the record's '_dc2' (once per instance and groupId, #67); an unowned
    record first gets the pre-existing sentinel.

    Must run before the essential cascade, so that a shared record does not
    cascade its previous owner.  Returns the new records still to be added.
    """
    kept = []
    for new_record in new_records:
        match = None
        for zone_record in zone_records:
            if '_replace' in zone_record:
                continue
            keys = (set(new_record) | set(zone_record)) - \
                _RECORD_COMPARE_SKIP_STRICT
            if all(_compare_value(new_record, k) == _compare_value(zone_record, k)
                   for k in keys):
                match = zone_record
                break
        if match is None:
            kept.append(new_record)
            continue
        match.pop('_delete', None)
        if multi_aware:
            owners = match.get('_dc2') or [_dc2_sentinel()]
            present = set(_dc2_entry_key(e) for e in owners
                          if not _dc2_is_sentinel(e))
            for entry in new_record.get('_dc2') or []:
                if _dc2_entry_key(entry) not in present:
                    owners.append(entry)
                    present.add(_dc2_entry_key(entry))
            match['_dc2'] = owners
    return kept


# ---------------------------------------------------------------------------
# SPF provenance (issue #77, draft-05 SPFM section, D5; standard-strict,
# multi-aware only)
#
# Every instance that contributes to an SPF TXT record has its own '_dc2'
# entry with essential "OnApply" (the SPF record is non-essential) and its
# terms in DC2_SPF_TERMS_KEY.  Terms not contributed by an instance (those of
# a pre-existing record, or added by hand) are the base, stored in the
# preExisting sentinel under the same key.  A record created by a template has
# no stored base; its implicit base is ["~all"].
#
# The record is recomputed by folding the base and the contributions in
# '_dc2' order with merge_spf_terms whenever an SPFM record is applied at its
# host or a contributing instance is removed (re-apply or cascade).
# ---------------------------------------------------------------------------

DC2_SPF_TERMS_KEY = 'spfTerms'
_SPF_IMPLICIT_BASE = ('~all',)


def _is_spf_txt(record):
    """True if *record* is an SPF TXT record."""
    return (str(record.get('type', '')).upper() == 'TXT' and
            is_spf_record(record.get('data', '')))


def _spf_tracked(record):
    """True if *record* is an SPF TXT record with SPF provenance in '_dc2'."""
    return _is_spf_txt(record) and any(
        isinstance(e, dict) and DC2_SPF_TERMS_KEY in e
        for e in record.get('_dc2') or [])


def _spf_rule_or_key(term):
    """The rule of *term* without qualifier, or its full key for "all" and modifiers."""
    key = spf_term_key(term)
    return _spf_rule_key(key) or key


def _spf_base(entries):
    """Return (base terms, stored) of an ownership list."""
    if entries and _dc2_is_sentinel(entries[0]) and \
            DC2_SPF_TERMS_KEY in entries[0]:
        return list(entries[0][DC2_SPF_TERMS_KEY]), True
    return list(_SPF_IMPLICIT_BASE), False


def _spf_contributions(entries):
    """The SPF contributions of an ownership list, one per instance.

    An instance can have several entries, one per groupId (#67); their terms
    are joined (in entry order, without duplicates) into one contribution at
    the position of the instance's first entry, so the merged record keeps
    the instance's terms in template order.
    """
    contributions = []
    by_instance = {}
    for e in entries:
        if _dc2_is_sentinel(e) or DC2_SPF_TERMS_KEY not in e:
            continue
        key = _dc2_instance_key(e)
        if key not in by_instance:
            by_instance[key] = []
            contributions.append(by_instance[key])
        terms = by_instance[key]
        keys = set(spf_term_key(t) for t in terms)
        terms.extend(t for t in e[DC2_SPF_TERMS_KEY]
                     if spf_term_key(t) not in keys)
    return contributions


def _spf_compute(base, contributions):
    """Fold the contributions into the base, in order (merge_spf_terms)."""
    terms = list(base)
    for contribution in contributions:
        terms = merge_spf_terms(terms, contribution)
    return terms


def _spf_set_base(entries, base):
    """Return *entries* with the sentinel (first) holding *base*."""
    rest = entries[1:] if entries and _dc2_is_sentinel(entries[0]) else entries
    sentinel = _dc2_sentinel()
    sentinel[DC2_SPF_TERMS_KEY] = list(base)
    return [sentinel] + list(rest)


def _spf_absorb(record_terms, entries):
    """Absorb hand edits of an SPF record into its base (decision Q3/3b).

    *entries* is (a copy of) the record's ownership list.  The record's terms
    are compared with the recompute of the stored provenance:
    - terms only in the record join the base;
    - base terms whose rule was removed from the record leave the base;
    - contributed terms removed by hand are left alone (they come back on
      recompute while their instance is applied).
    A record without SPF provenance (pre-existing, or owned only by entries
    without DC2_SPF_TERMS_KEY) has an empty stored base, so all its terms
    become the base (decision Q2, (ii)); its entries are kept.

    Returns the new ownership list.
    """
    tracked = any(DC2_SPF_TERMS_KEY in e for e in entries)
    if tracked:
        base, stored = _spf_base(entries)
    else:
        base, stored = [], True
    expected = _spf_compute(base, _spf_contributions(entries))
    expected_keys = set(spf_term_key(t) for t in expected)
    record_keys = set(spf_term_key(t) for t in record_terms)
    if expected_keys == record_keys:
        return _spf_set_base(entries, base) if not tracked else entries

    removed_rules = set(_spf_rule_or_key(t) for t in expected
                        if spf_term_key(t) not in record_keys)
    kept = [t for t in base if _spf_rule_or_key(t) not in removed_rules]
    kept_keys = set(spf_term_key(t) for t in kept)
    new_base = [t for t in record_terms
                if spf_term_key(t) not in expected_keys or
                spf_term_key(t) in kept_keys]
    new_base += [t for t in kept if spf_term_key(t) not in record_keys]
    if (not stored and
            [spf_term_key(t) for t in new_base] ==
            [spf_term_key(t) for t in _SPF_IMPLICIT_BASE]):
        return entries
    return _spf_set_base(entries, new_base)


def _spf_recompute(zone_records, new_records, removed, contributions,
                   owner, kept=None):
    """Recompute SPF records (standard-strict, multi-aware; issue #77).

    :param removed: predicate on an ownership entry: True for the entries
        removed in this call (re-apply, group re-apply and cascade); their
        terms are dropped.
    :param contributions: owner name -> (groups, ttl) of the SPFM records of
        the instance being applied; groups maps the groupId (None for
        ungrouped records) to the terms.  Each group gets its own entry
        (#67, decision Q1 a).
    :param owner: the ownership entry of the instance being applied.
    :param kept: optional dict; every record rebuilt from an existing SPF
        record (with its TTL) is added as id -> record (#74, Q3 a).

    A record whose data or '_dc2' changes is replaced: the zone record is
    flagged '_delete' and the recomputed record is appended to *new_records*
    (decision Q5).  If only the term order would change, the data is kept.
    A record left with no contribution and no stored base is deleted.
    """
    names = set(contributions)
    # #79: one owner name in two forms (U-label / A-label) is handled once
    name_keys = set(domain_name_key(n) for n in names)
    for zone_record in zone_records:
        if ('_delete' in zone_record or '_replace' in zone_record or
                not _spf_tracked(zone_record)):
            continue
        if any(not _dc2_is_sentinel(e) and removed(e)
               for e in zone_record['_dc2']):
            if domain_name_key(zone_record['name']) not in name_keys:
                name_keys.add(domain_name_key(zone_record['name']))
                names.add(zone_record['name'])

    for name in sorted(names):
        records = [r for r in zone_records
                   if _same_name(r['name'], name) and _is_spf_txt(r) and
                   '_delete' not in r and '_replace' not in r]
        if name in contributions:
            if len(records) > 1:
                raise InvalidData('More than one SPF record at {!r} cannot be '
                                  'merged'.format(name))
        else:
            records = [r for r in records if _spf_tracked(r)]

        new_entries = []
        if name in contributions:
            groups, ttl = contributions[name]
            for group_id, terms in groups.items():
                new_entry = copy.deepcopy(owner)
                new_entry['essential'] = 'OnApply'
                if group_id is not None:
                    new_entry['groupId'] = group_id
                new_entry[DC2_SPF_TERMS_KEY] = list(terms)
                new_entries.append(new_entry)

        if not records:
            if new_entries:
                new_records.append(_normalise_record({
                    'type': 'TXT', 'name': name,
                    'data': build_spf_record(
                        _spf_compute(_SPF_IMPLICIT_BASE,
                                     _spf_contributions(new_entries))),
                    'ttl': ttl,
                    '_dc2': new_entries}))
            continue

        for zone_record in records:
            record_terms = parse_spf_record(zone_record['data'])
            entries = _spf_absorb(record_terms,
                                  copy.deepcopy(zone_record.get('_dc2') or []))
            entries = [e for e in entries
                       if _dc2_is_sentinel(e) or not removed(e)]
            for new_entry in copy.deepcopy(new_entries):
                key = _dc2_entry_key(new_entry)
                for e in entries:
                    if _dc2_entry_key(e) == key:
                        e[DC2_SPF_TERMS_KEY] = [
                            t for t in e.get(DC2_SPF_TERMS_KEY, [])
                            if spf_term_key(t) not in set(
                                spf_term_key(n) for n in new_entry[DC2_SPF_TERMS_KEY])
                        ] + new_entry[DC2_SPF_TERMS_KEY]
                        e['essential'] = 'OnApply'
                        break
                else:
                    entries.append(new_entry)

            base, stored = _spf_base(entries)
            contribs = _spf_contributions(entries)
            if not contribs and not (stored and base):
                zone_record['_delete'] = 1
                continue
            terms = _spf_compute(base, contribs)
            if set(spf_term_key(t) for t in terms) == \
                    set(spf_term_key(t) for t in record_terms):
                data = zone_record['data']
            else:
                data = build_spf_record(terms)
            if all(_dc2_is_sentinel(e) for e in entries):
                entries = None
            if data == zone_record['data'] and entries == zone_record.get('_dc2'):
                continue
            zone_record['_delete'] = 1
            new_record = {'type': 'TXT', 'name': name, 'data': data,
                          'ttl': int(zone_record.get('ttl', 6000))}
            if entries is not None:
                new_record['_dc2'] = entries
            new_record = _normalise_record(new_record)
            if kept is not None:
                kept[id(new_record)] = new_record
            new_records.append(new_record)


# ---------------------------------------------------------------------------
# RRset TTL reconciliation (issue #74, draft-05 §10.2 step 8.b.i, decision D4;
# standard-strict only)
# ---------------------------------------------------------------------------

# REDIR301/REDIR302 records have no TTL and form no RRset (#74, Q4); the
# records expanded from redirect_records are ordinary records.
_RRSET_TTL_EXCLUDED_TYPES = ('REDIR301', 'REDIR302')


def _rrset_key(record):
    """Return the RRset identity of a (normalised) record.

    Type and owner name, both case-insensitive.  For SRV the service and the
    protocol are part of the DNS owner name (_service._proto.name), so they
    are part of the key.
    """
    rtype = str(record.get('type', '')).upper()
    key = (rtype, domain_name_key(str(record.get('name', ''))))
    if rtype == 'SRV':
        key += (str(record.get('service', '')).lower(),
                str(record.get('protocol', '')).lower().lstrip('_'))
    return key


def _record_ttl(record):
    """The record's TTL as int, or None if it has no usable TTL (#74, Q6)."""
    ttl = record.get('ttl')
    if isinstance(ttl, bool):
        return None
    try:
        return int(ttl)
    except (TypeError, ValueError):
        return None


def _reconcile_rrset_ttls(new_records, zone_records, kept):
    """Give every RRset touched by the apply a single TTL (#74, D4).

    Existing members of an RRset are the zone records that survive the apply
    (no '_delete'/'_replace' flag, after identical-record sharing, the
    cascade and the SPF recompute) and the new records in *kept* (an SPF
    record rebuilt from an existing SPF record keeps that record's TTL, #74
    Q3 a).  Existing members are never changed.

    The other new records (rendered from the template) of an RRset with an
    existing member take the lowest TTL of the existing members, as is (it
    takes precedence over the TTL policy); rendered records forming an RRset
    on their own get the lowest of their TTLs (already moved by the policy).
    Records without a usable TTL are ignored (Q6); REDIR301/REDIR302 records
    form no RRset (Q4).

    :param kept: dict id(record) -> record of the new records that count as
        existing members.
    """
    existing = {}

    def _add_existing(record):
        ttl = _record_ttl(record)
        if ttl is None or record['type'].upper() in _RRSET_TTL_EXCLUDED_TYPES:
            return
        key = _rrset_key(record)
        existing[key] = min(existing.get(key, ttl), ttl)

    for zone_record in zone_records:
        if '_delete' not in zone_record and '_replace' not in zone_record:
            _add_existing(zone_record)

    rendered = {}
    for new_record in new_records:
        if id(new_record) in kept:
            _add_existing(new_record)
        elif (_record_ttl(new_record) is not None and
              new_record['type'].upper() not in _RRSET_TTL_EXCLUDED_TYPES):
            rendered.setdefault(_rrset_key(new_record), []).append(new_record)

    for key, records in rendered.items():
        ttl = existing.get(key)
        if ttl is None:
            ttl = min(_record_ttl(r) for r in records)
        for record in records:
            record['ttl'] = ttl


def _delete_ns_above(name, zone_records):
    """Flag NS records at *name* or above it (a delegation it is below).

    Setting any record type that isn't an NS record has this extra delete
    rule: setting bar, foo.bar or www.foo.bar deletes the NS records of bar,
    but not of xbar.  Nothing is deleted for the apex '@'.
    """
    name = _name_key(name)
    if name == '@':
        return
    for zone_record in zone_records:
        if zone_record['type'].upper() == 'NS':
            if (_is_at_or_below(name, _owner_name(zone_record)) and
                    '_replace' not in zone_record):
                zone_record['_delete'] = 1


# ---------------------------------------------------------------------------
# Group filtering (draft-05 §10.3, issue #66; shared with #67 and #82).
#
# A template record is "active" for a set of group ids when no group ids are
# given, when it carries no groupId (ungrouped records are always applied), or
# when its groupId is one of the given ids.
# ---------------------------------------------------------------------------

def _effective_group_ids(group_ids, compliance_mode):
    """The groupId parameter as used for filtering and group re-apply (#67).

    standard-strict drops empty-string ids (an empty groupId query parameter
    is "not supplied"); legacy keeps them.  Returns a list.
    """
    group_ids = list(group_ids or [])
    if compliance_mode == COMPLIANCE_STANDARD_STRICT:
        group_ids = [g for g in group_ids if g != '']
    return group_ids


def is_active_record(template_record, group_ids,
                     compliance_mode=DEFAULT_COMPLIANCE_MODE):
    """
    Return True if *template_record* is applied for *group_ids*.

    standard-strict (#67, option b): an empty-string id counts as "not
    supplied", so [''] applies all records, like no groupId parameter, and
    ['', 'g1'] behaves like ['g1'].  legacy: '' is an id like any other.

    :param template_record: A template record (dict).
    :param group_ids: The groupId parameter: a list of group ids, or None /
        empty for "all records".
    :rtype: bool
    """
    group_ids = _effective_group_ids(group_ids, compliance_mode)
    if not group_ids or 'groupId' not in template_record:
        return True
    return template_record['groupId'] in group_ids


def get_active_records(template_records, group_ids,
                       compliance_mode=DEFAULT_COMPLIANCE_MODE):
    """
    Return the active records of *template_records* for *group_ids*, in
    template order (see is_active_record).  Does not check that a group id
    matches; use check_group_ids_match for that.

    :rtype: list
    """
    return [r for r in template_records
            if is_active_record(r, group_ids, compliance_mode)]


def check_group_ids_match(template_records, group_ids):
    """
    draft-05 §10.3: if *group_ids* is non-empty, at least one template record
    must carry a groupId that is one of *group_ids*.  Unknown extra ids are
    ignored when another id matches.  Empty-string ids count as not supplied
    (an empty groupId query parameter), so [''] passes.  Only the check
    ignores them; is_active_record filtering is unchanged.

    :raises: InvalidGroupId if group_ids has a non-empty id and none of them
        matches a record's groupId (the active set would be ungrouped records
        only, or empty).
    """
    group_ids = [g for g in (group_ids or []) if g != '']
    if not group_ids:
        return
    for template_record in template_records:
        if 'groupId' in template_record and template_record['groupId'] in group_ids:
            return
    raise InvalidGroupId('groupId parameter matches no template record: ' +
                         ', '.join(str(g) for g in group_ids))


def process_records(template_records, zone_records, domain, host, params,
                    group_ids, multi_aware=False, multi_instance=False,
                    provider_id=None, service_id=None, unique_id=None,
                    redirect_records=None,
                    compliance_mode=DEFAULT_COMPLIANCE_MODE,
                    ttl_policy=None,
                    understood_extensions=None):
    """
    Process template records and generate new records and deletion rules for a zone.

    :param template_records: A list of template records to process.
    :type template_records: list
        - elements: dict
        - keys: 'type', 'host', 'data', 'txtConflictMatchingMode', 'txtConflictMatchingPrefix'

    :param zone_records: A list of all records in the current zone.
        Records are normalised (string field values lowercased, 'type' uppercased,
        with the exception of 'data' for TXT and custom RR types) into a working
        copy before processing begins; the caller's list is not mutated.
    :type zone_records: list
        - elements: dict
        - keys: 'type', 'name', 'data', '_delete' (optional), 'ttl' (optional)

    :param domain: The domain for which to process the template records.
    :type domain: str

    :param host: The host for which to process the template records.
    :type host: str

    :param params: Additional parameters for processing the template records.
    :type params: dict
        - keys: 'param1', 'param2', ...

    :param group_ids: A list of group IDs to apply.  A multi-aware re-apply (not multiInstance) with
        group ids is additive (draft-05 §10.3.1, #67): only the previous
        instance's records/entries of these groups and those without groupId
        are replaced; other groups stay.  standard-strict drops '' ids.
    :type group_ids: list

    :param multi_aware: Whether to process the template records in a multi-aware manner.
    :type multi_aware: bool
        - default: False

    :param multi_instance: Whether to process the template records in a multi-instance manner.
    :type multi_instance: bool
        - default: False

    :param provider_id: The ID of the provider for which to process the template records.
    :type provider_id: str | int | None

    :param service_id: The ID of the service for which to process the template records.
    :type service_id: str | int | None

    :param unique_id: The unique ID of the template instance (for multi-aware application).
        standard-strict group re-apply (#67, Q4): if exactly one previous
        instance of the template exists on the host, its id is kept and
        unique_id is ignored.
    :type unique_id: str | int | None

    :param redirect_records: A list of redirection records related to the template records.
    :type redirect_records: list
        - elements: dict
        - keys: 'type', 'name', 'data'

    :param compliance_mode: "standard-strict" (draft-05) or "legacy" (pre-draft-05
        behaviour where draft-05 changes an existing outcome).
    :type compliance_mode: str
        - default: "legacy"

    :param ttl_policy: Optional TTL policy (decision D3, #72), see
        check_ttl_policy(): {'min': int, 'max': int} or {'raster': [int, ...]}.
        Valid TTLs of the template records are moved to the nearest allowed
        value; existing records are not changed.  standard-strict (#74, D4):
        a new record joining a surviving RRset adopts its TTL even outside
        the policy.
    :type ttl_policy: dict or None

    :param understood_extensions: Extension names (e.g. "vnd.example.foo") the caller
        understands, in addition to the draft-05 record fields, for record-level "crit"
        (draft-05 §6.2.1, #63).  Any iterable of str; default None (none).
    :type understood_extensions: iterable of str | None

    :return: A tuple containing the new records, deleted records, and final records.
        standard-strict (#74, draft-05 §10.2 step 8.b.i, decision D4): every
        RRset (type and owner name; SRV also service and protocol) gets one
        TTL.  A new record joining an RRset that survives the apply adopts
        the lowest TTL of its surviving records; new records forming an RRset
        on their own get the lowest of their TTLs.  Existing records are
        never changed.  REDIR301/REDIR302 records form no RRset.
    :rtype: tuple

    :raises: ValueError if compliance_mode, ttl_policy or understood_extensions is invalid
    :raises: InvalidData if a ttl/priority/weight/port value is invalid after
        substitution (draft-05 §3/§6.2, #72; both compliance modes)
    :raises: InvalidTemplate if a template record (active or not) lists in "crit" a
        field that is present and not understood, or has a "crit" that is not a list
        of strings (both compliance modes, #63)
    :raises: InvalidGroupId (standard-strict) if group_ids is non-empty and
        matches no template record's groupId (draft-05 §10.3)
    :raises: InvalidData if domain is not a domain-name or host is not a valid
        record name (#79, both compliance modes), or a host/name, pointsTo or
        target is invalid after substitution
    :raises: InvalidTemplate if a host/name, pointsTo or target written
        literally in the template (no variable) is invalid (#79)
    :raises: Exception if any of the input parameters are invalid
    """
    check_compliance_mode(compliance_mode)
    check_ttl_policy(ttl_policy)
    understood_extensions = check_understood_extensions(understood_extensions)
    check_domain_and_host(domain, host)

    # "crit" must-understand markers on all template records, also inactive
    # ones (draft-05 §6.2.1, #63, D8); both compliance modes.  The caller's
    # redirect_records are not template records and are not checked.
    check_record_crit(template_records, understood_extensions)

    # standard-strict (draft-05 §10.3, #66): a groupId parameter that matches
    # no template record is an error; nothing is changed.  legacy applies the
    # ungrouped records only.
    if compliance_mode == COMPLIANCE_STANDARD_STRICT:
        check_group_ids_match(template_records, group_ids)

    # first resolve REDIR301/REDIR302 records to their corresponding equivalents
    template_records_org = list(template_records)
    template_records = []
    redirects = []
    for template_record in template_records_org:
        if template_record['type'] in ['REDIR301', 'REDIR302']:
            if redirect_records is None:
                raise InvalidTemplate('REDIR301/REDIR302 record types not implemented by the client. redirect_records parameter missing.')
            repl_records = copy.deepcopy(redirect_records)
            record_attributes = template_record.copy()
            del record_attributes['type']
            for attr in ['data', 'target', 'pointsTo']:
                if attr in record_attributes:
                    del record_attributes[attr]
            for r in repl_records:
                r.update(record_attributes)

            template_records += repl_records
        template_records += [template_record]

    """
    Will process the template records to the zone using the domain/host/params
    """

    # Work on a normalised copy of zone_records so the caller's list is not mutated.
    zone_records = [_normalise_record(zr) for zr in zone_records]

    strict = compliance_mode == COMPLIANCE_STANDARD_STRICT

    # standard-strict (#87, D5): ownership is the _dc2 list; a legacy _dc is
    # read as a one-entry list and output as _dc2.
    if strict:
        for zone_record in zone_records:
            _convert_dc_to_dc2(zone_record)
    # #77 (Q5(2)): the ownership list of each zone record as received (after
    # the _dc conversion), to detect records whose '_dc2' changes.
    original_dc2 = [copy.deepcopy(zr.get('_dc2')) for zr in zone_records] \
        if strict else None

    # #67 (draft-05 §10.3.1): with a groupId parameter a re-apply is
    # additive: only the entries (records) of the instance for the supplied
    # groups and those without groupId are removed; other groups stay.
    reapply_groups = _effective_group_ids(group_ids, compliance_mode)
    group_reapply = bool(reapply_groups) and multi_aware and not multi_instance

    def _in_reapplied_groups(owner):
        return 'groupId' not in owner or owner['groupId'] in reapply_groups

    # If we are multi aware, we should remove the previous instances of the
    # template
    previous = set()
    removed_entry = lambda entry: False
    if strict and multi_aware and not multi_instance:
        # Remove the previous instance(s) of this template on this host from
        # every record; records left without an owner are replaced.
        if provider_id and service_id and host is not None:
            for zone_record in zone_records:
                for entry in zone_record.get('_dc2') or []:
                    if _dc2_is_sentinel(entry):
                        continue
                    if (entry.get('providerId') == provider_id and
                            entry.get('serviceId') == service_id and
                            'host' in entry and entry['host'] == host):
                        previous.add(_dc2_instance_key(entry))
        if group_reapply:
            # Only the entries of the re-applied groups are removed (Q3 a).
            # The instance keeps its id (Q4 a); with several previous
            # instances the caller's unique_id is used (Q4 a, (i)).
            removed_entry = lambda entry: (
                _dc2_instance_key(entry) in previous and
                _in_reapplied_groups(entry))
            if len(previous) == 1 and next(iter(previous))[0] is not None:
                unique_id = next(iter(previous))[0]
        else:
            removed_entry = lambda entry: _dc2_instance_key(entry) in previous
        _dc2_remove_entries(zone_records, removed_entry, '_replace',
                            skip=_spf_tracked)

    elif multi_aware and not multi_instance:

        # #67 follow-up: ids of the template's records on this host (any
        # group); a missing id counts as None, as in standard-strict.
        previous_ids = set()

        for zone_record in zone_records:

            if '_dc' in zone_record:

                if (provider_id and 'providerId' in zone_record['_dc'] and
                    service_id and 'serviceId' in zone_record['_dc'] and
                    host is not None and 'host' in zone_record['_dc'] and
                    provider_id == zone_record['_dc']['providerId'] and
                    service_id == zone_record['_dc']['serviceId'] and
                    host == zone_record['_dc']['host']):

                    previous_ids.add(zone_record['_dc'].get('id'))

                    if (not group_reapply or
                            _in_reapplied_groups(zone_record['_dc'])):
                        zone_record['_replace'] = True

        # #67 follow-up (user decision 2026-12-13, as strict Q4 a): a group
        # re-apply keeps the id of the single existing instance; with several
        # ids, or only a missing one, unique_id is used.
        if group_reapply and len(previous_ids) == 1:
            previous_id = next(iter(previous_ids))
            if previous_id is not None:
                unique_id = previous_id


    # This will contain the new records
    new_records = []

    # standard-strict multi-aware (#77): SPFM contributions of this instance,
    # owner name -> (terms, ttl); the SPF records are recomputed at the end.
    spf_contributions = {}
    # Other calls (#76, decision Q3a): SPFM records of this call per owner
    # name -> {'template': first SPFM record, 'rules': joined spfRules,
    # 'record': the SPF record added for them}; one SPF record per host.
    spfm_seen = {}
    spf_provenance = strict and multi_aware
    # #74 (Q3 a): new records whose TTL is that of an existing record (SPF
    # records rebuilt from an existing SPF record), id -> record; the records
    # are kept referenced so that their ids stay unique
    ttl_kept = {}
    # #73 (Q5): the SPF TXT records of this template's SPFM records, by host,
    # for the template-internal conflict check (in the strict multi-aware
    # path the SPF records are only built after the loop)
    spf_self = []

    # Process each record in the template
    for template_record in template_records:

        # If we passed in a group, only apply records from the group
        if not is_active_record(template_record, group_ids, compliance_mode):
            continue

        # Get the record type
        template_record_type = template_record['type'].upper()

        # We can only handle certain record types
        supported = ['A', 'AAAA', 'MX', 'CNAME', 'APEXCNAME', 'TXT', 'SRV', 'SPFM', 'NS']
        if redirect_records is not None:
            supported += ['REDIR301', 'REDIR302']
        is_custom = not template_record_type in supported and is_custom_record_type(template_record_type) 
        if not template_record_type in supported and not is_custom:
            raise TypeError('Unknown record type (' + template_record_type +
                            ') in template')

        # Deal with the variables and validation 

        # Deal with the host/name
        if template_record_type == 'SRV':
            _check_literal_name(template_record, 'name', 'SRV', _LITERAL_NAME_CHECK)
            template_record['name'] = resolve_variables(
                template_record['name'], domain, host, params, 'name')

            if not is_valid_name_srv(template_record['name']):
                raise InvalidData('Invalid data for SRV name: ' +
                                  template_record['name'])

            # Protocol must be resolved before it is used to build the host.
            # dc-srv-protocol (#70); legacy also accepts it without "_".
            template_record['protocol'] = _resolve_srv_field(
                template_record, 'protocol',
                lambda v: is_valid_srv_protocol(v, allow_no_underscore=not strict),
                domain, host, params)

            protocol = template_record['protocol'].lower()
            if protocol.startswith('_'):
                protocol = protocol[1:]

            srvhost = "_{}".format(protocol)
            if template_record['name'] != '@':
                srvhost += "." + template_record['name']
            if not is_valid_host_srv(srvhost):
                raise InvalidData('Invalid data for SRV host: ' +
                                  srvhost)

        elif template_record_type == 'APEXCNAME':
            # host is optional for APEXCNAME; if present it must be '@'
            apex_host = template_record.get('host', '@')
            if apex_host != '@':
                raise InvalidData('Invalid data for APEXCNAME host: ' +
                                  apex_host + ' (must be @ or omitted)')
            template_record['host'] = '@'

        else:
            _check_literal_name(template_record, 'host', template_record_type,
                                _LITERAL_HOST_CHECK)
            orig_host = template_record['host']
            template_record['host'] = resolve_variables(
                template_record['host'], domain, host, params, 'host')

            err_msg = ('Invalid data for ' + template_record_type +
                       ' host: ' + template_record['host'] +
                       ' (from ' + orig_host + ')')
            if template_record_type in ['A', 'AAAA', 'MX', 'NS', 'REDIR301', 'REDIR302']:
                if not is_valid_host_other(template_record['host']):
                    raise InvalidData(err_msg)
            elif template_record_type in ['SPFM']:
                if not is_valid_host_other(template_record['host']):
                    raise InvalidData(err_msg)

            elif template_record_type in ['TXT']:
                if not is_valid_host_other(template_record['host']):
                    raise InvalidData(err_msg)

            elif template_record_type in ['CNAME', 'NS']:
                if not is_valid_host_cname_or_ns(template_record['host']):
                    raise InvalidData(err_msg)

            elif is_custom:
                if not is_valid_host_other(template_record['host']):
                    raise InvalidData(err_msg)

        # Points To / Target
        if template_record_type in ['A', 'AAAA', 'MX', 'CNAME', 'APEXCNAME', 'NS']:
            orig_pointsto = template_record['pointsTo']
            if template_record_type == 'NS' and orig_pointsto == '@':
                raise InvalidData('Invalid data for NS pointsTo: @ would create a circular delegation')
            if template_record_type in ['MX', 'CNAME', 'APEXCNAME', 'NS']:
                _check_literal_name(template_record, 'pointsTo', template_record_type,
                                    _LITERAL_NAME_CHECK)
            template_record['pointsTo'] = resolve_variables(
                template_record['pointsTo'], domain, host, params, 'pointsTo')

            if template_record_type in ['MX', 'CNAME', 'APEXCNAME', 'NS']:
                if not is_valid_pointsTo_host(
                        template_record['pointsTo']):
                    raise InvalidData('Invalid data for ' +
                                      template_record_type + ' pointsTo: ' +
                                      template_record['pointsTo'] +
                                      ' (from ' + orig_pointsto + ')')
            elif template_record_type == 'A':
                if not is_valid_pointsTo_ip(
                        template_record['pointsTo'], 4):
                    raise InvalidData('Invalid data for A pointsTo: ' +
                                      template_record['pointsTo'] +
                                      ' (from ' + orig_pointsto + ')')
            elif template_record_type == 'AAAA':
                if not is_valid_pointsTo_ip(
                        template_record['pointsTo'], 6):
                    raise InvalidData('Invalid data for AAAA pointsTo: ' +
                                      template_record['pointsTo'] +
                                      ' (from ' + orig_pointsto + ')')

        if template_record_type == 'MX':
            template_record['priority'] = resolve_numeric_field(
                template_record['priority'], 'priority', domain, host, params,
                UINT16_MAX)

        elif template_record_type == 'SRV':
            _check_literal_name(template_record, 'target', 'SRV',
                                lambda t: t == '.' or _LITERAL_NAME_CHECK(t))
            orig_target = template_record['target']
            template_record['target'] = resolve_variables(
                template_record['target'], domain, host, params, 'target')

            # "." means "service not available" (draft-05 §6.2, RFC 2782)
            if (template_record['target'] != '.' and
                    not is_valid_pointsTo_host(template_record['target'])):
                raise InvalidData('Invalid data for SRV target: ' +
                                  template_record['target'] +
                                      ' (from ' + orig_target + ')')
        elif template_record_type in ['REDIR301', 'REDIR302']:
            orig_target = template_record['target']
            template_record['target'] = resolve_variables(
                template_record['target'], domain, host, params, 'target')
            if not is_valid_target_redir(template_record['target']):
                raise InvalidData('Invalid data for {} '
                                  'target: {} '
                                  '(from {})'.format(template_record_type, template_record["target"], orig_target))


        # Resolve ttl variable substitution for all record types that have ttl
        # (#72, Q8) an SPFM record without ttl uses the default, so the TTL
        # policy covers it too
        if template_record_type == 'SPFM' and 'ttl' not in template_record:
            template_record['ttl'] = SPFM_DEFAULT_TTL
        if 'ttl' in template_record:
            # draft-05 §6.2 (#72): dc-ttl-value; above TTL_MAX is clamped, then
            # the optional TTL policy moves it to the nearest allowed value
            ttl = resolve_numeric_field(template_record['ttl'], 'ttl',
                                        domain, host, params)
            template_record['ttl'] = apply_ttl_policy(min(ttl, TTL_MAX), ttl_policy)

        # SRV has a few more records that need to be processed and validated
        if template_record_type == 'SRV':
            # dc-srv-service with RFC 6335 service-name rules (#70)
            template_record['service'] = _resolve_srv_field(
                template_record, 'service', is_valid_srv_service,
                domain, host, params)

            for _field in ('priority', 'weight', 'port'):
                template_record[_field] = resolve_numeric_field(
                    template_record[_field], _field, domain, host, params,
                    UINT16_MAX)

        # Handle variables in a TXT and SPFM record
        if template_record_type == 'TXT':
            template_record['data'] = resolve_variables(
                template_record['data'], domain, host, params, 'data')

        if template_record_type == 'SPFM':
            template_record['spfRules'] = resolve_variables(
                template_record['spfRules'], domain, host, params, 'spfRules')

        if is_custom:
            template_record['data'] = resolve_variables(
                template_record['data'], domain, host, params, 'data')
            if not template_record['data'] or template_record['data'] == '':
                raise InvalidData(f'Empty data for custom RR type {template_record_type}')
            if template_record['data'] == '@':
                raise InvalidData(f'Invalid data "@" for custom RR type {template_record_type}')

        if template_record_type == 'SPFM':
            # #73 (Q5, both modes): the SPF TXT record conflicts with a CNAME
            # at its host, in the template and in the zone
            spf_owner = {'type': 'TXT', 'name': template_record['host']}
            check_conflict_with_self(spf_owner, new_records + spf_self)
            spf_self.append(spf_owner)
            _delete_cname_conflicts(spf_owner, zone_records)

        # Handle the proper processing for each template record type
        if template_record_type in ['SPFM'] and spf_provenance:
            # #77: validate and collect; merged in _spf_recompute
            spf_name = template_record['host'].lower()
            rule_terms = parse_spf_rules(template_record['spfRules'])
            if len([r for r in zone_records
                    if _same_name(r['name'], spf_name) and _is_spf_txt(r)]) > 1:
                raise InvalidData('More than one SPF record at {!r} cannot be '
                                  'merged'.format(spf_name))
            # #79: the same owner written as U-label and A-label is one name
            spf_name = next((n for n in spf_contributions
                             if _same_name(n, spf_name)), spf_name)
            # #67 (Q1 a): terms are kept per groupId
            if spf_name not in spf_contributions:
                spf_contributions[spf_name] = (
                    {}, int(template_record.get('ttl', 6000)))
            groups = spf_contributions[spf_name][0]
            terms = groups.setdefault(template_record.get('groupId'), [])
            keys = set(spf_term_key(t) for t in terms)
            for t in rule_terms:
                if spf_term_key(t) not in keys:
                    keys.add(spf_term_key(t))
                    terms.append(t)
            _delete_ns_above(spf_name, zone_records)
            new_record = None
        elif template_record_type in ['SPFM']:
            # #76 (Q3a, Q4a, Q5a): the rules of all SPFM records at one host
            # are joined in template order and merged once with the existing
            # SPF record; the TTL and the owner are those of the first one.
            spf_name = domain_name_key(template_record['host'])
            seen = spfm_seen.get(spf_name)
            if seen is None:
                seen = spfm_seen[spf_name] = {
                    'template': template_record,
                    'rules': template_record['spfRules'],
                    'record': None}
            else:
                seen['rules'] = seen['rules'] + ' ' + \
                    template_record['spfRules']
                template_record = dict(seen['template'],
                                       spfRules=seen['rules'])
                for i, r in enumerate(new_records):
                    if r is seen['record']:
                        del new_records[i]
                        break
                seen['record'] = None
            # #74 (Q3 a): a record rebuilt from an existing SPF record keeps
            # its TTL and counts as an existing member of the TXT RRset
            had_spf = any(_same_name(r['name'], spf_name) and _is_spf_txt(r)
                          for r in zone_records)
            new_record = process_spfm_record(template_record, zone_records,
                                             strict=strict)
        elif template_record_type in ['TXT']:
            new_record = process_txt_record(template_record, zone_records)
        elif template_record_type in ['SRV']:
            new_record = process_srv_record(template_record, zone_records)
        elif template_record_type in ['REDIR301', 'REDIR302']:
            new_record = process_redir_record(template_record, zone_records)
        elif template_record_type == 'APEXCNAME':
            new_record = process_apexcname_record(template_record, zone_records)
        elif is_custom:
            new_record = process_custom_record(template_record, zone_records)
        else:
            if template_record_type in ['NS']:
                new_record = process_ns(template_record, zone_records)
            else:
                new_record = process_other_record(template_record, zone_records)

        if new_record:
            check_conflict_with_self(new_record, new_records + spf_self)

        if new_record is not None:
            # Setting any record type that isn't an NS record has an extra delete
            # rule.
            #
            # We should delete any NS records at the same host.
            #
            # So if we set bar, foo.bar, www.foo.bar it should delete NS records
            # of bar. But not xbar.
            if template_record_type != 'NS':
                _delete_ns_above(_owner_name(new_record), zone_records)

            # #73 (draft-05 §10.4, both modes): CNAME exclusivity at the
            # owner name (SPFM: done above for its host)
            if template_record_type != 'SPFM':
                _delete_cname_conflicts(new_record, zone_records)


            # If we are muti aware, store the information about the template
            #used
            if multi_aware:
                if template_record_type == 'SPFM':
                    # #77 (Q4): the SPF record is non-essential (both modes)
                    essential = 'OnApply'
                elif 'essential' in template_record:
                    essential = template_record['essential']
                else:
                    essential = 'Always'

                owner = {'id': unique_id,
                         'providerId': provider_id,
                         'serviceId': service_id,
                         'host': host,
                         'essential': essential}
                # #67 (D5, Q2): the record's groupId, only when it has one
                if 'groupId' in template_record:
                    owner['groupId'] = template_record['groupId']
                if strict:
                    new_record['_dc2'] = [owner]
                else:
                    new_record['_dc'] = owner

            new_record = _normalise_record(new_record)
            if template_record_type == 'SPFM' and had_spf:
                ttl_kept[id(new_record)] = new_record
            if strict:
                # identical records are handled after the loop (#75)
                new_records.append(new_record)
            elif not multi_aware and _find_identical_zone_record(
                    new_record, zone_records, _RECORD_COMPARE_SKIP):
                # The record already exists unchanged and is not being removed —
                # skip the add.
                pass
            else:
                new_records.append(new_record)
            if template_record_type == 'SPFM' and new_records and \
                    new_records[-1] is new_record:
                spfm_seen[domain_name_key(template_record['host'])]['record'] = \
                    new_record

    # standard-strict (#75, §10.4.1.3): an identical record is not a conflict;
    # it is kept (and shared, multi-aware) instead of deleted and re-added.
    if strict:
        new_records = _share_identical_records(new_records, zone_records,
                                               multi_aware)

    # If we are multi aware, we need to cascade deletes
    if strict and multi_aware:
        # A deleted record removes exactly the instances that owned it with
        # essential "Always" (by instance, not by template).
        cascade = set()
        for zone_record in zone_records:
            if '_delete' in zone_record and '_replace' not in zone_record:
                for entry in zone_record.get('_dc2') or []:
                    if _dc2_is_sentinel(entry):
                        continue
                    if group_reapply and _dc2_instance_key(entry) in previous:
                        # #67 (Q6 b): no cascade into the re-applied instance
                        continue
                    if entry.get('essential') == 'Always':
                        cascade.add(_dc2_instance_key(entry))
        _dc2_remove_instances(zone_records, cascade, '_delete',
                              skip=_spf_tracked)

        # #77: recompute the SPF records from base and contributions
        owner = {'id': unique_id, 'providerId': provider_id,
                 'serviceId': service_id, 'host': host,
                 'essential': 'OnApply'}
        _spf_recompute(zone_records, new_records,
                       lambda e: removed_entry(e) or
                       _dc2_instance_key(e) in cascade,
                       spf_contributions, owner, ttl_kept)

    elif multi_aware:

        for zone_record in zone_records:

            # If the record is marked for deletion and is essential to
            # the service, we cascade
            if ('_delete' in zone_record and
                '_dc' in zone_record and
                'essential' in zone_record['_dc'] and
                zone_record['_dc']['essential'] == 'Always' and
                not (group_reapply and
                     zone_record['_dc'].get('providerId') == provider_id and
                     zone_record['_dc'].get('serviceId') == service_id and
                     zone_record['_dc'].get('host') == host)):
                # #67 (Q6 b): on a group re-apply a deleted record of this
                # template does not cascade into the template
                
                for zone_record2 in zone_records:
                    if ('_dc' in zone_record2 and 
                        zone_record['_dc']['providerId'] == zone_record2['_dc']['providerId'] and
                        zone_record['_dc']['serviceId'] == zone_record2['_dc']['serviceId'] and \
                        zone_record['_dc']['host'] == zone_record2['_dc']['host']):
                        
                        zone_record2['_delete'] = 1

    # standard-strict (#74, draft-05 §10.2 step 8.b.i, D4): a new record that
    # joins a surviving RRset adopts its (lowest) TTL; a new-only RRset gets
    # the lowest of its TTLs.  Existing records are never changed.
    if strict:
        _reconcile_rrset_ttls(new_records, zone_records, ttl_kept)

    # Now compute the final list of records in the zone, and the records to be
    # deleted
    deleted_records = []
    final_records = []

    for new_record in new_records:
        final_records.append(new_record)

    for i, zone_record in enumerate(zone_records):
        if  '_replace' in zone_record:
           deleted_records.append(zone_record)
        elif '_delete' in zone_record:
            deleted_records.append(zone_record)
        elif strict and zone_record.get('_dc2') != original_dc2[i]:
            # standard-strict (#77, decision Q5(2)): a record whose '_dc2'
            # changes is replaced even if its DNS data is the same, so the
            # caller's stored ownership is updated: the record as received
            # is deleted and the updated record is added.
            old = dict(zone_record)
            if original_dc2[i] is None:
                old.pop('_dc2', None)
            else:
                old['_dc2'] = original_dc2[i]
            old['_delete'] = 1
            deleted_records.append(old)
            new_records.append(zone_record)
            final_records.append(zone_record)
        else:
            final_records.append(zone_record)

    return new_records, deleted_records, final_records


#--------------------------------------------------
# prompt_variables
#
# Given an input string will prompt for a variable value, adding the key/value to the passed in dictionary
#
def get_record_variables(template_record, value, params):
    """
    Extracts variables from a template record value.

    :param template_record: The record from the template.
    :type template_record: dict
        - keys: 'type', 'host', 'data', ...

    :param value: The value to extract variables from.
    :type value: str

    :param params: A dictionary to store the extracted variables.
    :type params: dict

    :raises: InvalidTemplate: If a % is neither %% nor part of a %variable-name%
        (see tokenize_template_string()).
    """

    field = 'value of {} {}'.format(
        template_record['type'].upper(),
        template_record.get('host', template_record.get('name')))
    for kind, name in tokenize_template_string(value, field):
        if kind != TOKEN_VARIABLE:
            continue

        if (name not in ['fqdn', 'domain', 'host'] and
                name not in params):
            params[name] = None


#--------------------------------------------------------
# prompt_records
#
# Will prompt for the variable values in each record in the template
#
def get_records_variables(template_records, group=None,
                          compliance_mode=DEFAULT_COMPLIANCE_MODE):
    """
    Extracts variables from template records.

    :param template_records: A list of template records.
    :type template_records: list
        - elements: dict
        - keys: 'type', 'host', 'pointsTo', 'data', 'spfRules', 'name', 'target', 'protocol', 'service', 'groupId' (optional)

    :param group: The groupId parameter: a list of group ids, or a single
        group id as a string.  None (or empty) means all records.  Only the
        variables of active records are returned (draft-05 §10.3, the same
        rule as process_records, see is_active_record): records without
        groupId are always active, grouped records only if their groupId is
        given.  Under standard-strict an empty-string id counts as not
        supplied.
    :type group: list or str (optional)

    :param compliance_mode: "standard-strict" (draft-05) or "legacy" (pre-draft-05
        behaviour where draft-05 changes an existing outcome).
    :type compliance_mode: str
        - default: "legacy"

    :return: A dictionary of extracted variables.
    :rtype: dict

    :raises: ValueError if compliance_mode is invalid
    :raises: InvalidGroupId (standard-strict only) if group has a non-empty id
        and none matches a record's groupId (see check_group_ids_match).
    :raises: Exception if template_records is not a valid list of dictionaries.
    """
    check_compliance_mode(compliance_mode)

    if isinstance(group, str):
        group = [group]
    if compliance_mode == COMPLIANCE_STANDARD_STRICT:
        check_group_ids_match(template_records, group)

    params = {}

    for template_record in get_active_records(template_records, group,
                                              compliance_mode=compliance_mode):
        template_record_type = template_record['type']

        if template_record_type in ['A', 'AAAA', 'MX', 'CNAME', 'NS', 'TXT', 'SPFM', 'REDIR301', 'REDIR302']:
            get_record_variables(template_record, template_record['host'], params)

        if template_record_type in ['A', 'AAAA', 'MX', 'CNAME', 'NS', 'APEXCNAME']:
            get_record_variables(template_record, template_record['pointsTo'], params)

        if template_record_type in ['TXT']:
            get_record_variables(template_record, template_record['data'], params)

        if template_record_type in ['SPFM']:
            get_record_variables(template_record, template_record['spfRules'], params)

        if template_record_type in ['SRV']:
            get_record_variables(template_record, template_record['name'], params)
            get_record_variables(template_record, template_record['target'], params)
            get_record_variables(template_record, template_record['protocol'], params)
            get_record_variables(template_record, template_record['service'], params)
            for _field in ('priority', 'weight', 'port'):
                get_record_variables(template_record, str(template_record[_field]), params)

        if template_record_type in ['MX']:
            get_record_variables(template_record, str(template_record['priority']), params)

        if template_record_type in ['REDIR301', 'REDIR302']:
            get_record_variables(template_record, template_record['target'], params)

        if (template_record_type not in ['A', 'AAAA', 'MX', 'CNAME', 'TXT', 'SRV', 'APEXCNAME',
                                         'SPFM', 'NS', 'REDIR301', 'REDIR302'] and
                is_custom_record_type(template_record_type)):
            get_record_variables(template_record, template_record['host'], params)
            get_record_variables(template_record, template_record['data'], params)

        if 'ttl' in template_record:
            get_record_variables(template_record, str(template_record['ttl']), params)

    return params


class DomainConnect(object):
    """
    Two main entry points.
    One to apply a template.
    The other to prompt for variables in a template /!\\ deprecated!
    """

    def __init__(self, 
                 provider_id=None,  # Provider ID (required if not using a template)
                 service_id=None,  # Service ID (required if not using a template)
                 template_path=None,  # Path to template directory
                 template=None,  # Template data (if not using a file-based template)
                 redir_template_records=None,  # Redirect template records
                 apply_redir=None,  # Apply redirect flag
                 compliance_mode=DEFAULT_COMPLIANCE_MODE,  # "standard-strict" or "legacy"
                 ttl_policy=None,  # Optional TTL policy (D3, #72)
                 understood_extensions=None):  # extension names understood for "crit"

        """
        Initializes the DomainConnect object.

        :param provider_id: Provider ID (required if not using a template)
        :type provider_id: str

        :param service_id: Service ID (required if not using a template)
        :type service_id: str

        :param template_path: Path to template directory
        :type template_path: str

        :param template: Template data (if not using a file-based template)
        :type template: dict

        :param redir_template_records: Redirect template records
        :type redir_template_records: list

        :param apply_redir: Apply redirect flag
        :type apply_redir: bool

        :param compliance_mode: "standard-strict" (draft-05) or "legacy" (pre-draft-05
            behaviour where draft-05 changes an existing outcome); used by apply_template.
        :type compliance_mode: str
            - default: "legacy"

        :param ttl_policy: Optional TTL policy (decision D3, #72), passed on by
            apply_template to process_records: {'min': int, 'max': int} (either
            may be left out) or {'raster': [int, ...]}.
        :type ttl_policy: dict or None

        :param understood_extensions: Extension names (e.g. "vnd.example.foo") the caller
            implements, in addition to the draft-05 template properties and record fields,
            for "crit" (draft-05 §6.1.1, §6.2.1, #63); stored as the frozenset
            self.understood_extensions.  Any iterable of str; default None (none).
        :type understood_extensions: iterable of str

        :raises: ValueError: If compliance_mode, ttl_policy or understood_extensions is invalid.
        :raises: InvalidTemplate: If either provider_id and service_id are missing, or if the template cannot be read.
        """
        self.compliance_mode = check_compliance_mode(compliance_mode)
        self.ttl_policy = check_ttl_policy(ttl_policy)
        self.understood_extensions = check_understood_extensions(understood_extensions)
        if (provider_id is None or service_id is None) and template is None:
            raise InvalidTemplate("Provide either providerId and ServiceId or template.")
        self._redir_template_records = redir_template_records
        self._apply_redir = apply_redir

        # Read in the template
        if template is None:
            self.provider_id = provider_id
            self.service_id = service_id

            if not template_path:
                directory = os.path.dirname(os.path.realpath(__file__)) + '/templates'
            else:
                directory = template_path

            basename = provider_id.lower() + '.' + service_id.lower() + '.json'
            filepath = os.path.join(directory, basename)

            try:
                with open(filepath, 'r') as file_:
                    self.data = json.load(file_)
            except FileNotFoundError as e:
                raise InvalidTemplate(
                    "Template file '{}' not found".format(os.path.abspath(filepath))
                ) from e
            except PermissionError as e:
                raise InvalidTemplate(
                    "Template file '{}' is not readable".format(os.path.abspath(filepath))
                ) from e
            except OSError as e:
                raise InvalidTemplate(
                    "Error loading template file '{}': {}".format(os.path.abspath(filepath), e)
                ) from e
            except ValueError as e:
                raise InvalidTemplate(
                    "Template file '{}' is not valid JSON: {}".format(os.path.abspath(filepath), e)
                ) from e
        else:
            self.data = template
            self.provider_id = template['providerId']
            self.service_id = template['serviceId']


    def verify_sig(self, qs, sig, key, ignore_signature=False):
        """
        This method will verify a signature of a query string.

        In Domain Connect a signed query string comes in with the domain,
        parameters, the signature (sig=) and a key to read the public key
        (key=).

        The signature is generated based on the qs without the sig= or key=.
        The sig is of course the signature. The key is used to fetch the public
        key from DNS.

        The public key is published in DNS in the zone specified in
        syncPubKeyDomain from the template at the host <key>.

        This method will raise an exception if the signature fails.
        It will return if it succeeds.

        :param qs: The query string exactly as received, without sig= or
            key=. It must not be decoded or re-encoded (draft-05 §8.3.4 step
            6); use qsutil.qsfilter(qs, ['sig', 'key']) to obtain it, not a
            string rebuilt from qs2dict.
        :type qs: str

        :param sig: The signature to be verified. Accepted raw (percent-
            encoded, as in the query string), percent-decoded, or
            form-decoded ('+' turned into a space); this is unambiguous
            because base64 has neither '%' nor a space (draft-05 §8.3.4
            step 7). A malformed escape or a non-base64 character fails
            verification.
        :type sig: str

        :param key: The key used to fetch the public key from DNS. It must be
            a single dc-key-label: an LDH label or an underscore label of at
            most 63 octets; anything else raises InvalidSignature.
        :type key: str

        :param ignore_signature: If set, this method will return without verifying the signature
        :type ignore_signature: bool

        :raises: InvalidSignature: If the signature fails verification
        """

        if ignore_signature:
            return

        if not qs or not sig or not key:
            raise InvalidSignature('Missing data for signature verification')

        # key must be a single dc-key-label (draft-05 §3, #83)
        if not is_valid_key_label(key):
            raise InvalidSignature('Invalid key: ' + repr(key))

        syncPubKeyDomain = self.data['syncPubKeyDomain']
        pubKey = get_publickey(key + '.' + syncPubKeyDomain)

        if not pubKey:
            msg = ('Unable to get public key for template/key from ' + key +
                   '.' + syncPubKeyDomain)
            raise InvalidSignature(msg)

        if not verify_sig(pubKey, sig, qs):
            raise InvalidSignature('Signature not valid')

    def apply_template(self, zone_records, domain, host, params,
                        group_ids=None, qs=None, sig=None, key=None,
                        ignore_signature=False, multi_aware=False,
                        unique_id=None, mode=APPLY_MODE_SYNC):
        """
        Will apply the template to the zone.

        :param zone_records: A list of dictionaries containing an copy of all the records in the zone for the domain.
        :type zone_records: list
            - elements: dict
            - keys: 'type', 'name', 'data', '_delete' (optional), 'ttl' (optional)

        :param domain: The domain to apply the template to.
        :type domain: str

        :param host: The host to apply the template to.
        :type host: str

        :param params: Parameters for variable substitution.
        :type params: dict
            - keys: variable names

        :param group_ids: Group IDs if applicable (optional).  A multi-aware re-apply (not multiInstance) with
            group ids is additive (draft-05 §10.3.1, #67): only the previous
            instance's records/entries of these groups and those without groupId
            are replaced; other groups stay.  standard-strict drops '' ids.
        :type group_ids: list
            - elements: str

        :param qs: Query string if applicable (optional).
        :type qs: str

        :param sig: Signature if applicable (optional).
        :type sig: str

        :param key: Key for signature verification if applicable (optional).
        :type key: str

        :param ignore_signature: Flag to ignore signature verification if applicable (optional). Defaults to False.
        :type ignore_signature: bool

        :param multi_aware: Flag to determine if template engine should persist template integrity if applicable (optional). Defaults to False.
        :type multi_aware: bool

        :param unique_id: Id of the template instance if provided and multi_aware is True (optional).
            standard-strict group re-apply (#67, Q4): if exactly one previous
            instance of the template exists on the host, its id is kept and
            unique_id (or the generated uuid) is not used.
        :type unique_id: str

        :param mode: The Domain Connect flow of this apply (optional): "sync" (default) or
            "async".  In "sync" a template with syncBlock true is refused and a template with
            syncPubKeyDomain requires a valid signature.  In "async" syncBlock is ignored and
            a signature is not required; if sig or key is passed, both must be present and
            the signature must verify.  ignore_signature applies in both modes.
        :type mode: str

        :return: A tuple containing three values:
            - new_records: The new records to be added to the zone
            - deleted_records: The records that should be deleted from the zone
            - final_records: All records that would be in the zone
        :rtype: tuple
            - elements: list, list, list

        :raises: ValueError: If mode is not "sync" or "async".
        :raises: InvalidTemplate: If templateSpecVersion is present and not supported (only 1 is).
        :raises: InvalidTemplate: If the template or one of its records (active or not) lists
            in "crit" a name that is present and not understood (draft-05 §6.1.1, §6.2.1),
            or has a "crit" that is not a list of strings.
        :raises: InvalidTemplate: If mode is "sync" and the template has syncBlock true.
        :raises: InvalidTemplate: If a signature is verified (not ignore_signature; mode
            "sync", or "async" with sig or key) and syncPubKeyDomain is not a valid
            dc-pubkey-domain (draft-05 §3, #80).  Checked after hostRequired, immediately
            before signature verification.
        :raises: InvalidGroupId: compliance_mode "standard-strict" only: if group_ids is
            non-empty and matches no template record's groupId (draft-05 §10.3).
        """

        # Validate the apply mode (#65, D1)
        check_apply_mode(mode)

        # Reject an unsupported template specification version (draft-05 §6.1.1)
        check_template_spec_version(self.data)

        # "crit" must-understand markers, template level and all records
        # (draft-05 §6.1.1, §6.2.1, #63, D8)
        check_template_crit(self.data, self.understood_extensions)

        # Refuse a syncBlock template in the synchronous flow (draft-05 §6.1, #65)
        check_sync_block(self.data, mode)

        # Domain and host should be lower cased
        domain = domain.lower()
        if host:
            host = host.lower()

        # If the template requires a host, return
        if ('hostRequired' in self.data and
            self.data['hostRequired'] and
            not host):
            raise HostRequired('Template requires a host name')

        # See if the template requires a signature.  In the async flow a signature
        # is optional, but verified if the call carries sig or key (#65, D1).
        if ('syncPubKeyDomain' in self.data and
            self.data['syncPubKeyDomain']):
            if mode == APPLY_MODE_SYNC or sig is not None or key is not None:
                # syncPubKeyDomain must be a dc-pubkey-domain before it is used
                # for the key lookup (draft-05 §6.1, #80, Q5); not checked when
                # the signature is not verified.
                if not ignore_signature:
                    check_sync_pub_key_domain(self.data)
                self.verify_sig(qs, sig, key, ignore_signature)

        # If we are mulit-template aware, generate a unique id for application of this template
        # and determine if the template supports multi-instance
        multi_instance = False
        if multi_aware:
            if unique_id is None:
                unique_id = str(uuid.uuid4())

            if 'multiInstance' in self.data:
                multi_instance = self.data['multiInstance']
            
        # Process the records in the template
        return process_records(copy.deepcopy(self.data['records']), zone_records,
                               domain, host, params, group_ids,
                               multi_aware, multi_instance,
                               self.provider_id, self.service_id, unique_id,
                               redirect_records=self._redir_template_records,
                               compliance_mode=self.compliance_mode,
                               ttl_policy=self.ttl_policy,
                               understood_extensions=self.understood_extensions)

    def is_sig_required(self):
        """ Will indicate if the template requires a signature """
        return 'syncPubKeyDomain' in self.data

    def prompt(self):
        """ Will prompt for values for a template """

        print('Getting parameters for ' + self.data['providerName'] +
              ' to enable ' + self.data['serviceName'])
        if 'variableDescription' in self.data:
            print(self.data['variableDescription'])

        # Prompt for records in the template
        params = get_records_variables(self.data['records'])
        for param in params:
            print('Enter value for ' + param + ':')
            params[param] = raw_input()
        return params

