"""
Query-string helpers for the Domain Connect flows (draft-05 Section 8.3.2, Section 8.3.4).

Encoding contract (decision D7, issue #84):

* ``qs2dict`` percent-decodes parameter names and values per RFC 3986 and
  UTF-8. ``+`` is *not* a space; it stays a literal plus, so a space must be
  sent as ``%20``. A ``%`` that is not followed by two hex digits, or decoded
  bytes that are not valid UTF-8, raise ``InvalidData``.
* ``qsfilter`` works on the raw string: kept parameters are returned exactly
  as received, never decoded or re-encoded. Its result is the signing input
  that ``DomainConnect.verify_sig`` expects as ``qs``.
* Both split a parameter on the first ``=`` only, and both compare the
  *decoded* parameter name with ``filter_items``.
* ``_split_signed_query_string`` splits a full received query string into
  the signing input (``qsfilter(qs, ['sig', 'key'])``), the raw ``sig`` value
  and the decoded ``key`` value; ``domainconnectzone.v2.DomainConnect`` uses
  it (issue #130).
"""
import re

from domainconnectzone.exceptions import InvalidData, InvalidSignature

_MALFORMED_ESCAPE = re.compile(r'%(?![0-9A-Fa-f]{2})')
_ESCAPE = re.compile(r'%([0-9A-Fa-f]{2})')


def _percent_decode(text):
    """
    Strict RFC 3986 percent-decoding to a UTF-8 string. '+' is left as is.
    Raises InvalidData on a malformed escape or on bytes that are not UTF-8.
    """
    if '%' not in text:
        return text
    if _MALFORMED_ESCAPE.search(text):
        raise InvalidData("Malformed percent-encoding in query string: {}".format(text))
    raw = bytearray()
    pos = 0
    for match in _ESCAPE.finditer(text):
        raw += text[pos:match.start()].encode('utf-8')
        raw.append(int(match.group(1), 16))
        pos = match.end()
    raw += text[pos:].encode('utf-8')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        raise InvalidData("Percent-encoded data is not valid UTF-8 in query string: {}"
                          .format(text))


def qs2dict(qs, filter_items=[]):
    """
    Parse a query string of the form a=1&b=2 into a dictionary of the form
    {'a': '1', 'b': '2'}, leaving out every parameter whose name is in
    filter_items.

    Names and values are percent-decoded per RFC 3986 (UTF-8); '+' stays a
    literal plus. A parameter is split on its first '=' only, so a value may
    contain '='. Parameters without '=' are ignored; a name given twice keeps
    the last value. filter_items is compared with the decoded name.

    :param qs: The query string, without the leading '?'.
    :type qs: str
    :param filter_items: Names of the parameters to leave out.
    :type filter_items: list of str
    :return: The decoded parameters.
    :rtype: dict
    :raises: InvalidData: If a name or value contains a '%' that is not
        followed by two hex digits, or percent-encoded bytes that are not
        valid UTF-8.
    """
    result = {}
    for param in qs.split('&'):
        if '=' in param:
            k, v = param.split('=', 1)
            k = _percent_decode(k)
            v = _percent_decode(v)

            if k not in filter_items:
                result[k] = v

    return result


def qsfilter(qs, filter_items=[]):
    """
    Remove every parameter whose name is in filter_items from a query string
    and return the rest as a string. For example, qsfilter('a=1&b=2&c=3',
    ['b']) returns 'a=1&c=3'.

    The kept parameters are returned exactly as received: nothing is decoded
    or re-encoded. The result is therefore the signing input of draft-05
    Section 8.3.4 (the received query string minus sig and key) that verify_sig
    expects as qs.

    A parameter is split on its first '=' only. Only the name is
    percent-decoded, for the comparison with filter_items; a malformed escape
    in a name raises InvalidData. Values are never decoded. Parameters without
    '=' are kept.

    :param qs: The query string, without the leading '?'.
    :type qs: str
    :param filter_items: Names of the parameters to leave out.
    :type filter_items: list of str
    :return: The remaining query string.
    :rtype: str
    :raises: InvalidData: If a name contains a malformed escape.
    """
    result = []
    for param in qs.split('&'):
        if '=' in param:
            k = _percent_decode(param.split('=', 1)[0])

            if k not in filter_items:
                result.append(param)
        else:
            result.append(param)

    return '&'.join(result)


_SIGNATURE_PARAMS = ('sig', 'key')


def _split_signed_query_string(query_string):
    """
    Split a full received query string into (signed, sig, key).

    *signed* is the query string minus the sig and key parameters, exactly
    as received (qsfilter: draft-05 Section 8.3.4 step 6). *sig* is the raw
    value of the sig parameter (verify_sig accepts it raw or decoded); *key*
    is the percent-decoded value of the key parameter. Parameter names are
    compared after percent-decoding, as in qsfilter. A missing parameter
    gives None; None or '' as query_string gives ('', None, None).

    :raises: InvalidSignature: If sig or key appears more than once, or the
        key value has a malformed escape.
    :raises: InvalidData: If a parameter name has a malformed escape.
    """
    found = {}
    for param in (query_string or '').split('&'):
        if '=' not in param:
            continue
        name, value = param.split('=', 1)
        name = _percent_decode(name)
        if name in _SIGNATURE_PARAMS:
            if name in found:
                raise InvalidSignature('Parameter {} appears more than once'.format(name))
            found[name] = value
    key = found.get('key')
    if key is not None:
        try:
            key = _percent_decode(key)
        except InvalidData:
            raise InvalidSignature('Invalid key: ' + repr(key))
    return qsfilter(query_string or '', list(_SIGNATURE_PARAMS)), found.get('sig'), key
