"""
The draft-05 API (draft-ietf-dconn-domainconnect-05, issue #130).

Use it under the names of the existing API::

    from domainconnectzone.v2 import (
        DomainConnect, DomainConnectTemplates, process_records,
        get_records_variables, ApplyResult, remove_template,
        remove_template_instance, edit_records, EditResult)

DomainConnect.apply_template and process_records return an ApplyResult
(created, deleted, changed, final).  remove_template,
remove_template_instance, DomainConnect.remove_template (#142) and
edit_records (#143) return an EditResult (an ApplyResult with
removed_instances).  The package domainconnectzone keeps the
pre-draft-05 API under the same names; it is deprecated.
"""
import copy
import uuid

from domainconnectzone.result import ApplyResult, EditResult
from domainconnectzone.zoneedit import (
    CONFLICTS_DNS, CONFLICTS_NONE, CONFLICTS_TEMPLATE, edit_records,
    remove_template, remove_template_instance)
from domainconnectzone.qsutil import _split_signed_query_string
from domainconnectzone.DomainConnectImpl import (
    APPLY_MODE_SYNC,
    HostRequired,
    _DC_INIT_DOC,
    _DomainConnectBase,
    _apply_result,
    _check_record_ids,
    _get_records_variables,
    _process_records,
    check_apply_mode,
    check_domain_and_host,
    check_group_ids_match,
    check_sync_block,
    check_sync_pub_key_domain,
    check_template_crit,
    check_template_spec_version,
    check_ttl_policy,
    check_understood_extensions,
)
from domainconnectzone.DomainConnectTemplates import (
    DomainConnectTemplates as _DomainConnectTemplates)

__all__ = ['DomainConnect', 'DomainConnectTemplates', 'process_records',
           'get_records_variables', 'ApplyResult', 'EditResult',
           'remove_template', 'remove_template_instance', 'edit_records',
           'CONFLICTS_DNS', 'CONFLICTS_TEMPLATE', 'CONFLICTS_NONE']


