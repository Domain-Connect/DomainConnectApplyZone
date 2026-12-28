import json
import os
import tempfile
import unittest
from domainconnectzone import DomainConnectTemplates, InvalidGroupId, InvalidTemplate, v2

try:
    from .harness_utils import LEGACY, STRICT, api_get_variable_names
except ImportError:
    from harness_utils import LEGACY, STRICT, api_get_variable_names  # type: ignore[no-redef]

import sys
if sys.version_info >= (3, 3):
    from unittest.mock import patch, mock_open, call
else:
    from mock import patch, mock_open, call

class TestDomainConnectTemplates(unittest.TestCase):
    @patch('os.path.isfile', return_value=True)
    @patch('os.path.isdir', return_value=True)
    @patch('os.access', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(
        {
            "properties": {
                "providerId": {
                    "type": "string"
                },
                "providerName": {
                    "type": "string"
                },
                "serviceId": {
                    "type": "string"
                },
                "serviceName": {
                    "type": "string"
                },
                "records": {
                    "type": "array",
                    "items": {
                        "type": "object"
                    }
                }
            },
            "required": ["providerId", "providerName", "serviceId", "serviceName"]
        }
    ))
    def setUp(self, mock_open, mock_access, mock_isfile, mock_isdir):
        self._dct = DomainConnectTemplates('./test/templatesh')
        self.template_base = \
            {
                "providerId": "Provider",
                "providerName": "Provider Name",
                "serviceId": "Service",
                "serviceName": "Service Name",
                "syncRedirectDomain": "foo.com,bar.net",
                "records": [
                    {"type": "A", "groupId": "1", "host": "@", "pointsTo": "127.0.0.1", "ttl": 300},
                    {"type": "TXT", "groupId": "1", "host": "@", "data": "foo", "ttl": 300},
                    {"type": "SPFM", "groupId": "1", "host": "@", "spfRules": "include:foo.com", "ttl": 300},
                    {'type': 'SRV', 'name': '_abc', 'target': '127.0.0.1', 'protocol': '_udp', 'service': '_foo',
                     'priority': 10, 'weight': 10, 'port': 5, 'ttl': 400},
                    {'type': 'REDIR301', 'host': 'bar', 'target': 'http://www.bar.foo.com'},
                ]
            }

    @patch('os.path.isdir')
    @patch('os.access')
    @patch('os.listdir')
    @patch('builtins.open', new_callable=mock_open, read_data='{"providerId": "Provider", "serviceId": "Service"}')
    def test_templates_success(self, mock_open, mock_listdir, mock_access, mock_isdir):
        mock_isdir.return_value = True
        mock_access.return_value = True
        mock_listdir.return_value = ['provider.service.json']

        d = DomainConnectTemplates()
        templates = d.templates

        self.assertEqual(len(templates), 1)
        self.assertEqual(templates[0]['fileName'], 'provider.service.json')

    @patch('os.path.isdir')
    @patch('os.access')
    def test_invalid_template_dir(self, mock_access, mock_isdir):
        mock_isdir.return_value = False
        mock_access.return_value = False

        with self.assertRaises(InvalidTemplate):
            DomainConnectTemplates()

    @patch('os.path.isdir')
    @patch('os.access')
    @patch('os.listdir')
    def test_malformed_json(self, mock_listdir, mock_access, mock_isdir):
        # Mocking a malformed JSON file in the directory
        mock_isdir.return_value = True
        mock_access.return_value = True
        mock_listdir.return_value = ['malformed.json']
        malformed_json_content = '{"providerId": "Provider", "serviceId": "Service"'
        with patch('builtins.open', mock_open(read_data=malformed_json_content)):
            d = DomainConnectTemplates()
            templates = d.templates
            self.assertEqual(len(templates), 0)  # Malformed JSON should be ignored

    @patch('os.path.isdir')
    @patch('os.access')
    @patch('os.listdir')
    def test_incorrect_template_content(self, mock_listdir, mock_access, mock_isdir):
        # Testing with a file that does not follow the naming convention
        mock_isdir.return_value = True
        mock_access.return_value = True
        mock_listdir.return_value = ['provider.service.json']
        correct_json_content = '{"providerId": "Provider"}'
        with patch('builtins.open', mock_open(read_data=correct_json_content)):
            d = DomainConnectTemplates()
            templates = d.templates
            self.assertEqual(len(templates), 0)  # File with incomplete template should be ignored

    @patch('os.path.isdir')
    @patch('os.access')
    @patch('os.listdir')
    def test_incorrect_naming_convention(self, mock_listdir, mock_access, mock_isdir):
        # Testing with a file that does not follow the naming convention
        mock_isdir.return_value = True
        mock_access.return_value = True
        mock_listdir.return_value = ['incorrectname.json']
        correct_json_content = '{"providerId": "Provider", "serviceId": "Service"}'
        with patch('builtins.open', mock_open(read_data=correct_json_content)):
            d = DomainConnectTemplates()
            templates = d.templates
            self.assertEqual(len(templates), 0)  # File with incorrect naming should be ignored

    @patch('os.path.isdir')
    @patch('os.access')
    @patch('os.listdir')
    def test_empty_templates_directory(self, mock_listdir, mock_access, mock_isdir):
        # Testing with an empty templates directory
        mock_isdir.return_value = True
        mock_access.return_value = True
        mock_listdir.return_value = []
        d = DomainConnectTemplates()
        templates = d.templates
        self.assertEqual(len(templates), 0)  # No templates should be found

    @patch('os.path.isdir')
    @patch('os.access')
    @patch('os.listdir')
    def test_custom_template_path(self, mock_listdir, mock_access, mock_isdir):
        # Testing with a custom template path
        custom_path = '/custom/path/to/templates'
        mock_isdir.return_value = True
        mock_access.return_value = True
        mock_listdir.return_value = ['provider.service.json']
        valid_json_content = '{"providerId": "Provider", "serviceId": "Service"}'
        with patch('builtins.open', mock_open(read_data=valid_json_content)):
            d = DomainConnectTemplates(template_path=custom_path)
            templates = d.templates
            self.assertEqual(len(templates), 1)
            self.assertEqual(templates[0]['fileName'], 'provider.service.json')
            self.assertIn(custom_path, d._template_path)

    @patch('os.path.isdir')
    @patch('os.path.isfile')
    @patch('os.access')
    @patch('os.listdir')
    def test_schema_loading(self, mock_listdir, mock_access, mock_isfile, mock_isdir):
        # Testing schema loading
        mock_isdir.return_value = True
        mock_access.side_effect = [True, True]  # First for schema_path, second for template_path
        mock_isfile.return_value = True
        mock_listdir.return_value = ['provider.service.json']
        valid_schema_content = '{"some": "schema"}'
        mock_open_instance = mock_open()
        mock_open_instance.side_effect = [mock_open(read_data=valid_schema_content).return_value,
                                          mock_open(read_data=json.dumps(self.template_base)).return_value]

        with patch('builtins.open', mock_open_instance):
            d = DomainConnectTemplates()
            templates = d.templates
            self.assertEqual(d.schema, {"some": "schema"})
            self.assertEqual(len(templates), 1)
            self.assertEqual(templates[0]['fileName'], 'provider.service.json')

    def test_validate_template_success(self):
        # Test successful template validation
        self._dct.validate_template(self.template_base)

    def test_invalid_provider_service_id(self):
        # Test with invalid providerId and serviceId
        invalid_template = self.template_base.copy()
        invalid_template["providerId"] = "invalid provider!"
        invalid_template["serviceId"] = "invalid service!"
        # InvalidTemplate since #81 (user decision Q10)
        with self.assertRaises(InvalidTemplate):
            self._dct.validate_template(invalid_template)

    def test_invalid_domain_names(self):
        # Test with invalid domain names in syncPubKeyDomain and syncRedirectDomain
        invalid_template = self.template_base.copy()
        invalid_template["syncPubKeyDomain"] = "invalid-domain..com"
        invalid_template["syncRedirectDomain"] = "another-invalid-domain..com"
        # InvalidTemplate since #80 (user decision Q4)
        with self.assertRaises(InvalidTemplate):
            self._dct.validate_template(invalid_template)

    def test_sync_domains_invalid_raise_invalid_template(self):
        # #80 (user decision Q4): every invalid syncPubKeyDomain /
        # syncRedirectDomain value raises InvalidTemplate, also non-strings
        cases = [("syncPubKeyDomain", v) for v in
                 ("keys._dck.example.com", "", "localhost", 5, None, ["keys.example.com"],
                  {"a": 1}, True)] + \
                [("syncRedirectDomain", v) for v in
                 ("example.org,", "", "_x.example.org", 5, None,
                  ["example.org"], False)]
        for field, value in cases:
            invalid_template = dict(self.template_base)
            invalid_template[field] = value
            with self.assertRaises(InvalidTemplate, msg="{} {!r}".format(field, value)):
                self._dct.validate_template(invalid_template)

    def test_sync_domains_valid(self):
        # #80: dc-pubkey-domain and dc-host-list values that must be accepted
        for field, value in (("syncPubKeyDomain", "_dck.example.com"),
                             ("syncPubKeyDomain", "example.xn--p1ai"),
                             ("syncRedirectDomain", "bücher.de"),
                             ("syncRedirectDomain", "bücher.de , xn--bcher-kva.de"),
                             # QA Q11 (#130): lowercased before the check, as at apply time
                             ("syncRedirectDomain", "Bücher.de"),
                             ("syncPubKeyDomain", "_dck.Bücher.de")):
            valid_template = dict(self.template_base)
            valid_template[field] = value
            self._dct.validate_template(valid_template)  # must not raise

    def test_forbidden_variable_in_records(self):
        # Test forbidden variable presence in records
        invalid_template = self.template_base.copy()
        invalid_template["records"][0]["groupId"] = "%invalid%"
        with self.assertRaises(InvalidTemplate):
            self._dct.validate_template(invalid_template)

    def test_int_field_single_variable_is_allowed(self):
        # A single %variable% token in ttl/priority/weight/port is valid
        valid_template = self.template_base.copy()
        import copy
        valid_template["records"] = copy.deepcopy(self.template_base["records"])
        valid_template["records"][0]["ttl"] = "%foo%"
        self._dct.validate_template(valid_template)  # must not raise

    def test_int_field_mixed_variable_forbidden(self):
        # Two adjacent variables in ttl must be rejected
        invalid_template = self.template_base.copy()
        import copy
        invalid_template["records"] = copy.deepcopy(self.template_base["records"])
        invalid_template["records"][0]["ttl"] = "%a%%b%"
        with self.assertRaises(InvalidTemplate):
            self._dct.validate_template(invalid_template)

    def test_invalid_variable_in_records(self):
        # Test forbidden variable presence in records
        invalid_template = self.template_base.copy()
        invalid_template["records"][0]["host"] = "%invalid"
        with self.assertRaises(InvalidTemplate):
            self._dct.validate_template(invalid_template)

    def test_forbidden_domain_in_syncRedirectDomain(self):
        # Test forbidden characters presence in syncRedirectDomain
        invalid_template = self.template_base.copy()
        invalid_template["syncRedirectDomain"] = "foo.&pl"
        # InvalidTemplate since #80 (user decision Q4)
        with self.assertRaises(InvalidTemplate):
            self._dct.validate_template(invalid_template)

    def test_schema_validation_error(self):
        # Test invalid template
        invalid_template = self.template_base.copy()
        del invalid_template["providerName"]
        with self.assertRaises(InvalidTemplate):
            self._dct.validate_template(invalid_template)

    def test_validate_template_apexcname_record(self):
        # validate_template must succeed for a template containing an APEXCNAME record.
        # Regression: APEXCNAME was falling into the custom-type branch which accessed
        # template_record['data'], but APEXCNAME uses 'pointsTo' — causing a KeyError
        # wrapped as "Template validation error: 'data'".
        import copy
        template = copy.deepcopy(self.template_base)
        template["records"] = [
            {"type": "APEXCNAME", "host": "@", "pointsTo": "foo.com", "ttl": 3600}
        ]
        self._dct.validate_template(template)  # must not raise

    def test_syntax_checks_run_with_schema(self):
        # #81 (Q12): the code checks always run, also when a template.schema
        # is present and the template passes it
        import copy
        template = copy.deepcopy(self.template_base)
        template["records"][0]["essential"] = "No"
        with self.assertRaises(InvalidTemplate):
            self._dct.validate_template(template)

    def test_schema_error_reported_first(self):
        # #81 (Q12): the schema is validated before the new code checks
        import copy
        template = copy.deepcopy(self.template_base)
        template["records"][0]["essential"] = "No"
        template["providerName"] = 5  # schema: providerName is a string
        with self.assertRaises(InvalidTemplate) as cm:
            self._dct.validate_template(template)
        self.assertIn("5 is not of type 'string'", str(cm.exception))

    def test_error_names_record_index_and_field(self):
        # #81 (Q11): validation stops at the first error; the message names
        # the record index and the field
        import copy
        template = copy.deepcopy(self.template_base)
        template["records"][2]["essential"] = "No"
        template["records"][3]["port"] = 70000
        with self.assertRaises(InvalidTemplate) as cm:
            self._dct.validate_template(template)
        self.assertIn("record 2", str(cm.exception))
        self.assertIn("essential", str(cm.exception))
        self.assertNotIn("port", str(cm.exception))

    def test_missing_provider_id_raises_invalid_template(self):
        # #81 (Q1, Q10): a missing providerId is InvalidTemplate, not KeyError
        template = dict(self.template_base)
        del template["providerId"]
        with self.assertRaises(InvalidTemplate):
            self._dct.validate_template(template)


