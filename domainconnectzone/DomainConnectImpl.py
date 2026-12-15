import json
import os
import copy
import uuid
import warnings

from domainconnectzone.sigutil import get_publickey, verify_sig, is_valid_key_label
from domainconnectzone.validate import *
from domainconnectzone.validate import _name_key, _same_name, _is_plain_int
from domainconnectzone.checks import APPLY_MODE_SYNC, check_template_spec_version, \
    check_apply_mode, check_sync_block, check_sync_pub_key_domain, \
    check_understood_extensions, check_record_crit, check_template_crit, \
    check_domain_and_host, check_ttl_policy
from domainconnectzone.result import ApplyResult
from domainconnectzone.exceptions import InvalidTemplate, HostRequired, \
    InvalidSignature, MissingParameter, InvalidData, InvalidGroupId
from domainconnectzone.ownership import _normalise_record, \
    _RECORD_COMPARE_SKIP, _dc2_is_sentinel, _convert_dc_to_dc2, \
    _dc2_instance_key, _dc2_remove_instances, _dc2_remove_entries, \
    _find_identical_zone_record, _share_identical_records
from domainconnectzone.spfutil import SPFM_DEFAULT_TTL, spf_term_key, \
    parse_spf_rules, process_spfm_record, _is_spf_txt, _spf_tracked, \
    _spf_recompute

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

