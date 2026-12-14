"""
Exceptions of the domainconnectzone package (issue #124).

Kept in their own module so that DomainConnectImpl, spfutil and ownership can
all import them without circular imports.  DomainConnectImpl and the package
keep exporting them.
"""

# These are the exceptions raised by various calls to this library

class InvalidTemplate(Exception):
    """
    The template is invalid or must not be applied (e.g. unsupported
    templateSpecVersion, "crit", syncBlock in the synchronous flow, invalid
    syncPubKeyDomain, a literal name that is not valid, a syntax error).
    """


class HostRequired(Exception):
    """
    The template has hostRequired set and no host was given.
    """


class InvalidSignature(Exception):
    """
    The signature is missing or does not verify, or the key is invalid.
    """


class MissingParameter(Exception):
    """
    A variable used by the template has no value in params.
    """


class InvalidData(Exception):
    """
    The input data is invalid: the domain or host, a value after variable
    substitution, the records of the template conflict with each other, or an
    existing record that cannot be processed.
    """


class InvalidGroupId(InvalidData):
    """
    compliance_mode "standard-strict" (draft-05 §10.3, issue #66): the groupId
    parameter was supplied but no template record carries a groupId that
    matches any of the given identifiers.  A subclass of InvalidData.
    """