class TestDomainConnectTemplatesVariableNames(unittest.TestCase):

    def setUp(self):
        self.template = {
            "records": [
                {"type": "A", "host": "@", "pointsTo": "%h%"},
                {"groupId": "a", "type": "CNAME", "host": "foo", "pointsTo": "%d%"}
            ]
        }

    def test_get_variable_names_no_group_no_variables(self):
        # Test without group and variables
        result = DomainConnectTemplates.get_variable_names(self.template)
        self.assertEqual(result, {"domain": '', "host": '', "group": '', "d": None, "h": None})

    # Records without groupId are always active (draft-05 Section 10.3), in both
    # compliance modes (#82, a bug fix).  Standard-strict:
    # TestGetVariableNamesDraft05.
    def test_get_variable_names_with_group(self):
        # Test with group
        result = api_get_variable_names(LEGACY, self.template, group="a")
        self.assertEqual(result, {"d": None, "h": None})

    def test_get_variable_names_with_variables(self):
        # Test with provided variables
        variables = {"d": "customdomain.com", "newvar": "value"}
        result = DomainConnectTemplates.get_variable_names(self.template, variables=variables)
        self.assertEqual(result, {"domain": '', "host": '', "group": '', "d": "customdomain.com", "h": None})

    def test_get_variable_names_pointsto_variable_in_apexcname_record(self):
        # Variables in pointsTo of APEXCNAME must be extracted
        template = {"records": [
            {"type": "APEXCNAME", "host": "@", "pointsTo": "%target%", "ttl": 300},
        ]}
        result = DomainConnectTemplates.get_variable_names(template)
        self.assertIn("target", result)

    def test_get_variable_names_ttl_variable_in_a_record(self):
        # %variable% in ttl of an A record must be detected
        template = {"records": [
            {"type": "A", "host": "@", "pointsTo": "1.2.3.4", "ttl": "%myttl%"},
        ]}
        result = DomainConnectTemplates.get_variable_names(template)
        self.assertIn("myttl", result)

    def test_get_variable_names_ttl_variable_in_mx_record(self):
        # %variable% in ttl of an MX record must be detected
        template = {"records": [
            {"type": "MX", "host": "@", "pointsTo": "mail.example.com", "priority": 10, "ttl": "%mxttl%"},
        ]}
        result = DomainConnectTemplates.get_variable_names(template)
        self.assertIn("mxttl", result)

    def test_get_variable_names_priority_variable_in_mx_record(self):
        # %variable% in priority of an MX record must be detected
        template = {"records": [
            {"type": "MX", "host": "@", "pointsTo": "mail.example.com", "priority": "%mxpri%", "ttl": 300},
        ]}
        result = DomainConnectTemplates.get_variable_names(template)
        self.assertIn("mxpri", result)

    def test_get_variable_names_ttl_variable_in_srv_record(self):
        # %variable% in ttl of an SRV record must be detected
        template = {"records": [
            {"type": "SRV", "name": "_sip", "target": "sip.example.com", "protocol": "TCP",
             "service": "_sip", "priority": 10, "weight": 20, "port": 5060, "ttl": "%srvttl%"},
        ]}
        result = DomainConnectTemplates.get_variable_names(template)
        self.assertIn("srvttl", result)

    def test_get_variable_names_priority_variable_in_srv_record(self):
        # %variable% in priority of an SRV record must be detected
        template = {"records": [
            {"type": "SRV", "name": "_sip", "target": "sip.example.com", "protocol": "TCP",
             "service": "_sip", "priority": "%srvpri%", "weight": 20, "port": 5060, "ttl": 300},
        ]}
        result = DomainConnectTemplates.get_variable_names(template)
        self.assertIn("srvpri", result)

    def test_get_variable_names_weight_variable_in_srv_record(self):
        # %variable% in weight of an SRV record must be detected
        template = {"records": [
            {"type": "SRV", "name": "_sip", "target": "sip.example.com", "protocol": "TCP",
             "service": "_sip", "priority": 10, "weight": "%srvwt%", "port": 5060, "ttl": 300},
        ]}
        result = DomainConnectTemplates.get_variable_names(template)
        self.assertIn("srvwt", result)

    def test_get_variable_names_port_variable_in_srv_record(self):
        # %variable% in port of an SRV record must be detected
        template = {"records": [
            {"type": "SRV", "name": "_sip", "target": "sip.example.com", "protocol": "TCP",
             "service": "_sip", "priority": 10, "weight": 20, "port": "%srvport%", "ttl": 300},
        ]}
        result = DomainConnectTemplates.get_variable_names(template)
        self.assertIn("srvport", result)


