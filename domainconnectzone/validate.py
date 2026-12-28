import ipaddress
import re
import idna
import validators


def is_valid_pointsTo_ip(input, version):
    """
    Validates that the input is a plain IP address in text form (version 4 or
    6).  A prefix length, a number, a short form such as "192.0.2", white space
    and an IPv6 zone index are not allowed (#158).
    """
    if not isinstance(input, str) or '%' in input:
        return False
    try:
        return ipaddress.ip_address(input).version == version
    except ValueError:
        return False


def is_valid_pointsTo_host(hostname):
    """
    Validates that the pointsTo/target field is a valid host name
    (see is_valid_record_name; one trailing dot allowed, no wildcard).
    """
    return is_valid_record_name(hostname, trailing_dot=True)


def is_valid_host_other(input):
    """
    Validates a host value (A, AAAA, MX, TXT, SPFM, REDIR and custom types):
    empty or "@", or a record name with an optional leftmost wildcard label.
    """
    if not input or input == '@':
        return True
    return is_valid_record_name(input, wildcard=True)


def is_valid_host_cname_or_ns(input):
    """
    Validates a CNAME or NS host value: a record name with an optional
    leftmost wildcard label.
    """
    return is_valid_record_name(input, wildcard=True)


def is_valid_host_srv(input):
    """Validates the SRV owner name ("_proto[.name]")."""
    return is_valid_record_name(input)


def is_valid_name_srv(input):
    """Validates the SRV name field: "@" (the apex) or a record name."""
    if input == "@":
        return True # APEX is allowed as a name in SRV
    return is_valid_record_name(input)


def is_valid_target_redir(input):
    return validators.url(input) is True


# C0 (except TAB, which is white space in presentation format), DEL and C1
_CONTROL_CHARACTER_RE = re.compile(r'[\x00-\x08\x0a-\x1f\x7f-\x9f]')


def has_control_characters(value):
    """
    Returns True if value contains a control character other than TAB, such as
    a line break.  Not allowed in the data of custom record types (#159).
    """
    return bool(_CONTROL_CHARACTER_RE.search(value))


def is_custom_record_type(type_str):
    """
    Validates that type_str conforms to the dc-record-type syntax for record
    types that are not one of the named core types (A, AAAA, CNAME, MX, TXT,
    SRV, SPFM, NS, REDIR301, REDIR302).

    Accepts:
      - "TYPE" followed by one or more decimal digits (RFC 3597 unknown type)
      - Any IANA-registered RR type name: 1 or more characters from
        ALPHA / DIGIT / "-"

    :param type_str: The record type string to validate.
    :type type_str: str
    :return: True if valid, False otherwise.
    :rtype: bool
    """
    if not type_str:
        return False
    import re
    if re.match(r'^TYPE\d+$', type_str, re.IGNORECASE):
        return True
    if re.match(r'^[A-Z0-9][A-Z0-9-]*$', type_str, re.IGNORECASE):
        return True
    return False



# ---------------------------------------------------------------------------
# Domain names (draft-05 Section 3, #80): domain-name, dc-underscore-label,
# dc-pubkey-domain (syncPubKeyDomain) and dc-host-list (syncRedirectDomain).
# ---------------------------------------------------------------------------

# dc-underscore-label (draft-05 Section 3, RFC 8552): "_" followed by letters, digits
# or hyphens, at most 63 octets in total.  Shared with sigutil (key label, #83).
UNDERSCORE_LABEL_RE = re.compile(r'_[A-Za-z0-9-]{1,62}\Z')

# An LDH label: letters, digits and hyphens, 1-63 octets, no hyphen at either end.
_LDH_LABEL_RE = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z')

_ALL_DIGITS_RE = re.compile(r'[0-9]+\Z')

#: Longest domain name in A-label form, without a trailing dot (RFC 1035
#: Section 2.3.4: 255 octets on the wire).
MAX_NAME_OCTETS = 253


def is_valid_underscore_label(label):
    """
    Returns True if label is a dc-underscore-label (draft-05 Section 3, RFC 8552):
    "_" followed by one or more letters, digits or hyphens, at most 63 octets.
    """
    return isinstance(label, str) and bool(UNDERSCORE_LABEL_RE.match(label))


