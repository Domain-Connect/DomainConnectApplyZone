import json
import os

from jsonschema import validate, ValidationError

from domainconnectzone import InvalidTemplate, InvalidData
from domainconnectzone.DomainConnectImpl import _get_records_variables, _warn_deprecated, \
    tokenize_template_string, TOKEN_LITERAL, TOKEN_VARIABLE, UINT16_MAX, _NUMBER_RE, \
    _literal_field_text, _LITERAL_HOST_CHECK, _LITERAL_NAME_CHECK
from domainconnectzone.checks import check_understood_extensions, check_template_crit, check_sync_pub_key_domain, \
    check_sync_redirect_domain, check_template_spec_version, CRIT_KEY
from domainconnectzone.validate import _is_plain_int
from domainconnectzone.spfutil import parse_spf_rules
from domainconnectzone.txtutil import parse_txt_data
from domainconnectzone.validate import is_valid_dc_id, is_valid_property_name, \
    is_valid_record_type, is_valid_assignable_text, is_valid_dc_version, is_valid_https_uri, \
    is_valid_conflict_prefix, is_reserved_variable_name, is_valid_srv_protocol, \
    is_valid_srv_service, is_valid_pointsTo_ip


# ---------------------------------------------------------------------------
# Template syntax checks (draft-05 Section 3, Section 6.1, Section 6.2, Section 9.1.2; issue #81).
# All raise InvalidTemplate at the first error (decisions Q10, Q11); no
# mode switch (Q13).  Type-specific fields are checked only on the record
# types that define them (Section 6.2.1, Q6); unknown fields are ignored.
# ---------------------------------------------------------------------------

_REQUIRED_TEMPLATE_PROPERTIES = ('providerId', 'providerName', 'serviceId', 'serviceName',
                                 'records')
_BOOLEAN_TEMPLATE_PROPERTIES = ('syncBlock', 'shared', 'sharedProviderName',
                                'sharedServiceName', 'multiInstance', 'warnPhishing',
                                'hostRequired')

# Fields defined per record type (draft-05 Section 6.2, Table 1; APEXCNAME, REDIR301
# and REDIR302 are library extensions; SPFM ttl is used for a new SPF record).
# Generic (custom) types use _GENERIC_FIELDS.
_DEFINED_FIELDS = {
    'A': ('host', 'pointsTo', 'ttl'),
    'AAAA': ('host', 'pointsTo', 'ttl'),
    'CNAME': ('host', 'pointsTo', 'ttl'),
    'NS': ('host', 'pointsTo', 'ttl'),
    'MX': ('host', 'pointsTo', 'ttl', 'priority'),
    'TXT': ('host', 'data', 'ttl', 'txtConflictMatchingMode', 'txtConflictMatchingPrefix'),
    'SRV': ('name', 'target', 'ttl', 'priority', 'protocol', 'service', 'weight', 'port'),
    'SPFM': ('host', 'spfRules', 'ttl'),
    'APEXCNAME': ('host', 'pointsTo', 'ttl'),
    'REDIR301': ('host', 'target'),
    'REDIR302': ('host', 'target'),
}
_GENERIC_FIELDS = ('host', 'data', 'ttl')

# Required fields (Table 1; TXT conflict fields optional, decision Q3;
# library types X6).
_REQUIRED_FIELDS = {
    'TXT': ('host', 'data', 'ttl'),
    'SPFM': ('host', 'spfRules'),
    'APEXCNAME': ('pointsTo', 'ttl'),
}

_STRING_FIELDS = ('host', 'name', 'pointsTo', 'target', 'data', 'spfRules', 'protocol',
                  'service', 'txtConflictMatchingMode', 'txtConflictMatchingPrefix')
# Fields that are variable-substituted at apply time (#69 Q4)
_SUBSTITUTED_FIELDS = ('host', 'name', 'pointsTo', 'target', 'data', 'spfRules', 'protocol',
                       'service', 'ttl', 'priority', 'weight', 'port')
_NUMERIC_FIELDS = {'ttl': None, 'priority': UINT16_MAX, 'weight': UINT16_MAX,
                   'port': UINT16_MAX}