class TestDomainConnectTemplatesGetGroupIDs(unittest.TestCase):
    def test_get_group_ids_with_groups(self):
        # Testing with multiple records having unique group IDs
        template = {
            "records": [
                {"type": "A", "groupId": "group1"},
                {"type": "CNAME", "groupId": "group2"},
                {"type": "MX", "groupId": "group1"}
            ]
        }
        groups = DomainConnectTemplates.get_group_ids(template)
        self.assertEqual(groups, ["group1", "group2"])

    def test_get_group_ids_without_groups(self):
        # Testing with records that don't have group IDs
        template = {
            "records": [
                {"type": "A"},
                {"type": "CNAME"}
            ]
        }
        groups = DomainConnectTemplates.get_group_ids(template)
        self.assertEqual(groups, [])

    def test_get_group_ids_no_records(self):
        # Testing with no records in the template
        template = {}
        groups = DomainConnectTemplates.get_group_ids(template)
        self.assertEqual(groups, [])

    def test_get_group_ids_with_duplicate_groups(self):
        # Testing with duplicate group IDs in the records
        template = {
            "records": [
                {"type": "A", "groupId": "group1"},
                {"type": "CNAME", "groupId": "group1"}
            ]
        }
        groups = DomainConnectTemplates.get_group_ids(template)
        self.assertEqual(groups, ["group1"])