def _domain_name_alabels(name):
    """
    Returns the labels of name in A-label (ASCII) form, or None if name is not
    a sequence of valid labels.  Each label is an NR-LDH label (ASCII uppercase
    allowed), a valid A-label ("xn--", decoded and checked), or a U-label valid
    under IDNA2008 (RFC 5891; strict, no UTS46 mapping, so uppercase non-ASCII
    letters are rejected).  Every label must be 1-63 octets in A-label form.
    No empty label, so no leading, trailing or double dot.
    """
    if not isinstance(name, str) or not name:
        return None
    alabels = []
    for label in name.split('.'):
        if not label:
            return None
        if all(ord(c) < 128 for c in label):
            if not _LDH_LABEL_RE.match(label):
                return None
            if label[2:4] == '--':
                # Reserved LDH label: only a valid A-label is allowed (RFC 5890)
                if label[:4].lower() != 'xn--':
                    return None
                try:
                    if idna.alabel(idna.ulabel(label)).decode('ascii') != label.lower():
                        return None
                except (idna.IDNAError, UnicodeError, ValueError):
                    return None
            alabels.append(label)
        else:
            try:
                alabels.append(idna.alabel(label).decode('ascii'))
            except (idna.IDNAError, UnicodeError, ValueError):
                return None
    return alabels


def is_valid_domain_name(name):
    """
    Returns True if name is a domain-name as accepted by this library
    (draft-05 Section 3, RFC 5890 Internationalized Domain Name; #80):

    - labels are NR-LDH labels, A-labels or U-labels, validated per IDNA2008
      (strict, no UTS46 mapping); no underscore;
    - at least two labels, and the last label is not all digits;
    - no trailing dot;
    - labels 1-63 octets and the name at most 253 octets, in A-label form.

    The name is not converted: callers keep the form they were given.
    """
    labels = _domain_name_alabels(name)
    if labels is None or len(labels) < 2:
        return False
    if _ALL_DIGITS_RE.match(labels[-1]):
        return False
    return len('.'.join(labels)) <= MAX_NAME_OCTETS


def is_valid_pubkey_domain(name):
    """
    Returns True if name is a dc-pubkey-domain (draft-05 Section 3), the value of
    syncPubKeyDomain: zero or more leading dc-underscore-labels followed by a
    domain-name (see is_valid_domain_name).  The underscore labels count
    towards the 253-octet limit (A-label form).
    """
    if not isinstance(name, str):
        return False
    labels = name.split('.')
    prefix = []
    while labels and labels[0].startswith('_'):
        prefix.append(labels.pop(0))
    if not all(is_valid_underscore_label(label) for label in prefix):
        return False
    rest = '.'.join(labels)
    if not is_valid_domain_name(rest):
        return False
    return len('.'.join(prefix + _domain_name_alabels(rest))) <= MAX_NAME_OCTETS


def is_valid_host_list(value):
    """
    Returns True if value is a dc-host-list (draft-05 Section 3), the value of
    syncRedirectDomain: domain-name *( *SP "," *SP domain-name ).  Only spaces
    (0x20) may surround a comma; no leading or trailing whitespace and no empty
    element, so "" is not a valid list.
    """
    if not isinstance(value, str):
        return False
    return all(is_valid_domain_name(dom) for dom in re.split(r' *, *', value))


# ---------------------------------------------------------------------------
# SRV protocol / service (draft-05 Section 3, Section 6.2, issue #70)
# ---------------------------------------------------------------------------

# dc-srv-protocol = "_tcp" / "_udp" / "_sctp" / "_dccp" (case-insensitive).
SRV_PROTOCOLS = ('tcp', 'udp', 'sctp', 'dccp')

# RFC 6335 Section 5.1 service name: 1-15 letters, digits and hyphens, at least one
# letter, no hyphen at either end and no two hyphens in a row.
_SRV_SERVICE_NAME_RE = re.compile(
    r'(?=[A-Za-z0-9-]{1,15}\Z)(?=[0-9-]*[A-Za-z])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\Z')


def is_valid_srv_protocol(value, allow_no_underscore=False):
    """
    Returns True if value is a dc-srv-protocol (draft-05 Section 3): "_tcp", "_udp",
    "_sctp" or "_dccp", case-insensitive.  With allow_no_underscore (legacy
    leniency, #70 Q1) the same names without the leading "_" are accepted too.
    """
    if not isinstance(value, str):
        return False
    name = value.lower()
    if name.startswith('_'):
        name = name[1:]
    elif not allow_no_underscore:
        return False
    return name in SRV_PROTOCOLS


def is_valid_srv_service(value):
    """
    Returns True if value is a dc-srv-service (draft-05 Section 3, a
    dc-underscore-label) whose part after "_" is an RFC 6335 service name
    (#70 Q3): 1-15 letters, digits or hyphens, at least one letter, no
    leading, trailing or double hyphen.  Case-insensitive.
    """
    return (isinstance(value, str) and value.startswith('_')
            and bool(_SRV_SERVICE_NAME_RE.match(value[1:])))


# ---------------------------------------------------------------------------
# Record names (draft-05 Section 3, #79, decision D6): host/name, pointsTo, target.
# ---------------------------------------------------------------------------

