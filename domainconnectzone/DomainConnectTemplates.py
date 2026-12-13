import json
import os
from re import compile, search, match as re_match

from jsonschema import validate, ValidationError

from domainconnectzone import InvalidTemplate, InvalidData
from domainconnectzone.DomainConnectImpl import get_records_variables, DEFAULT_COMPLIANCE_MODE, \
    check_understood_extensions, check_template_crit

class DomainConnectTemplates(object):
    """
    A class representing a collection of templates.

    :param template_path: The path to the directory containing the templates.
    :type template_path: str or None
        If not provided, it defaults to the /templates subdirectory relative to file path.
        If 'template.schema' is available in the template directory it is loaded and assigned to self._schema.

    :param understood_extensions: Extension names (e.g. "vnd.example.foo") the caller
        implements, in addition to the draft-05 template properties and record fields,
        for "crit" (draft-05 §6.1.1, §6.2.1, #63).  Used by validate_template,
        create_template and update_template; stored as the frozenset
        self.understood_extensions.  Any iterable of str; default None (none).
    :type understood_extensions: iterable of str or None

    :raises: ValueError: If understood_extensions is invalid.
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

    @staticmethod
    def _validate_domain_name(label, name):
        """
        Validate a domain name.

        :param label: The label for the validation error message.
        :type label: str
        :param name: The domain name to validate.
        :type name: str
        :raises: InvalidData: If the domain name is invalid.
        """
        dom_val = compile("^((?!-)[A-Za-z0-9-]{1,63}(?<!-)\\.)+[A-Za-z]{2,63}$")
        if dom_val.search(name) is None:
            raise InvalidData("{} is not a valid domain name in label {}".format(name, label))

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
            list of strings (draft-05 §6.1.1, §6.2.1, #63).
        :raises: InvalidData: If the ServiceId or ProviderId are invalid.
        :raises: InvalidTemplate: If the template does not match the schema. Also raises an exception if any records contain variables in forbidden fields.
        """
        if search(r'^[a-zA-Z0-9._-]+$', template["providerId"]) is None \
                or search(r'^[a-zA-Z0-9._-]+$', template["serviceId"]) is None:
            raise InvalidData("Invalid ServiceId or ProviderId")
        if 'syncPubKeyDomain' in template:
            self._validate_domain_name('syncPubKeyDomain', template['syncPubKeyDomain'])
        if 'syncRedirectDomain' in template:
            for dom in [x.strip() for x in template['syncRedirectDomain'].split(',')]:
                if dom != "":
                    self._validate_domain_name('syncRedirectDomain', dom)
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

        # Fields that must never contain any variable substitution
        _NO_VAR_FIELDS = {"groupId", "type", "essential",
                          "txtConflictMatchingMode", "txtConflictMatchingPrefix"}
        # Fields that may contain a single bare %variable% token (resolved to int at apply time)
        _INT_VAR_FIELDS = {"ttl", "priority", "weight", "port"}
        _SINGLE_VAR_RE = compile(r'^%[^%]+%$')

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
                    if '%' in val and not _SINGLE_VAR_RE.match(val):
                        raise InvalidTemplate(
                            'Forbidden variable in record {} field {}: {}'.format(
                                rtype, field.upper(), r[field]))

        #validate if all variables can be extracted
        DomainConnectTemplates.get_variable_names(template)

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
    def get_variable_names(template, variables=None, group=None,
                           compliance_mode=DEFAULT_COMPLIANCE_MODE):
        """
        Get a dictionary of variable names for a template.

        :param template: The template to extract variable names from.
        :type template: dict
        :param variables: A dictionary of variable values to override the extracted ones.
        :type variables: dict or None
            - If not provided, it defaults to an empty dictionary.
        :param group: The groupId parameter: a list of group ids or a single
            group id.  Only variables of active records are returned (records
            without groupId are always active, draft-05 §10.3); see
            get_records_variables.
        :type group: list, str or None
            - If not provided, it defaults to None (all records).
        :param compliance_mode: "standard-strict" (draft-05) or "legacy" (pre-draft-05
            behaviour where draft-05 changes an existing outcome).
        :type compliance_mode: str
            - If not provided, it defaults to "legacy".
        :return: A dictionary of variable names for the template.
        :rtype: dict
        :raises: ValueError if compliance_mode is invalid.
        :raises: InvalidGroupId (standard-strict only) if group matches no
            record's groupId.
        """
        params = get_records_variables(template['records'], group,
                                       compliance_mode=compliance_mode)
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
