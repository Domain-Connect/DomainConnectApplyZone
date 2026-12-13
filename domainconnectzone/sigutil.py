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

# dc-key-label (draft-05 §3): an LDH label (1-63 octets, no hyphen at either
# end; xn-- A-labels included) or an RFC 8552 underscore label ("_" followed
# by letters, digits or hyphens, at most 63 octets in total).
_LDH_LABEL = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z')
_UNDERSCORE_LABEL = UNDERSCORE_LABEL_RE

# dc-frag-index (draft-05 §6.4): plain ASCII digits only.
_FRAG_INDEX = re.compile(r'[0-9]+\Z')


def is_valid_key_label(key):
    """ Returns True if key is a valid dc-key-label (draft-05 §3): a single
    LDH label or an underscore label, at most 63 octets. """
    if not isinstance(key, str):
        return False
    return bool(_LDH_LABEL.match(key) or _UNDERSCORE_LABEL.match(key))


def _normalize_sig(signature):
    """ Undo the transport encoding of a sig value (draft-05 §8.3.4 step 7,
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
    """ Verifies a signature.

    signature is the base64 sig value, given raw (percent-encoded),
    percent-decoded or form-decoded; see _normalize_sig. It must be standard
    base64 once decoded; any other character fails verification. Returns
    False on any failure, including a malformed sig. """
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
        """ Gets a publickey from a zone """
        segments = {}

        pembits = ''

        try:
            records = dns.resolver.resolve(domain, 'TXT') # Get all text records
            record_strings = []
            for record in records:
                # A TXT record longer than 255 octets is split into several
                # character-strings, which are concatenated (draft-05 §6.4).
                try:
                    text = b''.join(record.strings).decode('utf-8')
                except UnicodeDecodeError:
                    return None
                record_strings.append(text)
                split_text = text.split(',')
                index = -1
                indexData = None
                for kv in split_text:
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

                if index != -1 and indexData is not None:
                    # Fragment indices must be distinct (draft-05 §6.4).
                    if index in segments:
                        return None
                    segments[index] = indexData

            keys = segments.keys()
            keys = sorted(keys)

            # Concatenate all of the key segments (draft-05 §6.4). Each d value
            # is taken as given; only surrounding whitespace is removed (#88).
            for key in keys:
                pembits = pembits + segments[key].strip()

            return '-----BEGIN PUBLIC KEY-----\n' + pembits + '\n-----END PUBLIC KEY-----\n'
        except DNSException:
            return None
