import re

import dns.resolver

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.backends import default_backend

from base64 import b64decode, b64encode

from domainconnectzone.validate import UNDERSCORE_LABEL_RE

from dns.exception import (
    DNSException
)

# dc-key-label (draft-05 Section 3): an LDH label (1-63 octets, no hyphen at either
# end; xn-- A-labels included) or an RFC 8552 underscore label ("_" followed
# by letters, digits or hyphens, at most 63 octets in total).
_LDH_LABEL = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z')
_UNDERSCORE_LABEL = UNDERSCORE_LABEL_RE

# dc-frag-index (draft-05 Section 6.4): plain ASCII digits only.
_FRAG_INDEX = re.compile(r'[0-9]+\Z')


def is_valid_key_label(key):
    """ Returns True if key is a valid dc-key-label (draft-05 Section 3): a single
    LDH label or an underscore label, at most 63 octets. """
    if not isinstance(key, str):
        return False
    return bool(_LDH_LABEL.match(key) or _UNDERSCORE_LABEL.match(key))


def _normalize_sig(signature):
    """ Undo the transport encoding of a sig value (draft-05 Section 8.3.4 step 7,
    decision D7). sig may be given raw (percent-encoded, as in the query
    string), percent-decoded, or form-decoded ('+' turned into a space). This
    is unambiguous because base64 contains neither '%' nor a space. Raises
    InvalidData on a malformed escape. """
    # Imported here: qsutil imports DomainConnectImpl, which imports sigutil.
    from domainconnectzone.qsutil import _percent_decode
    if isinstance(signature, bytes):
        signature = signature.decode('ascii')
    signature = _percent_decode(signature)
    return signature.replace(' ', '+')


def verify_sig(public_key, signature, data):
    """ Verifies an RSA PKCS#1 v1.5 / SHA-256 signature.

    :param public_key: The public key in PEM format (e.g. from get_publickey).
    :type public_key: str
    :param signature: The base64 sig value, given raw (percent-encoded),
        percent-decoded or form-decoded ('+' turned into a space). It must be
        standard base64 once decoded; any other character fails verification.
    :type signature: str or bytes
    :param data: The signed data: the query string exactly as received,
        without sig and key (see qsutil.qsfilter).
    :type data: str
    :return: True if the signature is valid, False on any failure, including
        a malformed sig or public key.
    :rtype: bool
    """
    try:
        pk = serialization.load_pem_public_key(
            public_key.encode(),
            backend=default_backend()
        )

        sig_bytes = b64decode(_normalize_sig(signature), validate=True)
        pk.verify(sig_bytes, data.encode(), padding.PKCS1v15(), hashes.SHA256())

    except Exception:
        return False

    return True

def generate_sig(private_key, data):
    """ Generates a signature on the passed in data """

    pk = serialization.load_pem_private_key(
        private_key.encode(),
        password=None,
        backend=default_backend()
        )

    sig = pk.sign(
        data.encode(),
        padding.PKCS1v15(),
        hashes.SHA256()
    )

    return b64encode(sig)


def get_publickey(domain):
        """ Gets a public key from DNS (draft-05 Section 6.4).

        Reads the TXT records of *domain* (``<key>.<syncPubKeyDomain>``). The
        character-strings of each record are concatenated; each record is a
        comma-separated list of ``p=<index>``, ``d=<data>`` and optional
        ``a=RS256`` / ``t=x509``. The ``d`` values are joined in ascending
        order of ``p``, with only surrounding whitespace stripped. A record
        that does not have both ``p`` and ``d`` is not a key record and is
        ignored, whatever else it contains (#163). Unknown keys are ignored.

        :param domain: The name to query.
        :type domain: str
        :return: The public key in PEM format, or None if the lookup fails,
            there is no key record, a
            ``p`` is not plain digits or appears twice, a record is not valid
            UTF-8, or ``a``/``t`` of a key record has another value.
        :rtype: str or None
        """
        segments = {}

        pembits = ''

        try:
            records = dns.resolver.resolve(domain, 'TXT') # Get all text records
            record_strings = []
            for record in records:
                # A TXT record longer than 255 octets is split into several
                # character-strings, which are concatenated (draft-05 Section 6.4).
                try:
                    text = b''.join(record.strings).decode('utf-8')
                except UnicodeDecodeError:
                    return None
                record_strings.append(text)
                pairs = text.split(',')
                # Only a record with both p and d is a key record; any other
                # TXT record at this name is ignored (#163).
                if not (any(kv.startswith('p=') for kv in pairs) and
                        any(kv.startswith('d=') for kv in pairs)):
                    continue
                for kv in pairs:
                    if kv.startswith('p='):
                        if not _FRAG_INDEX.match(kv[2:]):
                            return None
                        index = int(kv[2:])
                    elif kv.startswith('d='):
                        indexData = kv[2:]
                    elif kv.startswith('a=') and kv != 'a=RS256':
                        return None
                    elif kv.startswith('t=') and kv != 't=x509':
                        return None

                # Fragment indices must be distinct (draft-05 Section 6.4).
                if index in segments:
                    return None
                segments[index] = indexData

            if not segments:
                return None

            keys = segments.keys()
            keys = sorted(keys)

            # Concatenate all of the key segments (draft-05 Section 6.4). Each d value
            # is taken as given; only surrounding whitespace is removed (#88).
            for key in keys:
                pembits = pembits + segments[key].strip()

            return '-----BEGIN PUBLIC KEY-----\n' + pembits + '\n-----END PUBLIC KEY-----\n'
        except DNSException:
            return None
