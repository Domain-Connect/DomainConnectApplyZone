import re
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


def is_valid_underscore_label(label):
    """ dc-underscore-label (draft-05 §3, RFC 8552), at most 63 octets. """
    raise NotImplementedError


def is_valid_domain_name(name):
    """ domain-name (draft-05 §3, RFC 5890 IDN), #80. """
    raise NotImplementedError


def is_valid_pubkey_domain(name):
    """ dc-pubkey-domain (draft-05 §3), syncPubKeyDomain, #80. """
    raise NotImplementedError


def is_valid_host_list(value):
    """ dc-host-list (draft-05 §3), syncRedirectDomain, #80. """
    raise NotImplementedError