# A label that contains "_" keeps the rule used before #79: letters, digits,
# "_" and "-", 1-63 octets, no hyphen at either end (Q1 a, Q11 d).
_UNDERSCORE_CONTAINING_LABEL_RE = re.compile(r'(?!-)[A-Za-z0-9_-]{1,63}(?<!-)\Z')


def _record_label_alabel(label):
    """
    Returns the A-label (ASCII) form of one record-name label, or None if the
    label is not valid.  A label containing "_" keeps the pre-#79 rule; any
    other label must be an NR-LDH label, a valid A-label or an IDNA2008
    U-label (_domain_name_alabels).  The label is expected lowercased.
    """
    if '_' in label:
        return label if _UNDERSCORE_CONTAINING_LABEL_RE.match(label) else None
    alabels = _domain_name_alabels(label)
    return alabels[0] if alabels and len(alabels) == 1 else None


def is_valid_record_name(name, wildcard=False, trailing_dot=False):
    """
    Returns True if name is valid in a record name field (#79, D6): host/name
    after substitution, pointsTo, SRV target and name.

    - The name is lowercased first (Q2); no other mapping.
    - Every label is an NR-LDH label, a valid "xn--" A-label or an IDNA2008
      U-label; a label containing "_" may hold letters, digits, "_" and "-"
      (no hyphen at either end).
    - Labels are 1-63 octets and the name at most 253 octets, both in A-label
      form (without the trailing dot).
    - wildcard: "*" is allowed as the leftmost label (or alone).
    - trailing_dot: one trailing "." is allowed.
    - Single labels and all-digit last labels are allowed (no whole-name
      rule, unlike is_valid_domain_name).

    The name is not converted: callers keep the form they were given.
    """
    if not isinstance(name, str) or not name:
        return False
    name = name.lower()
    if trailing_dot and name.endswith('.'):
        name = name[:-1]
    labels = name.split('.')
    prefix = []
    if wildcard and labels[0] == '*':
        prefix = ['*']
        labels = labels[1:]
        if not labels:
            return True
    alabels = []
    for label in labels:
        alabel = _record_label_alabel(label)
        if alabel is None:
            return False
        alabels.append(alabel)
    return len('.'.join(prefix + alabels)) <= MAX_NAME_OCTETS


def domain_name_key(name):
    """
    Returns the form in which names are compared (#79, D6, Q4): lowercased,
    and every label with a non-ASCII character converted to its A-label, so
    "bücher" and "xn--bcher-kva" compare equal.  A label that cannot be
    converted stays lowercased.  Non-string values are returned unchanged.
    """
    if not isinstance(name, str):
        return name
    out = []
    for label in name.lower().split('.'):
        if any(ord(c) > 127 for c in label):
            try:
                label = idna.alabel(label).decode('ascii')
            except (idna.IDNAError, UnicodeError, ValueError):
                # Not convertible: compare the lowercased label as is.
                pass
        out.append(label)
    return '.'.join(out)


def _name_key(name):
    """Comparison key of a zone-relative DNS name: validate.domain_name_key
    (#79, D6: lowercased, U-labels as A-labels)."""
    return domain_name_key(str(name))


def _same_name(a, b):
    """True if two owner names are the same name (#79, D6: compared in
    normalised form, so a U-label equals its A-label)."""
    return domain_name_key(a) == domain_name_key(b)


# ---------------------------------------------------------------------------
# Template definition syntax (draft-05 Section 3, Section 6.1, Section 6.2, Section 9.1.2; issue #81).
# Used by DomainConnectTemplates.validate_template.
# ---------------------------------------------------------------------------

# dc-id = 1*63( ALPHA / DIGIT / "-" / "_" / "." ): providerId, serviceId, groupId
_DC_ID_RE = re.compile(r'[A-Za-z0-9._-]{1,63}\Z')

# dc-template-property / dc-record-field:
#   dc-unprefixed-property = ( ALPHA / DIGIT ) *( ALPHA / DIGIT )
#   dc-vnd-property        = "vnd." 1*ALPHA *( "." 1*ALPHA )
_PROPERTY_NAME_RE = re.compile(r'(?:[A-Za-z0-9]+|vnd\.[A-Za-z]+(?:\.[A-Za-z]+)*)\Z')

# dc-type-name = "A" / ( UALPHA *( UALPHA / DIGIT / "-" ) ( UALPHA / DIGIT ) ),
# not of the reserved forms "TYPE"<n> / "CLASS"<n>; dc-rfc3597-type = "TYPE" 1*DIGIT
_TYPE_NAME_RE = re.compile(r'(?:A|[A-Z][A-Z0-9-]*[A-Z0-9])\Z')
_TYPE_RFC3597_RE = re.compile(r'TYPE[0-9]+\Z')
_CLASS_N_RE = re.compile(r'CLASS[0-9]+\Z')

