"""
Exceptions of the domainconnectzone package (issue #124).

Kept in their own module so that DomainConnectImpl, spfutil and ownership can
all import them without circular imports.  DomainConnectImpl and the package
keep exporting them.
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