v2 API (draft-05, decision D5, issue #87):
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

Deprecated legacy API: '_dc' is a single dictionary with the fields above.
The '_dc' of an SPF record written by SPFM has essential "OnApply" (#77).
"""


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


def process_srv_record(template_record, zone_records):
    """
    Will process an srv record from a template.

    This results in marking zone_records for deletion, and returning the new record

    An srv record in the template will delete all existing srv records with
    the same DNS owner name (_service._proto[.name], #73 decision Q9, both
    modes).  The owner name of an existing SRV record without service or
    protocol is its 'name' as given.  An existing CNAME at the owner name is deleted by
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
        if _owner_name(zone_record) == owner:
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

def _effective_group_ids(group_ids, strict=True):
    """The groupId parameter as used for filtering and group re-apply (#67).

    draft-05 (*strict*) drops empty-string ids (an empty groupId query
    parameter is "not supplied"); the legacy engine keeps them.  Returns a
    list.
    """
    group_ids = list(group_ids or [])
    if strict:
        group_ids = [g for g in group_ids if g != '']
    return group_ids


def is_active_record(template_record, group_ids):
    """
    Return True if *template_record* is applied for *group_ids* (draft-05
    §10.3).

    An empty-string id counts as "not supplied" (#67, option b), so ['']
    applies all records, like no groupId parameter, and ['', 'g1'] behaves
    like ['g1'].

    :param template_record: A template record (dict).
    :param group_ids: The groupId parameter: a list of group ids, or None /
        empty for "all records".
    :rtype: bool
    """
    return _is_active_record(template_record, group_ids, True)


def _is_active_record(template_record, group_ids, strict):
    """is_active_record for the draft-05 (*strict*) or the legacy engine;
    the legacy engine treats '' as an id like any other."""
    group_ids = _effective_group_ids(group_ids, strict)
    if not group_ids or 'groupId' not in template_record:
        return True
    return template_record['groupId'] in group_ids


def get_active_records(template_records, group_ids):
    """
    Return the active records of *template_records* for *group_ids*, in
    template order (see is_active_record).  Does not check that a group id
    matches; use check_group_ids_match for that.

    :rtype: list
    """
    return [r for r in template_records
            if is_active_record(r, group_ids)]


def check_group_ids_match(template_records, group_ids):
    """
    draft-05 §10.3: if *group_ids* is non-empty, at least one template record
    must carry a groupId that is one of *group_ids*.  Unknown extra ids are
    ignored when another id matches.  Empty-string ids count as not supplied
    (an empty groupId query parameter), so [''] passes.  Draft-05 only (the
    legacy engine has no such check), like is_active_record, whose filtering
    ignores them too (#67).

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


def _process_records(template_records, zone_records, domain, host, params,
                     group_ids, multi_aware, multi_instance,
                     provider_id, service_id, unique_id,
                     redirect_records, strict,
                     ttl_policy=None, understood_extensions=None):
    """
    The record engine shared by process_records_v2 (*strict* True: draft-05)
    and the deprecated process_records (*strict* False: the legacy, pre-
    draft-05 behaviour).  Arguments as documented on process_records_v2.

    Returns (new_records, deleted_records, final_records).  Records in
    deleted_records carry the internal '_delete' / '_replace' flags.  With
    *strict*, the client 'id' of input zone records (#130) is set aside
    before processing (not normalised, not compared) and put back on the
    working copies before the result is built, so deleted, surviving and
    ownership-only re-reported records keep it.
    """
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
    if strict:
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
    # draft-05 (#130): the client 'id' is set aside (not normalised, not
    # compared) and put back before the result is built.
    if strict:
        record_ids = [zr.get('id') for zr in zone_records]
        zone_records = [_normalise_record({k: v for k, v in zr.items() if k != 'id'})
                        for zr in zone_records]
    else:
        zone_records = [_normalise_record(zr) for zr in zone_records]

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
    reapply_groups = _effective_group_ids(group_ids, strict)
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
        if group_reapply and len(previous) > 1:
            # #130 (user decision, run 80): with several previous instances
            # the apply matches none of them; it is a new instance that
            # conflicts with all of them, so they are removed entirely as on
            # a re-apply without groupId.
            group_reapply = False
        if group_reapply:
            # Only the entries of the re-applied groups are removed (Q3 a).
            # The instance keeps its id (Q4 a).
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
        if not _is_active_record(template_record, group_ids, strict):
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
                spfm_seen[spf_name] = {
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

    if strict:
        for zone_record, record_id in zip(zone_records, record_ids):
            if record_id is not None:
                zone_record['id'] = record_id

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


_DEPRECATED = ('{} is deprecated: it implements the pre-draft-05 (legacy) '
               'behaviour. Use {} (draft-05).')


def _warn_deprecated(name, replacement):
    warnings.warn(_DEPRECATED.format(name, replacement), DeprecationWarning,
                  stacklevel=3)


def process_records(template_records, zone_records, domain, host, params,
                    group_ids, multi_aware=False, multi_instance=False,
                    provider_id=None, service_id=None, unique_id=None,
                    redirect_records=None):
    """
    Deprecated (#130): the pre-draft-05 (legacy) behaviour of the 4.x
    releases.  Use process_records_v2 (draft-05).  Emits a
    DeprecationWarning.

    Arguments as process_records_v2 (without ttl_policy and
    understood_extensions; "crit" is checked against the draft-05 names
    only).  A zone record 'id' is an ordinary field here.

    :return: (new_records, deleted_records, final_records); deleted records
        carry '_delete' (or '_replace'), ownership is the single '_dc' dict.
    :rtype: tuple
    """
    _warn_deprecated('process_records', 'process_records_v2')
    return _process_records(template_records, zone_records, domain, host, params,
                            group_ids, multi_aware, multi_instance,
                            provider_id, service_id, unique_id,
                            redirect_records, False)


def _check_record_ids(zone_records):
    """#130 (Q6): every client 'id' is a str, and no two records share one."""
    seen = set()
    for zone_record in zone_records:
        if 'id' not in zone_record:
            continue
        record_id = zone_record['id']
        if not isinstance(record_id, str):
            raise InvalidData('Zone record id must be a string: {!r}'.format(record_id))
        if record_id in seen:
            raise InvalidData('Duplicate zone record id: {!r}'.format(record_id))
        seen.add(record_id)


_INTERNAL_FLAGS = ('_delete', '_replace')


def _without_flags(record):
    return {k: v for k, v in record.items() if k not in _INTERNAL_FLAGS}


def _pair_key(record):
    """Pairing key (#130): type and DNS owner name (SRV with _service._proto)."""
    return (str(record.get('type', '')).upper(), _owner_name(record) or '@')


def _content(record):
    """The record without ownership metadata, flags and client id."""
    return {k: v for k, v in record.items() if not k.startswith('_') and k != 'id'}


def _pair_changes(new_records, deleted_records):
    """
    Split the engine's new and deleted records into created, deleted and
    changed (#130; see ApplyResult): pairs by id, then records that differ
    only in their ownership, then the only remaining deleted and added
    record of an owner name and type.  The internal flags are removed;
    *after* gets the id of *before*.
    """
    new = [_without_flags(r) for r in new_records]
    old = [_without_flags(r) for r in deleted_records]
    pair_of = {}     # index in old -> index in new
    used = set()

    def free_new(i_old, accept):
        for j, n in enumerate(new):
            if j not in used and _pair_key(n) == _pair_key(old[i_old]) and accept(n):
                return j
        return None

    # 1. same id
    for i, o in enumerate(old):
        if o.get('id') is not None:
            j = free_new(i, lambda n, o=o: n.get('id') == o['id'])
            if j is not None:
                pair_of[i] = j
                used.add(j)
    # 2. only the ownership differs
    for i, o in enumerate(old):
        if i in pair_of:
            continue
        j = free_new(i, lambda n, o=o: _content(n) == _content(o) and
                     n.get('id') in (None, o.get('id')))
        if j is not None:
            pair_of[i] = j
            used.add(j)
    # 3. the only remaining deleted and added record of a key
    groups = {}
    for i, o in enumerate(old):
        if i not in pair_of:
            groups.setdefault(_pair_key(o), ([], []))[0].append(i)
    for j, n in enumerate(new):
        if j not in used and _pair_key(n) in groups:
            groups[_pair_key(n)][1].append(j)
    for olds, news in groups.values():
        if len(olds) == 1 and len(news) == 1 and \
                new[news[0]].get('id') in (None, old[olds[0]].get('id')):
            pair_of[olds[0]] = news[0]
            used.add(news[0])

    changed = []
    for i in sorted(pair_of):
        before, after = old[i], new[pair_of[i]]
        if before.get('id') is not None:
            after['id'] = before['id']
        changed.append((before, after))
    created = [n for j, n in enumerate(new) if j not in used]
    deleted = [o for i, o in enumerate(old) if i not in pair_of]
    return created, deleted, changed, new


def _apply_result(new_records, deleted_records, final_records):
    """Build the ApplyResult of a draft-05 engine run (#130)."""
    after_of = {id(r): k for k, r in enumerate(new_records)}
    created, deleted, changed, new = _pair_changes(new_records, deleted_records)
    # final shares the records of new_records: use the same (unflagged) dicts
    final = [new[after_of[id(r)]] if id(r) in after_of else _without_flags(r)
             for r in final_records]
    return ApplyResult(created=created, deleted=deleted, changed=changed, final=final)


def process_records_v2(template_records, zone_records, domain, host, params,
                       group_ids=None, multi_aware=False, multi_instance=False,
                       provider_id=None, service_id=None, unique_id=None,
                       redirect_records=None, ttl_policy=None,
                       understood_extensions=None):
    """
    Process template records against a zone (draft-05,
    draft-ietf-dconn-domainconnect-05).

    :param template_records: A list of template records to process.
    :type template_records: list
        - elements: dict
        - keys: 'type', 'host', 'data', 'txtConflictMatchingMode', 'txtConflictMatchingPrefix'

    :param zone_records: A list of all records in the current zone.  A record
        may carry an optional client 'id' (str, unique in the list, #130),
        which is kept on the record in deleted, changed (before and after)
        and final and is not part of the record's content.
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
        are replaced; other groups stay.  With several previous instances
        the apply is a new instance and all of them are removed entirely
        (#130).  '' ids count as not supplied.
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
        No id is generated if it is None.  Group re-apply (#67, both
        APIs): if exactly one previous instance of the template
        exists on the host, its id is kept and unique_id is ignored.
    :type unique_id: str | int | None

    :param redirect_records: A list of redirection records related to the template records.
    :type redirect_records: list
        - elements: dict
        - keys: 'type', 'name', 'data'

    :param ttl_policy: Optional TTL policy (decision D3, #72), see
        check_ttl_policy(): {'min': int, 'max': int} or {'raster': [int, ...]}.
        Valid TTLs of the template records are moved to the nearest allowed
        value; existing records are not changed.  RRset rule (#74, D4):
        a new record joining a surviving RRset adopts its TTL even outside
        the policy.
    :type ttl_policy: dict or None

    :param understood_extensions: Extension names (e.g. "vnd.example.foo") the caller
        understands, in addition to the draft-05 record fields, for record-level "crit"
        (draft-05 §6.2.1, #63).  Any iterable of str; default None (none).
    :type understood_extensions: iterable of str | None

    :return: An ApplyResult (created, deleted, changed, final; see
        domainconnectzone.result.ApplyResult).
        Draft-05 (#74, draft-05 §10.2 step 8.b.i, decision D4): every
        RRset (type and owner name; SRV also service and protocol) gets one
        TTL.  A new record joining an RRset that survives the apply adopts
        the lowest TTL of its surviving records; new records forming an RRset
        on their own get the lowest of their TTLs.  Existing records are
        never changed.  REDIR301/REDIR302 records form no RRset.
    :rtype: ApplyResult

    :raises: ValueError if ttl_policy or understood_extensions is invalid
    :raises: InvalidData if a zone record has an 'id' that is not a str, or
        two zone records have the same 'id' (#130); nothing is changed
    :raises: InvalidData if a ttl/priority/weight/port value is invalid after
        substitution (draft-05 §3/§6.2, #72; both APIs)
    :raises: InvalidTemplate if a template record (active or not) lists in "crit" a
        field that is present and not understood, or has a "crit" that is not a list
        of strings (both APIs, #63)
    :raises: InvalidGroupId if group_ids is non-empty and
        matches no template record's groupId (draft-05 §10.3)
    :raises: InvalidData if domain is not a domain-name or host is not a valid
        record name (#79, both APIs), or a host/name, pointsTo or
        target is invalid after substitution
    :raises: InvalidTemplate if a host/name, pointsTo or target written
        literally in the template (no variable) is invalid (#79)
    :raises: Exception if any of the input parameters are invalid
    """
    _check_record_ids(zone_records)
    return _apply_result(*_process_records(
        template_records, zone_records, domain, host, params, group_ids,
        multi_aware, multi_instance, provider_id, service_id, unique_id,
        redirect_records, True, ttl_policy=ttl_policy,
        understood_extensions=understood_extensions))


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
def get_records_variables(template_records, group=None):
    """
    Deprecated (#130): the pre-draft-05 (legacy) behaviour of the 4.x
    releases.  Use get_records_variables_v2 (draft-05).  Emits a
    DeprecationWarning.

    As get_records_variables_v2, but without the InvalidGroupId check, and
    an empty-string group id is an id like any other.
    """
    _warn_deprecated('get_records_variables', 'get_records_variables_v2')
    return _get_records_variables(template_records, group, False)


def get_records_variables_v2(template_records, group=None):
    """
    Extracts variables from template records (draft-05).

    :param template_records: A list of template records.
    :type template_records: list
        - elements: dict
        - keys: 'type', 'host', 'pointsTo', 'data', 'spfRules', 'name', 'target', 'protocol', 'service', 'groupId' (optional)

    :param group: The groupId parameter: a list of group ids, or a single
        group id as a string.  None (or empty) means all records.  Only the
        variables of active records are returned (draft-05 §10.3, the same
        rule as process_records_v2, see is_active_record): records without
        groupId are always active, grouped records only if their groupId is
        given.  An empty-string id counts as not supplied.
    :type group: list or str (optional)

    :return: A dictionary of extracted variables.
    :rtype: dict

    :raises: InvalidGroupId if group has a non-empty id and none matches a
        record's groupId (see check_group_ids_match).
    :raises: Exception if template_records is not a valid list of dictionaries.
    """
    return _get_records_variables(template_records, group, True)


def _get_records_variables(template_records, group, strict):
    """get_records_variables for the draft-05 (*strict*) or legacy engine."""
    if isinstance(group, str):
        group = [group]
    if strict:
        check_group_ids_match(template_records, group)

    params = {}

    for template_record in [r for r in template_records
                            if _is_active_record(r, group, strict)]:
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


class _DomainConnectBase(object):
    """
    Template loading and signature verification shared by DomainConnect
    (deprecated, legacy) and DomainConnectV2 (draft-05).
    """

    _STRICT = True

    def __init__(self, provider_id=None, service_id=None, template_path=None,
                 template=None, redir_template_records=None):
        if (provider_id is None or service_id is None) and template is None:
            raise InvalidTemplate("Provide either providerId and ServiceId or template.")
        self._redir_template_records = redir_template_records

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
        params = _get_records_variables(self.data['records'], None, self._STRICT)
        for param in params:
            print('Enter value for ' + param + ':')
            params[param] = raw_input()
        return params



_DC_INIT_DOC = """
        Loads the template.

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
"""


class DomainConnect(_DomainConnectBase):
    """
    Deprecated (#130): applies a template with the pre-draft-05 (legacy)
    behaviour of the 4.x releases.  Use DomainConnectV2 (draft-05).
    The constructor emits a DeprecationWarning.
    """

    _STRICT = False

    def __init__(self,
                 provider_id=None,  # Provider ID (required if not using a template)
                 service_id=None,  # Service ID (required if not using a template)
                 template_path=None,  # Path to template directory
                 template=None,  # Template data (if not using a file-based template)
                 redir_template_records=None):  # Redirect template records
        _warn_deprecated('DomainConnect', 'DomainConnectV2')
        super(DomainConnect, self).__init__(provider_id, service_id, template_path,
                                            template, redir_template_records)

    __init__.__doc__ = _DC_INIT_DOC + """
        :raises: InvalidTemplate: If either provider_id and service_id are missing, or if the template cannot be read.
"""

    def apply_template(self, zone_records, domain, host, params,
                       group_ids=None, qs=None, sig=None, key=None,
                       ignore_signature=False, multi_aware=False,
                       unique_id=None):
        """
        Will apply the template to the zone, with the pre-draft-05 (legacy)
        behaviour.  Deprecated: use DomainConnectV2.apply_template.

        There is no apply mode and no syncBlock check (4.x): a template with
        syncPubKeyDomain always requires a valid signature, unless
        ignore_signature is set.  Arguments as DomainConnectV2.apply_template.

        :return: A tuple containing three values:
            - new_records: The new records to be added to the zone
            - deleted_records: The records that should be deleted from the zone (flagged '_delete' or '_replace')
            - final_records: All records that would be in the zone
        :rtype: tuple
            - elements: list, list, list

        :raises: InvalidTemplate: If templateSpecVersion is present and not supported (only 1 is).
        :raises: InvalidTemplate: If the template or one of its records lists in "crit" a
            name that is present and not one of the draft-05 names.
        :raises: HostRequired: If the template requires a host and none is given.
        :raises: InvalidTemplate: If a signature is verified and syncPubKeyDomain is not a
            valid dc-pubkey-domain (#80).
        :raises: InvalidSignature: If the signature is required and not valid.
        """
        check_template_spec_version(self.data)
        check_template_crit(self.data, frozenset())

        # Domain and host should be lower cased
        domain = domain.lower()
        if host:
            host = host.lower()

        # If the template requires a host, return
        if ('hostRequired' in self.data and
            self.data['hostRequired'] and
            not host):
            raise HostRequired('Template requires a host name')

        # See if the template requires a signature
        if ('syncPubKeyDomain' in self.data and
            self.data['syncPubKeyDomain']):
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
        return _process_records(copy.deepcopy(self.data['records']), zone_records,
                                domain, host, params, group_ids,
                                multi_aware, multi_instance,
                                self.provider_id, self.service_id, unique_id,
                                self._redir_template_records, False)


class DomainConnectV2(_DomainConnectBase):
    """
    Applies a template to a zone following draft-ietf-dconn-domainconnect-05
    (#130).  apply_template returns an ApplyResult.
    """

    def __init__(self,
                 provider_id=None,  # Provider ID (required if not using a template)
                 service_id=None,  # Service ID (required if not using a template)
                 template_path=None,  # Path to template directory
                 template=None,  # Template data (if not using a file-based template)
                 redir_template_records=None,  # Redirect template records
                 ttl_policy=None,  # Optional TTL policy (D3, #72)
                 understood_extensions=None):  # extension names understood for "crit"
        self.ttl_policy = check_ttl_policy(ttl_policy)
        self.understood_extensions = check_understood_extensions(understood_extensions)
        super(DomainConnectV2, self).__init__(provider_id, service_id, template_path,
                                              template, redir_template_records)

    __init__.__doc__ = _DC_INIT_DOC + """
        :param ttl_policy: Optional TTL policy (decision D3, #72), passed on by
            apply_template to process_records_v2: {'min': int, 'max': int} (either
            may be left out) or {'raster': [int, ...]}.
        :type ttl_policy: dict or None

        :param understood_extensions: Extension names (e.g. "vnd.example.foo") the caller
            implements, in addition to the draft-05 template properties and record fields,
            for "crit" (draft-05 §6.1.1, §6.2.1, #63); stored as the frozenset
            self.understood_extensions.  Any iterable of str; default None (none).
        :type understood_extensions: iterable of str

        :raises: ValueError: If ttl_policy or understood_extensions is invalid.
        :raises: InvalidTemplate: If either provider_id and service_id are missing, or if the template cannot be read.
"""

    def apply_template(self, zone_records, domain, host, params,
                        group_ids=None, qs=None, sig=None, key=None,
                        ignore_signature=False, multi_aware=False,
                        unique_id=None, mode=APPLY_MODE_SYNC):
        """
        Will apply the template to the zone.

        Draft-05: uses the ttl_policy and understood_extensions given to the
        constructor.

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
            are replaced; other groups stay.  With several previous instances
            the apply is a new instance and all of them are removed entirely
            (#130).  '' ids count as not supplied.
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
            If None, a uuid is generated.  Group re-apply (#67, both
            APIs): if exactly one previous instance of the template exists on
            the host, its id is kept and unique_id (or the generated uuid) is
            not used.
        :type unique_id: str

        :param mode: The Domain Connect flow of this apply (optional): "sync" (default) or
            "async".  In "sync" a template with syncBlock true is refused and a template with
            syncPubKeyDomain requires a valid signature.  In "async" syncBlock is ignored and
            a signature is not required; if sig or key is passed, both must be present and
            the signature must verify.  ignore_signature applies in both modes.
        :type mode: str

        :return: The created, deleted and changed records and the final
            zone (see domainconnectzone.result.ApplyResult).
        :rtype: ApplyResult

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
        :raises: InvalidData: If a zone record 'id' is not a str or not unique (#130).
        :raises: InvalidGroupId: If group_ids is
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
        return process_records_v2(copy.deepcopy(self.data['records']), zone_records,
                                  domain, host, params, group_ids,
                                  multi_aware, multi_instance,
                                  self.provider_id, self.service_id, unique_id,
                                  redirect_records=self._redir_template_records,
                                  ttl_policy=self.ttl_policy,
                                  understood_extensions=self.understood_extensions)