class TestDomainConnectTemplatesGetTemplate(unittest.TestCase):
    """get_template: look up one template without reading the directory (#59)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.dir = os.path.join(self.root, 'templates')
        os.mkdir(self.dir)
        self.template = {'providerId': 'Example.org', 'serviceId': 'Mail', 'records': []}
        self._write('example.org.mail.json', self.template)
        self._write('example.org.web.json', {'providerId': 'example.org', 'serviceId': 'web'})
        self.dct = DomainConnectTemplates(self.dir)

    def _write(self, name, content):
        with open(os.path.join(self.dir, name), 'w', encoding='utf-8') as f:
            f.write(content if isinstance(content, str) else json.dumps(content))

    def test_found(self):
        self.assertEqual(self.template, self.dct.get_template('Example.org', 'Mail'))

    def test_v2_class(self):
        self.assertEqual(self.template,
                         v2.DomainConnectTemplates(self.dir).get_template('Example.org', 'Mail'))

    def test_ids_are_case_insensitive(self):
        # as for the file name in DomainConnect(provider_id, service_id)
        self.assertEqual(self.template, self.dct.get_template('EXAMPLE.org', 'mail'))

    def test_opens_only_the_one_file(self):
        with patch('os.listdir') as listdir, patch('builtins.open', wraps=open) as opened:
            self.dct.get_template('Example.org', 'Mail')
        listdir.assert_not_called()
        self.assertEqual([os.path.join(self.dir, 'example.org.mail.json')],
                         [c.args[0] for c in opened.call_args_list])

    def test_missing(self):
        self.assertIsNone(self.dct.get_template('example.org', 'nope'))

    def test_not_a_template(self):
        for content in ('{', '[]', '"text"', '{}', {'providerId': 'example.org'},
                        {'providerId': 1, 'serviceId': 'bad'}):
            self._write('example.org.bad.json', content)
            self.assertIsNone(self.dct.get_template('example.org', 'bad'), repr(content))

    def test_file_with_other_ids(self):
        self._write('example.org.other.json', self.template)
        self.assertIsNone(self.dct.get_template('example.org', 'other'))

    def test_same_file_name_but_other_split_of_the_ids(self):
        # "a" + "b.c" and "a.b" + "c" have the same file name
        self._write('a.b.c.json', {'providerId': 'a', 'serviceId': 'b.c'})
        self.assertIsNotNone(self.dct.get_template('a', 'b.c'))
        self.assertIsNone(self.dct.get_template('a.b', 'c'))

    def test_invalid_ids_open_no_file(self):
        with open(os.path.join(self.root, 'x.y.json'), 'w', encoding='utf-8') as f:
            json.dump({'providerId': '../x', 'serviceId': 'y'}, f)
        with patch('builtins.open') as opened:
            for bad in ('../x', '/x', 'a/b', 'a\\b', 'a\0', 'a b', 'a\n', '', 'a' * 64, None, 5):
                self.assertIsNone(self.dct.get_template(bad, 'y'), repr(bad))
                self.assertIsNone(self.dct.get_template('x', bad), repr(bad))
        opened.assert_not_called()

    def test_agrees_with_templates(self):
        listed = self.dct.templates
        self.assertEqual(2, len(listed))
        for entry in listed:
            self.assertEqual(entry['template'],
                             self.dct.get_template(entry['providerId'], entry['serviceId']))


class TestDomainConnectTemplatesUpdate(unittest.TestCase):
    @patch('os.listdir', return_value=['provider1.service1.json', 'invalid.json', 'provider2.service2.json'])
    @patch('os.path.isfile', return_value=True)
    @patch('os.path.isdir', return_value=True)
    @patch('os.access', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps({
        "providerId": "provider1", "serviceId": "service1", "records": []
    }))
    def test_update_existing_template(self,  mock_open, mock_access, mock_isfile, mock_isdir, mock_listdir):
        dct = DomainConnectTemplates('/valid/path')
        template = {"providerId": "provider1", "serviceId": "service1", "description": "foo", "records": []}

        with patch.object(dct, 'validate_template') as mock_validate:
            dct.update_template(template)
            mock_validate.assert_called_once_with(template)
            mock_open.assert_called_with('/valid/path/provider1.service1.json', "w")

            output = "";
            for _, args, _ in mock_open().write.mock_calls:
                if len(args) == 1:
                    output = output + args[0]
            out_template = json.loads(output)
            self.assertEqual(template, out_template)

    @patch('os.path.isdir', return_value=True)
    @patch('os.access', side_effect=[True, False])
    @patch('os.listdir', return_value=['provider1.service1.json', 'invalid.json', 'provider2.service2.json'])
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps({
        "providerId": "provider1", "serviceId": "service1", "records": []
    }))
    def test_update_template_folder_not_writable(self, mock_open, mock_listdir, mock_access, mock_isdir):
        dct = DomainConnectTemplates('/valid/path')
        template = {"providerId": "provider1", "serviceId": "service1", "description": "new", "records": []}

        with self.assertRaises(EnvironmentError) as context:
            dct.update_template(template)
        self.assertEqual(str(context.exception), "Cannot write to the configured template folder.")

    @patch('os.path.isdir', return_value=True)
    @patch('os.access', side_effect=[True, True])
    @patch('os.listdir', return_value=['provider1.service1.json', 'invalid.json', 'provider2.service2.json'])
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps({
        "providerId": "provider1", "serviceId": "service1", "records": []
    }))
    def test_update_template_not_found(self, mock_open, mock_listdir, mock_access, mock_isdir):
        dct = DomainConnectTemplates('/valid/path')
        # providerName/serviceName: required since #81 (Q1)
        template = {"providerId": "provider3", "providerName": "Provider 3", "serviceId": "service3",
                    "serviceName": "Service 3", "records": []}

        with self.assertRaises(InvalidTemplate) as context:
            dct.update_template(template)
        self.assertEqual(str(context.exception), "Cannot find template provider3 / service3")


class TestDomainConnectTemplatesCreate(unittest.TestCase):
    @patch('os.path.isfile', return_value=True)
    @patch('os.path.isdir', return_value=True)
    @patch('os.access', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps({}))
    def setUp(self, mock_open, mock_access, mock_isfile, mock_isdir):
        self._dct = DomainConnectTemplates('/valid/path')

    @patch('os.listdir', return_value=[])
    @patch('os.access', return_value=True)
    @patch('builtins.open', new_callable=mock_open)
    def test_create_new_template(self, mock_open, mock_access, mock_listdir):
        template = {"providerId": "provider2", "serviceId": "service2", "records": []}

        with patch.object(self._dct, 'validate_template') as mock_validate:
            self._dct.create_template(template)
            mock_validate.assert_called_once_with(template)
            mock_open.assert_has_calls([call('/valid/path/provider2.service2.json', "w")])

            output = "";
            for _, args, _ in mock_open().write.mock_calls:
                if len(args) == 1:
                    output = output + args[0]
            out_template = json.loads(output)
            self.assertEqual(template, out_template)

    @patch('os.listdir', return_value=[])
    @patch('os.access', return_value=False)
    @patch('builtins.open', new_callable=mock_open)
    def test_create_template_folder_not_writable(self, mock_open, mock_access, mock_listdir):
        template = {"providerId": "provider2", "serviceId": "service2", "content": "new content"}

        with self.assertRaises(EnvironmentError) as context:
            self._dct.create_template(template)
        self.assertEqual(str(context.exception), "Cannot write to the configured template folder.")

    @patch('os.listdir', return_value=["provider1.service1.json"])
    @patch('os.access', return_value=True)
    @patch('builtins.open', new_callable=mock_open, read_data=json.dumps(
        {"providerId": "provider1", "serviceId": "service1", "records": []}
    ))
    def test_create_template_already_exists(self, mock_open, mock_access, mock_listdir):
        # providerName/serviceName: required since #81 (Q1)
        template = {"providerId": "provider1", "providerName": "Provider 1", "serviceId": "service1",
                    "serviceName": "Service 1", "records": [], "description": "foo"}

        with self.assertRaises(InvalidTemplate) as context:
            self._dct.create_template(template)
        self.assertEqual(str(context.exception), "Template provider1 / service1 already exists.")



class TestDomainConnectTemplatesCrit(unittest.TestCase):
    """
    "crit" in validate_template / create_template / update_template (#63, D8,
    Q8): the constructor takes understood_extensions (stored as a frozenset);
    a non-None validate_template argument replaces it for that call.
    """

    def setUp(self):
        import tempfile
        self._dir = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self._dir, ignore_errors=True)

    @staticmethod
    def _template(service_id='svc', **extra):
        template = {'providerId': 'example.org', 'providerName': 'Example',
                    'serviceId': service_id, 'serviceName': 'Service', 'version': 1,
                    'records': [{'type': 'A', 'host': '@', 'pointsTo': '192.0.2.1', 'ttl': 300}]}
        template.update(extra)
        return template

    def _crit_template(self, name='vnd.example.foo', service_id='svc'):
        return self._template(service_id=service_id, crit=[name], **{name: 1})

    def _crit_record_template(self, name='vnd.example.foo'):
        template = self._template()
        template['records'][0].update({'crit': [name], name: 'x'})
        return template

    def test_default_no_extensions(self):
        dct = DomainConnectTemplates(self._dir)
        self.assertEqual(frozenset(), dct.understood_extensions)
        with self.assertRaises(InvalidTemplate):
            dct.validate_template(self._crit_template())
        with self.assertRaises(InvalidTemplate):
            dct.validate_template(self._crit_record_template())

    def test_constructor_extensions_used(self):
        dct = DomainConnectTemplates(self._dir, understood_extensions=['vnd.example.foo'])
        self.assertEqual(frozenset(['vnd.example.foo']), dct.understood_extensions)
        dct.validate_template(self._crit_template())
        dct.validate_template(self._crit_record_template())
        with self.assertRaises(InvalidTemplate):
            dct.validate_template(self._crit_template('vnd.example.bar'))

    def test_argument_replaces_constructor_extensions(self):
        dct = DomainConnectTemplates(self._dir, understood_extensions=['vnd.example.foo'])
        with self.assertRaises(InvalidTemplate):
            dct.validate_template(self._crit_template(),
                                  understood_extensions=['vnd.example.bar'])
        dct.validate_template(self._crit_template('vnd.example.bar'),
                              understood_extensions=['vnd.example.bar'])
        with self.assertRaises(InvalidTemplate):
            dct.validate_template(self._crit_template(), understood_extensions=[])
        # None keeps the constructor's set
        dct.validate_template(self._crit_template(), understood_extensions=None)

    def test_create_and_update_use_constructor_extensions(self):
        plain = DomainConnectTemplates(self._dir)
        with self.assertRaises(InvalidTemplate):
            plain.create_template(self._crit_template())
        dct = DomainConnectTemplates(self._dir, understood_extensions=('vnd.example.foo',))
        dct.create_template(self._crit_template())
        updated = self._crit_template()
        updated['serviceName'] = 'Updated'
        dct.update_template(updated)
        with self.assertRaises(InvalidTemplate):
            plain.update_template(updated)

    def test_invalid_extensions_rejected(self):
        for value in ('vnd.a', 1, [1], ['vnd.a', None]):
            with self.assertRaises(ValueError, msg=repr(value)):
                DomainConnectTemplates(self._dir, understood_extensions=value)
            dct = DomainConnectTemplates(self._dir)
            with self.assertRaises(ValueError, msg=repr(value)):
                dct.validate_template(self._template(), understood_extensions=value)


class TestGetVariableNamesDraft05(unittest.TestCase):
    """
    draft-05 Section 10.3 for DomainConnectTemplates.get_variable_names (#82).
    The same rule for get_records_variables is tested in
    test_definitions/standard-strict/draft05_template_variables_tests.yaml.
    """

    _GROUPED = {
        "records": [
            {"type": "A", "host": "@", "pointsTo": "%h%", "ttl": 300},
            {"groupId": "a", "type": "CNAME", "host": "foo", "pointsTo": "%d%", "ttl": 300},
            {"groupId": "b", "type": "TXT", "host": "@", "data": "%t%", "ttl": 300},
            {"groupId": "c", "type": "TXT", "host": "@", "data": "%u%", "ttl": 300},
        ]
    }

    def test_get_variable_names_group_includes_ungrouped(self):
        result = api_get_variable_names(STRICT, self._GROUPED, group="a")
        self.assertIn("h", result)
        self.assertIn("d", result)
        self.assertNotIn("t", result)

    def test_get_variable_names_group_list(self):
        result = DomainConnectTemplates.get_variable_names(self._GROUPED, group=["a", "b"])
        self.assertIn("h", result)
        self.assertIn("d", result)
        self.assertIn("t", result)
        self.assertNotIn("u", result)

    def test_get_variable_names_group_no_match_raises_strict(self):
        with self.assertRaises(InvalidGroupId):
            api_get_variable_names(STRICT, self._GROUPED, group="nope")

    def test_get_variable_names_group_no_match_legacy(self):
        result = api_get_variable_names(LEGACY, self._GROUPED, group="nope")
        self.assertEqual(result, {"h": None})


if __name__ == '__main__':
    unittest.main()