_ESSENTIAL_VALUES = ('Always', 'OnApply')
_TXT_CONFLICT_MODES = ('None', 'All', 'Prefix')


def _is_valid_numeric_literal(value, maximum, field):
    """
    dc-ttl-tmpl / dc-uint16-tmpl with the #72 rules: a JSON integer (not a
    boolean) or a string of ASCII digits without a leading zero, at most
    *maximum*; or a string that is exactly one %variable%.
    """
    if _is_plain_int(value):
        return value >= 0 and (maximum is None or value <= maximum)
    if not isinstance(value, str):
        return False
    tokens = tokenize_template_string(value, field)
    if any(kind == TOKEN_VARIABLE for kind, _ in tokens):
        return len(tokens) == 1
    return bool(_NUMBER_RE.match(value)) and (maximum is None or int(value) <= maximum)


def check_template_properties(template):
    """
    Template-level syntax (draft-05 Section 3, Section 6.1, Section 6.1.1; #81).

    :raises: InvalidTemplate
    """
    if not isinstance(template, dict):
        raise InvalidTemplate('Template is not a JSON object')
    for name in template:
        if not is_valid_property_name(name):
            raise InvalidTemplate('Invalid template property name {!r} (not a '
                                  'dc-template-property)'.format(name))
    for name in _REQUIRED_TEMPLATE_PROPERTIES:
        if name not in template:
            raise InvalidTemplate('Missing required template property {}'.format(name))
    for name in ('providerId', 'serviceId'):
        if not is_valid_dc_id(template[name]):
            raise InvalidTemplate('Invalid {} {!r} (not a dc-id)'.format(name, template[name]))
    for name in ('providerName', 'serviceName'):
        if not is_valid_assignable_text(template[name], 1, 255):
            raise InvalidTemplate('Invalid {} {!r} (not a dc-display-name)'.format(
                name, template[name]))
    for name in ('description', 'variableDescription'):
        if name in template and not is_valid_assignable_text(template[name], 0, 2048):
            raise InvalidTemplate('Invalid {} (not a dc-description-text)'.format(name))
    if 'version' in template and not is_valid_dc_version(template['version']):
        raise InvalidTemplate('Invalid version {!r} (not a dc-version)'.format(
            template['version']))
    check_template_spec_version(template)
    if 'logoUrl' in template and not is_valid_https_uri(template['logoUrl']):
        raise InvalidTemplate('Invalid logoUrl {!r} (must be an https URI)'.format(
            template['logoUrl']))
    for name in _BOOLEAN_TEMPLATE_PROPERTIES:
        if name in template and not isinstance(template[name], bool):
            raise InvalidTemplate('Invalid {} {!r} (must be true or false)'.format(
                name, template[name]))
    _check_crit_syntax(template, 'template')
    if not isinstance(template['records'], list):
        raise InvalidTemplate('Invalid records (must be a list)')


def _check_crit_syntax(element, where):
    """crit (Section 6.1, Section 6.2): a non-empty list of property / field names."""
    if CRIT_KEY not in element:
        return
    crit = element[CRIT_KEY]
    if not isinstance(crit, list) or not crit:
        raise InvalidTemplate('Invalid crit in {}: {!r} (must be a non-empty list)'.format(
            where, crit))
    for name in crit:
        if not is_valid_property_name(name):
            raise InvalidTemplate('Invalid crit entry in {}: {!r}'.format(where, name))


