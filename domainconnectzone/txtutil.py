"""
TXT data in presentation format (draft-05 Section 6.2, issue #133).

A template record's TXT ``data`` holds TXT-DATA (RFC 1035 Section 5.1) in
presentation format.  The library's zone-record model holds the decoded text
of a TXT record: its character-strings joined, without quotes and escapes
(decision Q1 a).  ``parse_txt_data`` converts the first into the second; it is
applied to the template data after variable substitution (Q3 a), in both APIs.
"""
from domainconnectzone.exceptions import InvalidData

# White space that separates quoted character-strings (RFC 1035 Section 5.1)
_TXT_WHITE_SPACE = ' \t\r\n'


def _decode_escape(value, i, out):
    """Decode the escape that starts with the backslash at value[i] into out
    (a bytearray); return the index after it.  ``\\DDD`` is one octet (at most
    255), ``\\X`` is the character X."""
    if i + 1 >= len(value):
        raise InvalidData('TXT data {!r}: a backslash at the end'.format(value))
    if value[i + 1].isdigit():
        digits = value[i + 1:i + 4]
        if len(digits) != 3 or not all(c in '0123456789' for c in digits):
            raise InvalidData('TXT data {!r}: "\\{}" is not a \\DDD escape'.format(
                value, digits))
        octet = int(digits)
        if octet > 255:
            raise InvalidData('TXT data {!r}: "\\{}" is above 255'.format(value, digits))
        out.append(octet)
        return i + 4
    out.extend(value[i + 1].encode('utf-8', 'surrogatepass'))
    return i + 2


def _to_text(value, out):
    try:
        return out.decode('utf-8')
    except UnicodeDecodeError:
        raise InvalidData('TXT data {!r} is not valid UTF-8 after decoding its '
                          'escapes'.format(value))


def parse_txt_data(value):
    """
    Decode TXT data in presentation format (draft-05 Section 6.2) to its text.

    - Quoted form: the value starts with ``"`` (white space before it is
      ignored).  It must be one or more quoted character-strings separated by
      white space; they are joined.  White space outside the quotes is ignored.
    - Unquoted form: any other value is one character-string, taken whole,
      white space included (Section 6.2 lets the quotes be omitted even if the
      value contains a space); a ``"`` inside it is a literal character.
    - In both forms ``\\X`` gives the character X and ``\\DDD`` the octet DDD;
      the resulting octets are decoded as UTF-8.  ``""`` and an empty value give
      the empty text; ``@`` stays ``@``.  No length limit, no splitting: the caller
      splits the text into strings of at most 255 octets.

    :param value: the TXT data, after variable substitution
    :type value: str
    :return: the decoded text
    :rtype: str
    :raises InvalidData: if the value is not a string, a quoted form is
        malformed (unbalanced quote, text after a closing quote, text between
        quoted strings), an escape is malformed (a backslash at the end,
        ``\\DDD`` with fewer than three digits or above 255), or the octets are
        not valid UTF-8
    """
    if not isinstance(value, str):
        raise InvalidData('TXT data {!r} is not a string'.format(value))
    out = bytearray()
    n = len(value)
    i = len(value) - len(value.lstrip(_TXT_WHITE_SPACE))
    if i >= n or value[i] != '"':
        # unquoted form: one character-string, the whole value
        i = 0
        while i < n:
            if value[i] == '\\':
                i = _decode_escape(value, i, out)
            else:
                out.extend(value[i].encode('utf-8', 'surrogatepass'))
                i += 1
        return _to_text(value, out)
    # quoted form: "..." *( white space "..." )
    while i < n:
        if value[i] in _TXT_WHITE_SPACE:
            i += 1
            continue
        if value[i] != '"':
            raise InvalidData('TXT data {!r}: text outside the quotes'.format(value))
        i += 1
        while True:
            if i >= n:
                raise InvalidData('TXT data {!r}: unbalanced quote'.format(value))
            c = value[i]
            if c == '"':
                i += 1
                break
            if c == '\\':
                i = _decode_escape(value, i, out)
            else:
                out.extend(c.encode('utf-8', 'surrogatepass'))
                i += 1
        if i < n and value[i] not in _TXT_WHITE_SPACE:
            raise InvalidData('TXT data {!r}: text after a closing quote'.format(value))
    return _to_text(value, out)