# dc-conflict-prefix, as decided in #81 (Q4): non-empty printable ASCII
# including space (%x20-7E); "%" is a literal character (never substituted).
_CONFLICT_PREFIX_RE = re.compile(r'[\x20-\x7e]+\Z')

#: dc-predefined-param (draft-05 Section 3): apply parameter names a template
#: variable must not be named after (Section 9.1.2), except the built-in variables
#: "domain" and "host".  Compared case-insensitively (#81, Q2).
DC_PREDEFINED_PARAMS = frozenset([
    'providerId', 'serviceId', 'domain', 'host', 'redirect_uri', 'state',
    'providerName', 'serviceName', 'groupId', 'sig', 'key', 'crit',
    'client_id', 'response_type', 'scope',
])
_RESERVED_VARIABLE_NAMES_LOWER = frozenset(n.lower() for n in DC_PREDEFINED_PARAMS)
_BUILTIN_VARIABLE_NAMES = ('domain', 'host', 'fqdn')


def is_valid_dc_id(value):
    """
    Returns True if value is a dc-id (draft-05 Section 3): a string of 1-63 letters,
    digits, "-", "_" or ".".
    """
    return isinstance(value, str) and bool(_DC_ID_RE.match(value))


def is_valid_property_name(name):
    """
    Returns True if name is a dc-template-property / dc-record-field
    (draft-05 Section 3, Section 6.1.1, Section 6.2.1): letters and digits only, or "vnd." followed
    by dot-separated labels of letters.
    """
    return isinstance(name, str) and bool(_PROPERTY_NAME_RE.match(name))


def is_valid_record_type(value):
    """
    Returns True if value is a dc-record-type (draft-05 Section 3): an uppercase RR
    TYPE mnemonic ("A", or [A-Z][A-Z0-9-]*[A-Z0-9]) that is not "CLASS"<n>, or
    the RFC 3597 form "TYPE"<n>.  Case-sensitive.
    """
    if not isinstance(value, str):
        return False
    if _TYPE_RFC3597_RE.match(value):
        return True
    return bool(_TYPE_NAME_RE.match(value)) and not _CLASS_N_RE.match(value)


def _is_unicode_assignable(char):
    """
    Unicode Assignable code point (RFC 9839 Section 4.3): not a surrogate, not a
    noncharacter, not a C0 control other than TAB, LF and CR, not DEL and
    not a C1 control.
    """
    o = ord(char)
    if o < 0x20:
        return char in '\t\n\r'
    if 0x7f <= o <= 0x9f:
        return False
    if 0xd800 <= o <= 0xdfff:
        return False
    if 0xfdd0 <= o <= 0xfdef or (o & 0xfffe) == 0xfffe:
        return False
    return True


def is_valid_assignable_text(value, min_length, max_length):
    """
    Returns True if value is a string of min_length..max_length Unicode
    Assignable code points (draft-05 Section 3 dc-display-name: 1-255,
    dc-description-text: 0-2048).  Lengths count code points.
    """
    return (isinstance(value, str) and min_length <= len(value) <= max_length
            and all(_is_unicode_assignable(c) for c in value))


def is_valid_dc_version(value):
    """
    Returns True if value is a dc-version (draft-05 Section 3): a JSON integer >= 1
    (not a boolean, float or string).
    """
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def is_valid_https_uri(value):
    """
    Returns True if value is a valid URI with scheme "https" (draft-05 Section 6.1
    logoUrl).  The scheme is case-insensitive (RFC 3986 Section 3.1).
    """
    return (isinstance(value, str) and value[:8].lower() == 'https://'
            and validators.url(value) is True)


def is_valid_conflict_prefix(value):
    """
    Returns True if value is a txtConflictMatchingPrefix as decided in #81
    (Q4): a non-empty string of printable ASCII characters including space.
    """
    return isinstance(value, str) and bool(_CONFLICT_PREFIX_RE.match(value))


def is_reserved_variable_name(name):
    """
    Returns True if a template variable name collides with a reserved apply
    parameter name (draft-05 Section 9.1.2; dc-predefined-param, compared
    case-insensitively, #81 Q2).  The built-in variables "domain", "host" and
    "fqdn" (exact case) are not reserved.  Names beginning with "dc." or
    "vnd." cannot occur: a variable-name has no ".".
    """
    if name in _BUILTIN_VARIABLE_NAMES:
        return False
    return name.lower() in _RESERVED_VARIABLE_NAMES_LOWER


def _is_plain_int(value):
    return isinstance(value, int) and not isinstance(value, bool)