def check_record_syntax(index, record):
    """
    Syntax of one template record (draft-05 Section 3, Section 6.2, Section 6.2.1, Section 9.1.2; #81).

    :raises: InvalidTemplate naming the record index and the field
    """
    if not isinstance(record, dict):
        raise InvalidTemplate('Template record {} is not a JSON object'.format(index))
    rtype = record.get('type')
    where = 'record {} ({})'.format(index, rtype)

    def fail(field, why):
        raise InvalidTemplate('Invalid {} field {}: {}'.format(where, field, why))

    for name in record:
        if not is_valid_property_name(name):
            fail(name, 'field name is not a dc-record-field')
    if 'type' not in record:
        fail('type', 'missing')
    if not is_valid_record_type(rtype):
        fail('type', '{!r} is not a dc-record-type'.format(rtype))
    if 'groupId' in record and not is_valid_dc_id(record['groupId']):
        fail('groupId', '{!r} is not a dc-id'.format(record['groupId']))
    if 'essential' in record and record['essential'] not in _ESSENTIAL_VALUES:
        fail('essential', '{!r} is not Always or OnApply'.format(record['essential']))
    _check_crit_syntax(record, where)

    defined = _DEFINED_FIELDS.get(rtype, _GENERIC_FIELDS)
    for field in _REQUIRED_FIELDS.get(rtype, defined):
        if field not in record:
            fail(field, 'required field missing')
    present = [f for f in defined if f in record]

    for field in present:
        value = record[field]
        if field in _STRING_FIELDS and not isinstance(value, str):
            fail(field, '{!r} is not a string'.format(value))
        if field in _NUMERIC_FIELDS and \
                not _is_valid_numeric_literal(value, _NUMERIC_FIELDS[field], field):
            fail(field, '{!r} is not a valid number or a single %variable%'.format(value))

    # TXT conflict matching (Section 6.2; Q3, Q4)
    if 'txtConflictMatchingMode' in present:
        mode = record['txtConflictMatchingMode']
        if mode not in _TXT_CONFLICT_MODES:
            fail('txtConflictMatchingMode', '{!r} is not None, All or Prefix'.format(mode))
        # The prefix is checked only with mode Prefix; otherwise it has no
        # meaning and is ignored (Q14).
        if mode == 'Prefix':
            if 'txtConflictMatchingPrefix' not in record:
                fail('txtConflictMatchingPrefix', 'required with txtConflictMatchingMode Prefix')
            if not is_valid_conflict_prefix(record['txtConflictMatchingPrefix']):
                fail('txtConflictMatchingPrefix', '{!r} is not a non-empty printable ASCII '
                     'string'.format(record['txtConflictMatchingPrefix']))

    # Variables: grammar (#69 tokenizer) and reserved names (Section 9.1.2, Q2)
    for field in present:
        value = record[field]
        if field in _SUBSTITUTED_FIELDS and isinstance(value, str):
            for kind, text in tokenize_template_string(value, field):
                if kind == TOKEN_VARIABLE and is_reserved_variable_name(text):
                    fail(field, 'variable %{}% is named like a reserved apply '
                                'parameter'.format(text))

    # "@" only alone (dc-name-char); not in A/AAAA/NS pointsTo (Section 9.1.2)
    for field in ('host', 'name', 'pointsTo', 'target'):
        if field not in present or (field == 'target' and rtype in ('REDIR301', 'REDIR302')):
            continue
        value = record[field]
        if value != '@' and any(kind == TOKEN_LITERAL and '@' in text
                                for kind, text in tokenize_template_string(value, field)):
            fail(field, '"@" must stand alone: {!r}'.format(value))
    if rtype in ('A', 'AAAA', 'NS') and record.get('pointsTo') == '@':
        fail('pointsTo', '"@" is not allowed for {}'.format(rtype))

    # Literal names and addresses (#79 rules, Q1 / R21)
    def literal(field):
        return _literal_field_text(record.get(field), field) if field in present else None

    checks = []
    if rtype == 'SRV':
        checks += [('name', _LITERAL_NAME_CHECK),
                   ('target', lambda t: t == '.' or _LITERAL_NAME_CHECK(t))]
    elif rtype != 'APEXCNAME':
        checks.append(('host', _LITERAL_HOST_CHECK))
    if rtype in ('CNAME', 'MX', 'NS', 'APEXCNAME'):
        checks.append(('pointsTo', _LITERAL_NAME_CHECK))
    for field, is_valid in checks:
        text = literal(field)
        if text is not None and text not in ('', '@') and not is_valid(text):
            fail(field, '{!r} is not a valid name'.format(record[field]))
    if rtype in ('A', 'AAAA'):
        text = literal('pointsTo')
        if text is not None and not is_valid_pointsTo_ip(text, 4 if rtype == 'A' else 6):
            fail('pointsTo', '{!r} is not an IPv{} address'.format(
                record['pointsTo'], 4 if rtype == 'A' else 6))

    # SRV protocol / service literals (#70 rules, strict form, Q7)
    if rtype == 'SRV':
        text = literal('protocol')
        if text is not None and not is_valid_srv_protocol(text):
            fail('protocol', '{!r} is not a dc-srv-protocol'.format(record['protocol']))
        text = literal('service')
        if text is not None and not is_valid_srv_service(text):
            fail('service', '{!r} is not a dc-srv-service'.format(record['service']))

    # Literal TXT data (#133, Q8 a): presentation format (Section 6.2)
    if rtype == 'TXT':
        text = literal('data')
        if text is not None:
            try:
                parse_txt_data(text)
            except InvalidData as e:
                fail('data', str(e))

    # Literal spfRules (#78 rules, X4)
    if rtype == 'SPFM':
        text = literal('spfRules')
        if text is not None:
            try:
                parse_spf_rules(text)
            except InvalidData as e:
                fail('spfRules', str(e))