def process_records(template_records, zone_records, domain, host, params,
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
        group ids is additive (draft-05 Section 10.3.1, #67): only the previous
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
        (draft-05 Section 6.2.1, #63).  Any iterable of str; default None (none).
    :type understood_extensions: iterable of str | None

    :return: An ApplyResult (created, deleted, changed, final; see
        domainconnectzone.result.ApplyResult).
        Draft-05 (#74, draft-05 Section 10.2 step 8.b.i, decision D4): every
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
        substitution (draft-05 Section 3/Section 6.2, #72; both APIs)
    :raises: InvalidTemplate if a template record (active or not) lists in "crit" a
        field that is present and not understood, or has a "crit" that is not a list
        of strings (both APIs, #63)
    :raises: InvalidGroupId if group_ids is non-empty and
        matches no template record's groupId (draft-05 Section 10.3)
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


def get_records_variables(template_records, group=None):
    """
    Extracts variables from template records (draft-05).

    :param template_records: A list of template records.
    :type template_records: list
        - elements: dict
        - keys: 'type', 'host', 'pointsTo', 'data', 'spfRules', 'name', 'target', 'protocol', 'service', 'groupId' (optional)

    :param group: The groupId parameter: a list of group ids, or a single
        group id as a string.  None (or empty) means all records.  Only the
        variables of active records are returned (draft-05 Section 10.3, the same
        rule as process_records, see is_active_record): records without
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


class DomainConnect(_DomainConnectBase):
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
        super(DomainConnect, self).__init__(provider_id, service_id, template_path,
                                              template, redir_template_records)

    __init__.__doc__ = _DC_INIT_DOC + """
        :param ttl_policy: Optional TTL policy (decision D3, #72), passed on by
            apply_template to process_records: {'min': int, 'max': int} (either
            may be left out) or {'raster': [int, ...]}.
        :type ttl_policy: dict or None

        :param understood_extensions: Extension names (e.g. "vnd.example.foo") the caller
            implements, in addition to the draft-05 template properties and record fields,
            for "crit" (draft-05 Section 6.1.1, Section 6.2.1, #63); stored as the frozenset
            self.understood_extensions.  Any iterable of str; default None (none).
        :type understood_extensions: iterable of str

        :raises: ValueError: If ttl_policy or understood_extensions is invalid.
        :raises: InvalidTemplate: If either provider_id and service_id are missing, or if the template cannot be read.
"""

    def apply_template(self, zone_records, domain, host, params,
                        group_ids=None, query_string=None,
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
            group ids is additive (draft-05 Section 10.3.1, #67): only the previous
            instance's records/entries of these groups and those without groupId
            are replaced; other groups stay.  With several previous instances
            the apply is a new instance and all of them are removed entirely
            (#130).  '' ids count as not supplied.
        :type group_ids: list
            - elements: str

        :param query_string: The query string of the apply request exactly as
            received, without the leading '?', with the sig and key parameters
            (optional).  It is split here: the signed data is the query string
            minus sig and key, never decoded or re-encoded; see verify_sig.
        :type query_string: str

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
            a signature is not required; if query_string carries sig or key, both must be
            present and the signature must verify.  ignore_signature applies in both modes.
        :type mode: str

        :return: The created, deleted and changed records and the final
            zone (see domainconnectzone.result.ApplyResult).
        :rtype: ApplyResult

        :raises: ValueError: If mode is not "sync" or "async".
        :raises: InvalidTemplate: If templateSpecVersion is present and not supported (only 1 is).
        :raises: InvalidTemplate: If the template or one of its records (active or not) lists
            in "crit" a name that is present and not understood (draft-05 Section 6.1.1, Section 6.2.1),
            or has a "crit" that is not a list of strings.
        :raises: InvalidTemplate: If mode is "sync" and the template has syncBlock true.
        :raises: InvalidTemplate: If a signature is verified (not ignore_signature; mode
            "sync", or "async" with sig or key in query_string) and syncPubKeyDomain is not a valid
            dc-pubkey-domain (draft-05 Section 3, #80).  Checked after hostRequired, immediately
            before signature verification.
        :raises: InvalidData: If a zone record 'id' is not a str or not unique (#130).
        :raises: InvalidGroupId: If group_ids is
            non-empty and matches no template record's groupId (draft-05 Section 10.3).
        """

        # Validate the apply mode (#65, D1)
        check_apply_mode(mode)

        # Reject an unsupported template specification version (draft-05 Section 6.1.1)
        check_template_spec_version(self.data)

        # "crit" must-understand markers, template level and all records
        # (draft-05 Section 6.1.1, Section 6.2.1, #63, D8)
        check_template_crit(self.data, self.understood_extensions)

        # Refuse a syncBlock template in the synchronous flow (draft-05 Section 6.1, #65)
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
        # is optional, but verified if the query string carries sig or key
        # (#65, D1).
        if ('syncPubKeyDomain' in self.data and
            self.data['syncPubKeyDomain']):
            _, sig, key = _split_signed_query_string(query_string)
            if mode == APPLY_MODE_SYNC or sig is not None or key is not None:
                # syncPubKeyDomain must be a dc-pubkey-domain before it is used
                # for the key lookup (draft-05 Section 6.1, #80, Q5); not checked when
                # the signature is not verified.
                if not ignore_signature:
                    check_sync_pub_key_domain(self.data)
                self.verify_sig(query_string, ignore_signature)

        # If we are mulit-template aware, generate a unique id for application of this template
        # and determine if the template supports multi-instance
        multi_instance = False
        if multi_aware:
            if unique_id is None:
                unique_id = str(uuid.uuid4())

            if 'multiInstance' in self.data:
                multi_instance = self.data['multiInstance']
            
        # Process the records in the template
        return process_records(copy.deepcopy(self.data['records']), zone_records,
                                  domain, host, params, group_ids,
                                  multi_aware, multi_instance,
                                  self.provider_id, self.service_id, unique_id,
                                  redirect_records=self._redir_template_records,
                                  ttl_policy=self.ttl_policy,
                                  understood_extensions=self.understood_extensions)

    def remove_template(self, zone_records, domain, host, group_ids=None,
                        instance_id=None):
        """
        Remove this template from the zone (issue #142): the inverse of
        apply_template with multi_aware=True.  See
        domainconnectzone.v2.remove_template for the rules.

        :param zone_records: all records of the zone, with their ownership
            ('_dc2', or a legacy '_dc'); not changed.
        :param domain: the domain the template was applied to.
        :param host: the host it was applied to ('' or None for the domain).
        :param group_ids: optional: remove only the entries of these groups
            and those without groupId (draft-05 Section 10.3.1).
        :param instance_id: optional: remove only the instance with this id
            (multiInstance templates).
        :return: EditResult (created, deleted, changed, final,
            removed_instances).
        :raises: InvalidData: if domain or host is invalid, or a zone record
            'id' is not a str or not unique.
        :raises: InvalidGroupId: if group_ids is non-empty and matches no
            template record's groupId (draft-05 Section 10.3).
        """
        domain = domain.lower() if isinstance(domain, str) else domain
        host = host.lower() if isinstance(host, str) else host
        check_domain_and_host(domain, host, True)
        check_group_ids_match(self.data.get('records') or [], group_ids)
        return remove_template(zone_records, self.provider_id,
                               self.service_id, host, group_ids, instance_id)

    def verify_sig(self, query_string, ignore_signature=False):
        """
        Verify the signature of an apply request (draft-05 Section 8.3.4).

        :param query_string: The query string exactly as received, without
            the leading '?', with the sig and key parameters. Parameter names
            are compared after percent-decoding. The signed data is the query
            string minus sig and key, not reordered, decoded or re-encoded
            (qsutil.qsfilter). The sig value is accepted raw (percent-encoded),
            percent-decoded or form-decoded; the key value is percent-decoded
            and must be a single dc-key-label (an LDH label or an underscore
            label of at most 63 octets).
        :type query_string: str

        :param ignore_signature: If set, return without verifying.
        :type ignore_signature: bool

        :raises: InvalidSignature: If sig or key is missing, empty or given
            more than once, the key is not a dc-key-label, no public key is
            found, or the signature does not verify.
        :raises: InvalidData: If a parameter name has a malformed
            percent-escape.
        """
        if ignore_signature:
            return
        signed, sig, key = _split_signed_query_string(query_string)
        _DomainConnectBase.verify_sig(self, signed, sig, key)


class DomainConnectTemplates(_DomainConnectTemplates):
    """
    The template repository class of the draft-05 API (#130): as
    domainconnectzone.DomainConnectTemplates (template enumeration,
    validation, create/update), with get_variable_names following draft-05.
    """

    @staticmethod
    def get_variable_names(template, variables=None, group=None):
        """
        Get a dictionary of variable names for a template (draft-05).

        :param template: The template to extract variable names from.
        :type template: dict
        :param variables: A dictionary of variable values to override the extracted ones.
        :type variables: dict or None
            - If not provided, it defaults to an empty dictionary.
        :param group: The groupId parameter: a list of group ids or a single
            group id.  Only variables of active records are returned (records
            without groupId are always active, draft-05 Section 10.3); see
            get_records_variables.
        :type group: list, str or None
            - If not provided, it defaults to None (all records).
        :return: A dictionary of variable names for the template.
        :rtype: dict
        :raises: InvalidGroupId if group matches no record's groupId.
        """
        return _DomainConnectTemplates._get_variable_names(template, variables, group, True)
