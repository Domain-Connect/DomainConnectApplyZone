import re
import idna
import validators

import IPy


def is_valid_pointsTo_ip(input, version):
    """ 
    Validates that the input is an IP address (version 4 or 6)
    """
    try:
        ip = IPy.IP(input)
    except:
        return False

    if ip.version() == version and ip.len() == 1:
        return True

    return False


def is_valid_pointsTo_host(hostname):
    """ 
    Validates that the pointsTo/Target field is a valid hostname
    """
    if len(hostname) > 253:
        return False
    if len(hostname) >= 1 and hostname[-1] == ".":
        hostname = hostname[:-1] # strip exactly one dot from the right, if present
    allowed = re.compile(r"(?!-)[A-Z\d_-]{1,63}(?<!-)$", re.IGNORECASE)
    return all(allowed.match(x) for x in hostname.split("."))

def _strip_wildcard_prefix(input):
    """
    If input starts with a wildcard label ('*.' or is exactly '*'), strip it
    and return (True, remainder).  Wildcard is only valid as the leftmost label.
    Returns (False, input) when no wildcard prefix is present.
    """
    if input == '*':
        return True, ''
    if input.startswith('*.'):
        return True, input[2:]
    return False, input


def is_valid_host_other(input):
    if not input or input == '@' or input == '':
        return True

    if len(input) > 253:
        return False

    has_wildcard, remainder = _strip_wildcard_prefix(input)
    if has_wildcard:
        if not remainder:
            return True  # bare '*' is valid
        input = remainder

    allowed = re.compile(r"(?!-)[A-Z\d_-]{1,63}(?<!-)$", re.IGNORECASE)
    return all(allowed.match(x) for x in input.split("."))


def is_valid_host_cname_or_ns(input):
    """
    Will validate the input as a valid host value for a cname
    """
    if len(input) > 253:
        return False

    has_wildcard, remainder = _strip_wildcard_prefix(input)
    if has_wildcard:
        if not remainder:
            return True  # bare '*' is valid
        input = remainder

    allowed = re.compile(r"(?!-)[A-Z\d_-]{1,63}(?<!-)$", re.IGNORECASE)
    return all(allowed.match(x) for x in input.split("."))


def is_valid_host_srv(input):
    if len(input) > 253:
        return False

    allowed = re.compile(r"(?!-)[A-Z\d_-]{1,63}(?<!-)$", re.IGNORECASE)
    return all(allowed.match(x) for x in input.split("."))


def is_valid_name_srv(input):
    if input == "@":
        return True # APEX is allowed as a name in SRV
    allowed = re.compile(r"(?!-)[A-Z\d_-]{1,63}(?<!-)$", re.IGNORECASE)
    return all(allowed.match(x) for x in input.split("."))


def is_valid_target_redir(input):
    return validators.url(input) is True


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
# Domain names (draft-05 §3, #80): domain-name, dc-underscore-label,
# dc-pubkey-domain (syncPubKeyDomain) and dc-host-list (syncRedirectDomain).
# ---------------------------------------------------------------------------

# dc-underscore-label (draft-05 §3, RFC 8552): "_" followed by letters, digits
# or hyphens, at most 63 octets in total.  Shared with sigutil (key label, #83).
UNDERSCORE_LABEL_RE = re.compile(r'_[A-Za-z0-9-]{1,62}\Z')

# An LDH label: letters, digits and hyphens, 1-63 octets, no hyphen at either end.
_LDH_LABEL_RE = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z')

_ALL_DIGITS_RE = re.compile(r'[0-9]+\Z')

_MAX_NAME_OCTETS = 253


def is_valid_underscore_label(label):
    """
    Returns True if label is a dc-underscore-label (draft-05 §3, RFC 8552):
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
    (draft-05 §3, RFC 5890 Internationalized Domain Name; #80):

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
    return len('.'.join(labels)) <= _MAX_NAME_OCTETS


def is_valid_pubkey_domain(name):
    """
    Returns True if name is a dc-pubkey-domain (draft-05 §3), the value of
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
    return len('.'.join(prefix + _domain_name_alabels(rest))) <= _MAX_NAME_OCTETS


def is_valid_host_list(value):
    """
    Returns True if value is a dc-host-list (draft-05 §3), the value of
    syncRedirectDomain: domain-name *( *SP "," *SP domain-name ).  Only spaces
    (0x20) may surround a comma; no leading or trailing whitespace and no empty
    element, so "" is not a valid list.
    """
    if not isinstance(value, str):
        return False
    return all(is_valid_domain_name(dom) for dom in re.split(r' *, *', value))


# ---------------------------------------------------------------------------
# SRV protocol / service (draft-05 §3, §6.2, issue #70)
# ---------------------------------------------------------------------------

# dc-srv-protocol = "_tcp" / "_udp" / "_sctp" / "_dccp" (case-insensitive).
SRV_PROTOCOLS = ('tcp', 'udp', 'sctp', 'dccp')

# RFC 6335 §5.1 service name: 1-15 letters, digits and hyphens, at least one
# letter, no hyphen at either end and no two hyphens in a row.
_SRV_SERVICE_NAME_RE = re.compile(
    r'(?=[A-Za-z0-9-]{1,15}\Z)(?=[0-9-]*[A-Za-z])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\Z')


def is_valid_srv_protocol(value, allow_no_underscore=False):
    """
    Returns True if value is a dc-srv-protocol (draft-05 §3): "_tcp", "_udp",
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
    Returns True if value is a dc-srv-service (draft-05 §3, a
    dc-underscore-label) whose part after "_" is an RFC 6335 service name
    (#70 Q3): 1-15 letters, digits or hyphens, at least one letter, no
    leading, trailing or double hyphen.  Case-insensitive.
    """
    return (isinstance(value, str) and value.startswith('_')
            and bool(_SRV_SERVICE_NAME_RE.match(value[1:])))