def check_template_syntax(template):
    """
    The draft-05 syntax rules of a template definition that validate_template
    checks in code (issue #81): template properties, then every record.

    :raises: InvalidTemplate at the first error
    """
    check_template_properties(template)
    for index, record in enumerate(template['records']):
        check_record_syntax(index, record)

class DomainConnectTemplates(object):
    """
    A class representing a collection of templates.

    :param template_path: The path to the directory containing the templates.
    :type template_path: str or None
        If not provided, it defaults to the /templates subdirectory relative to file path.
        If 'template.schema' is available in the template directory it is loaded and assigned to self._schema.

    :param understood_extensions: Extension names (e.g. "vnd.example.foo") the caller
        implements, in addition to the draft-05 template properties and record fields,
        for "crit" (draft-05 Section 6.1.1, Section 6.2.1, #63).  Used by validate_template,
        create_template and update_template; stored as the frozenset
        self.understood_extensions.  Any iterable of str; default None (none).
    :type understood_extensions: iterable of str or None

    :raises: ValueError: If understood_extensions is invalid.
    :raises: InvalidTemplate: If the template directory does not exist or is not readable.
    """
    def __init__(self, template_path=None, understood_extensions=None):
        self.understood_extensions = check_understood_extensions(understood_extensions)
        if not template_path:
            self._template_path = os.path.dirname(os.path.realpath(__file__)) + '/templates'
        else:
            self._template_path = template_path
        if not os.path.isdir(self._template_path) or not os.access(self._template_path, os.R_OK):
            raise InvalidTemplate('Template dir \'{}\' not found or unreadable'.format(os.path.abspath(self._template_path)))
        self._schema = None
        schema_path = os.path.join(self._template_path, 'template.schema')
        if os.path.isfile(schema_path) and os.access(schema_path, os.R_OK):
            with open(schema_path, 'r') as f:
                self._schema = json.load(f)
        else:
            self._schema = None

    @property
    def schema(self):
        """
        The JSON schema for the templates.
        The schema is loaded from the file 'template.schema' if available in the template directory.

        :return: The JSON schema as a dictionary.
        :rtype: dict or None
            - If no schema is found, it returns None.
        """
        return self._schema

    @property
    def templates(self):
        """
        A list of available templates.

        :return: A list of dictionaries representing the templates.
            Each template dictionary contains 'providerId', 'serviceId',
            and 'fileName' keys. "template" key contains the template itself.
        :rtype: list(dict)

        """
        templates = []
        for file_to_check in [r for r in os.listdir(self._template_path) if r.endswith('.json')]:
            with open(os.path.join(self._template_path, file_to_check)) as f:
                try:
                    template_json = json.load(f)
                except ValueError:
                    # skip invalid template files
                    continue
                try:
                    expected_filename = '{}.{}.json'.format(template_json['providerId'].lower(),
                                                            template_json['serviceId'].lower())
                except KeyError:
                    # skip templates without required fields providerId and serviceId
                    continue
                # if file contains other providerId/serviceId - ignore
                if expected_filename != file_to_check:
                    continue
                templates += [{
                    "providerId": template_json['providerId'],
                    "serviceId": template_json['serviceId'],
                    "fileName": file_to_check,
                    "template": template_json
                }]
        return templates

    def get_template(self, provider_id, service_id):
        """
        Get a single template by its ids, without reading the whole directory
        (#59).

        Only the file <providerId>.<serviceId>.json (lowercase) is opened.  The
        ids are compared case-insensitively, like the file name in
        DomainConnect(provider_id, service_id).

        :param provider_id: The providerId of the template.
        :type provider_id: str
        :param service_id: The serviceId of the template.
        :type service_id: str
        :return: The template, or None if there is no such template: the file does
            not exist, is not valid JSON or holds a template with other ids, or
            an id is not a valid dc-id (so it is safe to pass in ids from a
            request).
        :rtype: dict or None
        :raises: OSError: If the file exists but cannot be read.
        """
        if not is_valid_dc_id(provider_id) or not is_valid_dc_id(service_id):
            return None
        ids = (provider_id.lower(), service_id.lower())
        try:
            with open(os.path.join(self._template_path, '{}.{}.json'.format(*ids)),
                      encoding='utf-8') as f:
                template = json.load(f)
        except (FileNotFoundError, ValueError):
            return None
        if not isinstance(template, dict):
            return None
        # The file name alone does not tell "a" + "b.c" from "a.b" + "c"
        if tuple(str(template.get(k)).lower() for k in ('providerId', 'serviceId')) != ids:
            return None
        return template

    def validate_template(self, template, understood_extensions=None):
        """
        Validate a template.

        :param template: The template to validate.
        :type template: dict
        :param understood_extensions: Extension names understood for "crit" (#63);
            when not None, replaces self.understood_extensions for this call.
        :type understood_extensions: iterable of str or None
        :raises: ValueError: If understood_extensions is invalid.
        :raises: InvalidTemplate: If the template or one of its records lists in "crit"
            a name that is present and not understood, or has a "crit" that is not a
            list of strings (draft-05 Section 6.1.1, Section 6.2.1, #63).
        :raises: InvalidTemplate: If the template breaks a draft-05 syntax rule (#81, see
            check_template_syntax); raised at the first error, naming the record
            index and field.  providerId / serviceId errors are InvalidTemplate too.
        :raises: InvalidTemplate: If syncPubKeyDomain is not a dc-pubkey-domain or
            syncRedirectDomain is not a dc-host-list (draft-05 Section 3; IDNA2008 names,
            at least two labels, last label not all digits, no trailing dot, at most
            253 octets in A-label form; leading underscore labels only in
            syncPubKeyDomain; only spaces around commas, no empty element), #80.
        :raises: InvalidTemplate: If the template does not match the schema. Also raises an exception if any records contain variables in forbidden fields.
        """
        # Required properties and providerId / serviceId (dc-id), #81 (Q1, Q10)
        if not isinstance(template, dict):
            raise InvalidTemplate('Template is not a JSON object')
        for name in ('providerId', 'serviceId'):
            if name not in template:
                raise InvalidTemplate('Missing required template property {}'.format(name))
            if not is_valid_dc_id(template[name]):
                raise InvalidTemplate('Invalid {} {!r} (not a dc-id)'.format(
                    name, template[name]))
        # syncPubKeyDomain (dc-pubkey-domain) / syncRedirectDomain (dc-host-list),
        # draft-05 Section 3, Section 6.1, #80
        check_sync_pub_key_domain(template)
        check_sync_redirect_domain(template)
        if self._schema is not None:
            try:
                validate(template, self._schema)
            except ValidationError as ve:
                raise InvalidTemplate("{}".format(ve.message))

        # "crit" must-understand markers, template level and all records (#63, D8)
        if understood_extensions is None:
            understood = self.understood_extensions
        else:
            understood = check_understood_extensions(understood_extensions)
        check_template_crit(template, understood)

        # draft-05 syntax rules (#81)
        check_template_syntax(template)

        # Fields that must never contain any variable substitution.
        # txtConflictMatchingPrefix is never substituted, so a "%" there is
        # literal text (#81, Q4).
        _NO_VAR_FIELDS = {"groupId", "type", "essential", "txtConflictMatchingMode"}
        # Fields that may contain a single bare %variable% token (resolved to int at apply time)
        _INT_VAR_FIELDS = {"ttl", "priority", "weight", "port"}

        #check for fields which should never contain variables
        for r in template["records"]:
            rtype = r.get("type", "?").upper()
            for field in _NO_VAR_FIELDS:
                if field in r and '%' in '{}'.format(r[field]):
                    raise InvalidTemplate(
                        'Forbidden variable in record {} field {}: {}'.format(
                            rtype, field.upper(), r[field]))
            for field in _INT_VAR_FIELDS:
                if field in r:
                    val = '{}'.format(r[field])
                    if '%' in val:
                        tokens = tokenize_template_string(val, field)
                        if len(tokens) != 1 or tokens[0][0] != TOKEN_VARIABLE:
                            raise InvalidTemplate(
                                'Forbidden variable in record {} field {}: {}'.format(
                                    rtype, field.upper(), r[field]))

        #validate if all variables can be extracted (no group: the same in
        # both APIs; the internal call does not emit the DeprecationWarning)
        DomainConnectTemplates._get_variable_names(template, None, None, True)

    def update_template(self, template):
        """
        Update a template.

        :param template: The updated template.
        :type template: dict
        :raises: EnvironmentError: If the template directory is not writable.
        :raises: InvalidTemplate: If the template does not exist or cannot be found. Also raises an exception if any records contain variables in forbidden fields.
        """
        if not os.access(self._template_path, os.W_OK):
            raise EnvironmentError("Cannot write to the configured template folder.")
        self.validate_template(template)
        templ = self.templates
        for t in templ:
            if t["providerId"] == template["providerId"] and t["serviceId"] == template["serviceId"]:
                with open(os.path.join(self._template_path, t["fileName"]), "w") as f:
                    json.dump(template, f, indent=2)
                return
        raise InvalidTemplate("Cannot find template {} / {}".format(template['providerId'], template['serviceId']))

    def create_template(self, template):
        """
        Create a new template.

        :param template: The new template to create.
        :type template: dict
        :raises: EnvironmentError: If the template directory is not writable.
        :raises: InvalidTemplate: If the template already exists or cannot be found. Also raises an exception if any records contain variables in forbidden fields.

        """
        if not os.access(self._template_path, os.W_OK):
            raise EnvironmentError("Cannot write to the configured template folder.")
        self.validate_template(template)

        templ = self.templates
        for t in templ:
            if t["providerId"] == template["providerId"] and t["serviceId"] == template["serviceId"]:
                raise InvalidTemplate("Template {} / {} already exists.".format(template['providerId'], template['serviceId']))
        with open(os.path.join(self._template_path, "{}.{}.json".format(template['providerId'].lower(), template['serviceId'].lower())), "w") as f:
            json.dump(template, f, indent=2)

    @staticmethod
    def get_variable_names(template, variables=None, group=None):
        """
        Deprecated (#130): the pre-draft-05 (legacy) behaviour, as in
        4.7.3.  Use domainconnectzone.v2.DomainConnectTemplates.get_variable_names (draft-05).  Emits a
        DeprecationWarning.

        As domainconnectzone.v2.DomainConnectTemplates.get_variable_names, but without the InvalidGroupId check, and an
        empty-string group id is an id like any other.
        """
        _warn_deprecated('get_variable_names', 'domainconnectzone.v2.DomainConnectTemplates.get_variable_names')
        return DomainConnectTemplates._get_variable_names(template, variables, group, False)

    @staticmethod
    def _get_variable_names(template, variables, group, strict):
        params = _get_records_variables(template['records'], group, strict)
        if group is None:
            pars = {
                'domain': '',
                'host': '',
                'group': ''
            }
        else:
            pars = {}
        params.update(pars)
        if variables is not None:
            for label in params:
                if label in variables:
                    params[label] = variables[label]
        return params

    @staticmethod
    def get_group_ids(template):
        """
        Get a list of group IDs from a template.

        :param template: The template to extract group IDs from.
        :type template: dict
        :return: A list of group IDs.
        :rtype: list(str)
        """
        groups = []
        if 'records' in template:
            for record in template['records']:
                if 'groupId' in record and not record['groupId'] in groups:
                    groups += [record['groupId']]
        return groups
