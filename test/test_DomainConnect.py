# coding=utf-8
"""
Python-specific API tests for the domainconnectzone library.

Data-driven protocol compliance tests (record processing, variable
substitution, conflict rules, etc.) live in compliance_tests.yaml and are
executed by test_compliance.py.  This file covers only tests that are
tightly coupled to the Python API surface:
  - DomainConnect constructor / loading behaviour
  - verify_sig / is_sig_required
  - prompt() (deprecated helper)
  - is_custom_record_type() and get_records_variables() (validator helpers)
"""
import os
import shutil
import stat
import sys
import tempfile
import unittest

from domainconnectzone import *
from domainconnectzone.DomainConnectImpl import get_records_variables, process_records, \
    tokenize_template_string, TOKEN_LITERAL, TOKEN_VARIABLE, \
    is_active_record, get_active_records, check_group_ids_match
from domainconnectzone.validate import is_valid_underscore_label, is_valid_domain_name, \
    is_valid_pubkey_domain, is_valid_host_list, is_valid_srv_protocol, is_valid_srv_service, \
    is_valid_record_name, domain_name_key

if sys.version_info >= (3, 3):
    from unittest.mock import patch
else:
    from mock import patch


class DomainConnectTests(unittest.TestCase):
    def setUp(self):
        self.template_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'compliance', 'templates')

    def tearDown(self):
        pass

    # ------------------------------------------------------------------
    # Signature helpers (DNS-mocked; not suitable for language-agnostic YAML)
    # ------------------------------------------------------------------
    def _test_sig(self, title, provider_id, service_id, qs, sig, key, ignore_signature, expected):
        dc = DomainConnect(provider_id, service_id, self.template_dir)
        passed = False
        try:
            dc.verify_sig(qs, sig, key, ignore_signature)
            if expected:
                passed = True
        except InvalidSignature:
            if not expected:
                passed = True
        self.assertTrue(passed, title)

    def _test_sig_tests(self):
        sig = ('LyCE+7H0zr/XHaxX36pdD1eSQENRiGTFxm79m7A5NLDPiUKLe71IrsEgnDLN76ndQcLTZlr4'
               '+HhpWzKZKyFl9ieEpNzZlDHRp35H83Erhm0eDctUmI1Zct51alZ8RuTL+aa29WC+AM7+gSpnL/AHl9mxckyeEuFFqXcl'
               '/3ShwK2F9x/7r+cICefiUEzsZN3EuqOvwqQkBSqcdVy/ohjNAG/InYAYSX+0fUK9UNQfQYkuPqOAptPRjX+hUnYsXUk'
               '/eQq16aX7TzhZm+eEq+En+oiEgh7qps1yvGbJm6QXKovan/sqng40R6FBP3R3dvfZC6QrfCUtGpQ8c0D0S5oLBw==')
        key = '_dck1'
        qs = 'domain=arnoldblinn.com&RANDOMTEXT=shm%3A1551036164%3Ahello&IP=132.148.25.185&host=bar'
        self._test_sig('Passed Sig', 'exampleservice.domainconnect.org', 'template2', qs, sig, key, False, True)

        sig = ('BADE+7H0zr/XHaxX36pdD1eSQENRiGTFxm79m7A5NLDPiUKLe71IrsEgnDLN76ndQcLTZlr4'
               '+HhpWzKZKyFl9ieEpNzZlDHRp35H83Erhm0eDctUmI1Zct51alZ8RuTL+aa29WC+AM7+gSpnL/AHl9mxckyeEuFFqXcl'
               '/3ShwK2F9x/7r+cICefiUEzsZN3EuqOvwqQkBSqcdVy/ohjNAG/InYAYSX+0fUK9UNQfQYkuPqOAptPRjX+hUnYsXUk'
               '/eQq16aX7TzhZm+eEq+En+oiEgh7qps1yvGbJm6QXKovan/sqng40R6FBP3R3dvfZC6QrfCUtGpQ8c0D0S5oLBw==')
        self._test_sig('Failed Sig', 'exampleservice.domainconnect.org', 'template2', qs, sig, key, False, False)

        self._test_sig('Missing Sig', 'exampleservice.domainconnect.org', 'template2', qs, None, None, False, False)

        self._test_sig('Ignore Sig', 'exampleservice.domainconnect.org', 'template2', None, None, None, True, True)

    # ------------------------------------------------------------------
    # Constructor / template loading
    # ------------------------------------------------------------------
    def test_DomainConnectClass_not_existing_template_default_dir(self):
        with self.assertRaises(InvalidTemplate):
            DomainConnect('foo', "bar")

    PROVIDER_ID = 'provider.example.com'
    SERVICE_ID = 'service1'
    TEMPLATE_JSON = '{"providerId": "provider.example.com", "serviceId": "service1"}'

    def _make_template_dir(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory)
        return directory

    @staticmethod
    def _template_path(directory, provider_id, service_id):
        return os.path.join(directory, provider_id + '.' + service_id + '.json')

    def _write_template_file(self, directory, provider_id, service_id, content):
        path = self._template_path(directory, provider_id, service_id)
        with open(path, 'w') as f:
            f.write(content)
        return path

    def test_DomainConnectClass_template_file_loaded(self):
        directory = self._make_template_dir()
        self._write_template_file(directory, self.PROVIDER_ID, self.SERVICE_ID, self.TEMPLATE_JSON)

        dc = DomainConnect(self.PROVIDER_ID, self.SERVICE_ID, directory)

        self.assertEqual(dc.data, {"providerId": self.PROVIDER_ID, "serviceId": self.SERVICE_ID})
        self.assertEqual(dc.provider_id, self.PROVIDER_ID)
        self.assertEqual(dc.service_id, self.SERVICE_ID)

    def test_DomainConnectClass_template_file_lookup_is_case_insensitive(self):
        # Template files are stored with lowercase names; providerId and serviceId
        # passed in mixed case must still resolve to that file.
        directory = self._make_template_dir()
        self._write_template_file(directory, self.PROVIDER_ID, self.SERVICE_ID, self.TEMPLATE_JSON)

        dc = DomainConnect('Provider.EXAMPLE.com', 'Service1', directory)

        self.assertEqual(dc.data, {"providerId": self.PROVIDER_ID, "serviceId": self.SERVICE_ID})

    def test_DomainConnectClass_template_file_missing(self):
        directory = self._make_template_dir()
        expected_path = os.path.abspath(self._template_path(directory, self.PROVIDER_ID, self.SERVICE_ID))

        with self.assertRaises(InvalidTemplate) as ctx:
            DomainConnect(self.PROVIDER_ID, self.SERVICE_ID, directory)
        self.assertIn(expected_path, str(ctx.exception))

    def test_DomainConnectClass_template_dir_missing(self):
        directory = os.path.join(self._make_template_dir(), 'does_not_exist')

        with self.assertRaises(InvalidTemplate):
            DomainConnect(self.PROVIDER_ID, self.SERVICE_ID, directory)

    @unittest.skipIf(os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0),
                     'file permissions not enforceable on Windows or as root')
    def test_DomainConnectClass_template_file_unreadable(self):
        directory = self._make_template_dir()
        path = self._write_template_file(directory, self.PROVIDER_ID, self.SERVICE_ID, self.TEMPLATE_JSON)
        os.chmod(path, 0)
        self.addCleanup(os.chmod, path, stat.S_IRUSR | stat.S_IWUSR)

        with self.assertRaises(InvalidTemplate) as ctx:
            DomainConnect(self.PROVIDER_ID, self.SERVICE_ID, directory)
        self.assertIn(os.path.abspath(path), str(ctx.exception))

    def test_DomainConnectClass_template_file_is_directory(self):
        directory = self._make_template_dir()
        path = self._template_path(directory, self.PROVIDER_ID, self.SERVICE_ID)
        os.mkdir(path)

        with self.assertRaises(InvalidTemplate) as ctx:
            DomainConnect(self.PROVIDER_ID, self.SERVICE_ID, directory)
        self.assertIn(os.path.abspath(path), str(ctx.exception))

    def test_DomainConnectClass_template_file_malformed_json(self):
        directory = self._make_template_dir()
        path = self._write_template_file(directory, self.PROVIDER_ID, self.SERVICE_ID, '{"providerId": ')

        with self.assertRaises(InvalidTemplate) as ctx:
            DomainConnect(self.PROVIDER_ID, self.SERVICE_ID, directory)
        self.assertIn(os.path.abspath(path), str(ctx.exception))

    def test_DomainConnectClass_custom_template(self):
        dc = DomainConnect(None, None, template={"providerId": "foo", 'serviceId': "ser"})
        self.assertEqual(dc.data, {"providerId": "foo", 'serviceId': "ser"})

    def test_DomainConnectClass_verify_sig(self):
        dc = DomainConnect(None, None, template={"providerId": "foo", 'serviceId': "ser",
                                                 "syncPubKeyDomain": "exampleservice.domainconnect.org"})
        query_string = "a=1&b=2&ip=10.10.10.10&domain=foobar.com"
        signature = ("rxWqGP0qPPzaj+9zukKC/jZqz4ic7bHO62GyGlxqcnz6s9/tEPJccwJfku8jD9ofK3eTJpKJLTsYN00SN9qyx0YXVT8baPtkavMpT"
                     "+epcuDaUbcyXo270s7RQmwPAo0C8I1NLodGbzTUvTktwdgZPRT3Oda1Hyk7eFJetmocLv6iGICAsPkCf32C8EcQcxYjQ56ytINIn"
                     "FQwKOLuZr8g3AMNOVX73Qu3rnuB4Zl2BKOQi9dikzUxOyAsOLMUrWLbXthpwJ2cl5ek2QSg9KX+2WhEyQmaaJWveYVkYCRL1ckMk"
                     "q35pIq++RJI48CbTIQPPh2VdqZsUSu16fKztrt9pw==")
        key = "_dck1"
        dc.verify_sig(query_string, signature, key)

        with self.assertRaises(InvalidSignature) as ex:
            dc.verify_sig(None, signature, key)
        self.assertEqual("Missing data for signature verification", str(ex.exception))

        with self.assertRaises(InvalidSignature) as ex:
            dc.verify_sig(query_string, None, key)
        self.assertEqual("Missing data for signature verification", str(ex.exception))

        with self.assertRaises(InvalidSignature) as ex:
            dc.verify_sig(query_string, signature, None)
        self.assertEqual("Missing data for signature verification", str(ex.exception))

        with self.assertRaises(InvalidSignature) as ex:
            dc.verify_sig(query_string, signature, "_not-existing-key")
        self.assertEqual(
            "Unable to get public key for template/key from _not-existing-key.exampleservice.domainconnect.org",
            str(ex.exception))

        with self.assertRaises(InvalidSignature) as ex:
            dc.verify_sig(query_string + "&blah=blah", signature, key)
        self.assertEqual("Signature not valid", str(ex.exception))

    def test_DomainConnectClass_verify_sig_key_with_underscores_rejected(self):
        # draft-05 #83: an underscore label allows only letters, digits and
        # hyphens after the "_"; such keys are rejected before any DNS lookup.
        dc = DomainConnect(None, None, template={"providerId": "foo", 'serviceId': "ser",
                                                 "syncPubKeyDomain": "exampleservice.domainconnect.org"})
        for key in ["_not_existing_key", "_dck_1"]:
            with self.subTest(key=key):
                with patch('dns.resolver.resolve') as mock_resolve:
                    with self.assertRaises(InvalidSignature) as ex:
                        dc.verify_sig("a=1&b=2", "c2ln", key)
                    self.assertEqual("Invalid key: " + repr(key), str(ex.exception))
                    mock_resolve.assert_not_called()

    def test_is_sig_required(self):
        dc = DomainConnect(template={'providerId': "foo.com", 'serviceId': "bar",
                                     'syncPubKeyDomain': 'example.com'})
        self.assertTrue(dc.is_sig_required(), "case: signature is required")

        dc = DomainConnect(template={'providerId': "foo.com", 'serviceId': "bar"})
        self.assertFalse(dc.is_sig_required(), "case: signature is not required")

    def test_domain_connect_class_constructor(self):
        with self.assertRaises(InvalidTemplate, msg="No parameters"):
            DomainConnect()
        with self.assertRaises(InvalidTemplate, msg="Just serviceId"):
            DomainConnect(service_id='foo')
        with self.assertRaises(InvalidTemplate, msg="Just providerId"):
            DomainConnect(provider_id='bar')
        with self.assertRaises(InvalidTemplate, msg="Just providerId positional"):
            DomainConnect('foo')

        dc = DomainConnect('exampleservice.domainconnect.org', 'template1', self.template_dir)
        self.assertEqual(dc.provider_id, "exampleservice.domainconnect.org")
        self.assertEqual(dc.service_id, "template1")

        dc = DomainConnect(
            template={
                'providerId': "foo.com",
                'providerName': 'Foo provider',
                'serviceId': "bar",
                'serviceName': 'Bar service',
                'variableDescription': 'Variable description',
                'records': [
                    {"type": "TXT", "host": "@", "data": "%param1%", "ttl": 1800},
                    {"type": "TXT", "host": "@", "data": "%param2%", "ttl": 1800},
                ]
            }
        )
        self.assertEqual(dc.provider_id, "foo.com")
        self.assertEqual(dc.service_id, "bar")

    # ------------------------------------------------------------------
    # Deprecated prompt() helper
    # ------------------------------------------------------------------
    @patch('domainconnectzone.DomainConnectImpl.raw_input', side_effect=['value1'])
    def test_prompt(self, mock_input):
        data = {
            'providerId': "foo.com",
            'providerName': 'Foo provider',
            'serviceId': "bar",
            'serviceName': 'Bar service',
            'variableDescription': 'Variable description',
            'records': [
                {"type": "TXT", "host": "@", "data": "%param1%", "ttl": 1800}
            ]
        }
        dc = DomainConnect(template=data)
        params = dc.prompt()
        self.assertEqual(params, {'param1': 'value1'})

    # ------------------------------------------------------------------
    # Validator helpers (not suitable for language-agnostic YAML tests)
    # ------------------------------------------------------------------
    def test_custom_record_type_empty_string_rejected(self):
        from domainconnectzone.validate import is_custom_record_type
        self.assertFalse(is_custom_record_type(''))
        self.assertFalse(is_custom_record_type(None))

    def test_custom_record_type_get_records_variables(self):
        template_records = [
            {'type': 'CAA',    'host': '@',          'data': '0 issue "%issuer%"', 'ttl': 3600},
            {'type': 'TYPE99', 'host': '%subdomain%', 'data': 'static',             'ttl': 300},
        ]
        params = get_records_variables(template_records)
        self.assertIn('issuer', params)
        self.assertIn('subdomain', params)
        self.assertIsNone(params['issuer'])
        self.assertIsNone(params['subdomain'])


class VariableTokenizerTests(unittest.TestCase):
    """
    tokenize_template_string(): the shared variable grammar of draft-05 §3
    with the %% escape (decision D2, issue #69).  Protocol behaviour is
    tested in the YAML suites; this covers the Python API of the tokenizer.
    """

    L = TOKEN_LITERAL
    V = TOKEN_VARIABLE

    def test_plain_text(self):
        self.assertEqual(tokenize_template_string('abc'), [(self.L, 'abc')])

    def test_empty(self):
        self.assertEqual(tokenize_template_string(''), [])

    def test_single_variable(self):
        self.assertEqual(tokenize_template_string('%a%'), [(self.V, 'a')])

    def test_variable_name_charset(self):
        self.assertEqual(tokenize_template_string('%My-var_1%'), [(self.V, 'My-var_1')])

    def test_text_and_variables(self):
        self.assertEqual(tokenize_template_string('x.%a%.y.%domain%'),
                         [(self.L, 'x.'), (self.V, 'a'), (self.L, '.y.'), (self.V, 'domain')])

    def test_adjacent_variables(self):
        self.assertEqual(tokenize_template_string('%a%%b%'), [(self.V, 'a'), (self.V, 'b')])

    def test_escape_is_literal(self):
        self.assertEqual(tokenize_template_string('100%%'), [(self.L, '100%')])

    def test_escape_merges_into_one_literal(self):
        self.assertEqual(tokenize_template_string('a%%2Bb%%40c'), [(self.L, 'a%2Bb%40c')])

    def test_double_escape(self):
        self.assertEqual(tokenize_template_string('%%%%'), [(self.L, '%%')])

    def test_escape_then_variable(self):
        self.assertEqual(tokenize_template_string('%%%a%'), [(self.L, '%'), (self.V, 'a')])

    def test_variable_then_escape(self):
        self.assertEqual(tokenize_template_string('%a%%%'), [(self.V, 'a'), (self.L, '%')])

    def test_lone_percent_rejected(self):
        for value in ('%', 'pct=100%', '%a', 'a%b', '%%%', '%%a%'):
            with self.subTest(value=value):
                with self.assertRaises(InvalidTemplate):
                    tokenize_template_string(value)

    def test_invalid_variable_name_rejected(self):
        for value in ('%a b%', '%a.b%', '%ä%', '%{i}%', '%@%'):
            with self.subTest(value=value):
                with self.assertRaises(InvalidTemplate):
                    tokenize_template_string(value)

    def test_field_name_in_error(self):
        with self.assertRaises(InvalidTemplate) as ctx:
            tokenize_template_string('100%', 'data')
        self.assertIn('data', str(ctx.exception))


class GetRecordsVariablesGrammarTests(unittest.TestCase):
    """
    get_records_variables() uses the variable grammar of tokenize_template_string()
    (decision D2, issue #69) in both compliance modes, for every RR type.
    """

    @staticmethod
    def _record(rr_type, value):
        if rr_type == 'SRV':
            return {'type': 'SRV', 'name': '@', 'service': '_sip', 'protocol': '_tcp',
                    'priority': 10, 'weight': 20, 'port': 5060, 'target': value, 'ttl': 300}
        if rr_type in ('TXT', 'CAA'):
            return {'type': rr_type, 'host': '@', 'data': value, 'ttl': 300}
        return {'type': rr_type, 'host': '@', 'pointsTo': value, 'ttl': 300}

    _TYPES = ['A', 'AAAA', 'CNAME', 'APEXCNAME', 'TXT', 'MX', 'NS', 'SRV', 'CAA']

    def test_escape_is_not_a_variable(self):
        for mode in ('legacy', 'standard-strict'):
            for rr_type in self._TYPES:
                with self.subTest(mode=mode, rr_type=rr_type):
                    record = self._record(rr_type, 'x%%y.%a%')
                    if rr_type == 'MX':
                        record['priority'] = 10
                    params = get_records_variables([record], compliance_mode=mode)
                    self.assertEqual(set(params), {'a'})

    def test_invalid_variable_name_rejected(self):
        for mode in ('legacy', 'standard-strict'):
            for rr_type in self._TYPES:
                with self.subTest(mode=mode, rr_type=rr_type):
                    record = self._record(rr_type, '%a b%')
                    if rr_type == 'MX':
                        record['priority'] = 10
                    with self.assertRaises(InvalidTemplate):
                        get_records_variables([record], compliance_mode=mode)

    def test_lone_percent_rejected(self):
        for mode in ('legacy', 'standard-strict'):
            for rr_type in self._TYPES:
                with self.subTest(mode=mode, rr_type=rr_type):
                    record = self._record(rr_type, 'x%%%')
                    if rr_type == 'MX':
                        record['priority'] = 10
                    with self.assertRaises(InvalidTemplate):
                        get_records_variables([record], compliance_mode=mode)


class DomainConnectDraft05Tests(unittest.TestCase):
    """
    draft-05 tests bound to the Python API (#82).  Protocol behaviour is
    tested in the YAML suites (see test_definitions/standard-strict/).
    """

    _RECORDS = [
        {'type': 'A',   'host': '@', 'pointsTo': '%ip%', 'ttl': 300},
        {'type': 'TXT', 'host': '@', 'data': '%v1%', 'ttl': 300, 'groupId': 'g1'},
    ]

    def test_get_records_variables_single_group_string(self):
        # A single group as a string stays accepted for compatibility.
        params = get_records_variables(self._RECORDS, 'g1')
        self.assertEqual(set(params), {'ip', 'v1'})

    def test_get_records_variables_prints_nothing(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            get_records_variables(self._RECORDS)
        self.assertEqual(out.getvalue(), '')


class ComplianceModeTests(unittest.TestCase):
    """
    compliance_mode (#90): "standard-strict" follows draft-05, "legacy" keeps
    the pre-draft-05 behaviour where draft-05 changes an existing outcome.
    The YAML harnesses run test_definitions/standard-strict/ and
    test_definitions/legacy/ in these two modes.
    """

    _TEMPLATE = {'providerId': 'foo.com', 'serviceId': 'bar', 'records': []}
    _RECORDS = [{'type': 'A', 'host': '@', 'pointsTo': '%ip%', 'ttl': 300}]
    _MODES = ('standard-strict', 'legacy')

    def test_constructor_accepts_modes(self):
        for mode in self._MODES:
            DomainConnect(template=self._TEMPLATE, compliance_mode=mode)

    def test_constructor_rejects_unknown_mode(self):
        with self.assertRaises(ValueError):
            DomainConnect(template=self._TEMPLATE, compliance_mode='strict')

    def test_process_records_accepts_modes(self):
        for mode in self._MODES:
            process_records(self._RECORDS, [], 'foo.com', '', {'ip': '127.0.0.1'},
                            (), compliance_mode=mode)

    def test_process_records_rejects_unknown_mode(self):
        with self.assertRaises(ValueError):
            process_records(self._RECORDS, [], 'foo.com', '', {'ip': '127.0.0.1'},
                            (), compliance_mode='strict')

    def test_get_records_variables_accepts_modes(self):
        for mode in self._MODES:
            self.assertIn('ip', get_records_variables(self._RECORDS, compliance_mode=mode))

    def test_get_records_variables_rejects_unknown_mode(self):
        with self.assertRaises(ValueError):
            get_records_variables(self._RECORDS, compliance_mode='strict')

    # --- default (5.0.0): standard-strict -----------------------------------

    _GROUPED = [{'type': 'A', 'host': '@', 'pointsTo': '%ip%', 'ttl': 300,
                 'groupId': 'g1'}]

    def test_default_constant_is_standard_strict(self):
        from domainconnectzone.checks import DEFAULT_COMPLIANCE_MODE
        self.assertEqual('standard-strict', DEFAULT_COMPLIANCE_MODE)

    def test_constructor_default_is_standard_strict(self):
        self.assertEqual('standard-strict',
                         DomainConnect(template=self._TEMPLATE).compliance_mode)

    def test_process_records_default_is_standard_strict(self):
        # strict: a group id matching no record raises InvalidGroupId (#66)
        with self.assertRaises(InvalidGroupId):
            process_records(self._GROUPED, [], 'foo.com', '', {'ip': '127.0.0.1'},
                            ['nope'])

    def test_process_records_default_writes_dc2(self):
        new, _, _ = process_records(self._RECORDS, [], 'foo.com', '', {'ip': '127.0.0.1'},
                                    None, multi_aware=True, provider_id='foo.com',
                                    service_id='bar', unique_id='u1')
        self.assertIn('_dc2', new[0])
        self.assertNotIn('_dc', new[0])

    def test_get_records_variables_default_is_standard_strict(self):
        with self.assertRaises(InvalidGroupId):
            get_records_variables(self._GROUPED, group=['nope'])

    def test_get_variable_names_default_is_standard_strict(self):
        template = dict(self._TEMPLATE, records=self._GROUPED)
        with self.assertRaises(InvalidGroupId):
            DomainConnectTemplates.get_variable_names(template, group=['nope'])

    def test_is_active_record_default_is_standard_strict(self):
        # strict: '' counts as "not supplied" (#67)
        self.assertTrue(is_active_record(self._GROUPED[0], ['']))


class TemplateSpecVersionTests(unittest.TestCase):
    """
    templateSpecVersion (#64, draft-05 §6.1.1): an unsupported version is
    rejected by apply_template in both compliance modes; absent means 1.
    The only supported version is the JSON integer 1 (§6.1: Integer,
    dc-version syntax).
    """

    _MODES = ('standard-strict', 'legacy')
    _RECORDS = [{'type': 'A', 'host': '@', 'pointsTo': '192.0.2.1', 'ttl': 300}]

    def _template(self, **extra):
        template = {'providerId': 'example.org', 'serviceId': 'svc',
                    'records': [dict(r) for r in self._RECORDS]}
        template.update(extra)
        return template

    def _apply(self, template, mode):
        dc = DomainConnect(template=template, compliance_mode=mode)
        return dc.apply_template([], 'example.com', '', {})

    def test_version_1_applied(self):
        for mode in self._MODES:
            new, deleted, final = self._apply(self._template(templateSpecVersion=1), mode)
            self.assertEqual(1, len(new), mode)

    def test_version_absent_applied(self):
        for mode in self._MODES:
            new, deleted, final = self._apply(self._template(), mode)
            self.assertEqual(1, len(new), mode)

    def test_unsupported_versions_rejected(self):
        for value in (2, 0, -1, '1', '2', 1.0, True, None, [1]):
            for mode in self._MODES:
                with self.assertRaises(InvalidTemplate, msg='{!r} {}'.format(value, mode)):
                    self._apply(self._template(templateSpecVersion=value), mode)

    def test_unsupported_version_does_not_touch_zone(self):
        zone = [{'type': 'A', 'name': '@', 'data': '192.0.2.9', 'ttl': 300}]
        dc = DomainConnect(template=self._template(templateSpecVersion=2))
        with self.assertRaises(InvalidTemplate):
            dc.apply_template(zone, 'example.com', '', {})
        self.assertNotIn('_delete', zone[0])


class ApplyModeTests(unittest.TestCase):
    """
    apply_template mode / syncBlock (#65, decision D1): mode "sync" (default)
    refuses a template with syncBlock true; mode "async" ignores syncBlock.
    Only the JSON boolean true blocks.  An unknown mode raises ValueError.
    Applies in both compliance modes.
    """

    _COMPLIANCE_MODES = ('standard-strict', 'legacy')
    _RECORDS = [{'type': 'A', 'host': '@', 'pointsTo': '192.0.2.1', 'ttl': 300}]

    def _template(self, **extra):
        template = {'providerId': 'example.org', 'serviceId': 'svc',
                    'records': [dict(r) for r in self._RECORDS]}
        template.update(extra)
        return template

    def _apply(self, template, compliance_mode, zone=None, host='', **kwargs):
        dc = DomainConnect(template=template, compliance_mode=compliance_mode)
        return dc.apply_template(zone if zone is not None else [],
                                 'example.com', host, {}, **kwargs)

    def test_syncblock_true_rejected_in_sync_mode(self):
        for cm in self._COMPLIANCE_MODES:
            with self.assertRaises(InvalidTemplate, msg=cm):
                self._apply(self._template(syncBlock=True), cm)
            with self.assertRaises(InvalidTemplate, msg=cm):
                self._apply(self._template(syncBlock=True), cm, mode='sync')

    def test_syncblock_true_applied_in_async_mode(self):
        for cm in self._COMPLIANCE_MODES:
            new, deleted, final = self._apply(self._template(syncBlock=True), cm, mode='async')
            self.assertEqual(1, len(new), cm)

    def test_syncblock_non_boolean_does_not_block(self):
        for value in (False, None, 'true', 1, 'false', [True]):
            for cm in self._COMPLIANCE_MODES:
                new, deleted, final = self._apply(self._template(syncBlock=value), cm)
                self.assertEqual(1, len(new), '{!r} {}'.format(value, cm))

    def test_unknown_mode_rejected(self):
        for value in ('bogus', 'SYNC', 'Async', '', None, True, 1):
            for cm in self._COMPLIANCE_MODES:
                with self.assertRaises(ValueError, msg='{!r} {}'.format(value, cm)):
                    self._apply(self._template(), cm, mode=value)

    def test_syncblock_rejection_does_not_touch_zone(self):
        zone = [{'type': 'A', 'name': '@', 'data': '192.0.2.9', 'ttl': 300}]
        with self.assertRaises(InvalidTemplate):
            self._apply(self._template(syncBlock=True), 'legacy', zone=zone)
        self.assertNotIn('_delete', zone[0])

    def test_order_mode_before_template_spec_version(self):
        with self.assertRaises(ValueError):
            self._apply(self._template(templateSpecVersion=2, syncBlock=True),
                        'legacy', mode='bogus')

    def test_order_syncblock_before_host_required(self):
        with self.assertRaises(InvalidTemplate):
            self._apply(self._template(syncBlock=True, hostRequired=True), 'legacy')

    def test_order_syncblock_before_signature(self):
        with self.assertRaises(InvalidTemplate):
            self._apply(self._template(syncBlock=True, syncPubKeyDomain='keys.example.net'),
                        'legacy')

    def test_async_ignore_signature_with_sig_and_key(self):
        template = self._template(syncPubKeyDomain='keys.example.net')
        new, deleted, final = self._apply(template, 'legacy', mode='async',
                                          qs='a=b', sig='bogus', key='_dck1',
                                          ignore_signature=True)
        self.assertEqual(1, len(new))

    def test_async_ignore_signature_with_only_key(self):
        template = self._template(syncPubKeyDomain='keys.example.net')
        new, deleted, final = self._apply(template, 'legacy', mode='async',
                                          key='_dck1', ignore_signature=True)
        self.assertEqual(1, len(new))

    def test_sync_ignore_signature_without_sig(self):
        template = self._template(syncPubKeyDomain='keys.example.net')
        new, deleted, final = self._apply(template, 'legacy', mode='sync',
                                          ignore_signature=True)
        self.assertEqual(1, len(new))


class SyncPubKeyDomainTests(unittest.TestCase):
    """
    #80: syncPubKeyDomain (dc-pubkey-domain) / syncRedirectDomain (dc-host-list)
    helpers in validate.py, and the apply_template pre-flight check of
    syncPubKeyDomain (user decision Q5): InvalidTemplate whenever a signature is
    verified, immediately before signature verification, in both compliance
    modes; not with ignore_signature, not in async without sig/key.
    """

    _COMPLIANCE_MODES = ('standard-strict', 'legacy')

    def _template(self, **extra):
        template = {'providerId': 'example.org', 'serviceId': 'svc',
                    'records': [{'type': 'A', 'host': '@', 'pointsTo': '192.0.2.1', 'ttl': 300}]}
        template.update(extra)
        return template

    def _apply(self, template, compliance_mode, host='', **kwargs):
        dc = DomainConnect(template=template, compliance_mode=compliance_mode)
        return dc.apply_template([], 'example.com', host, {}, **kwargs)

    def test_helpers_accept(self):
        self.assertTrue(is_valid_underscore_label('_dck'))
        self.assertTrue(is_valid_underscore_label('_' + 'a' * 62))
        self.assertTrue(is_valid_domain_name('example.com'))
        self.assertTrue(is_valid_domain_name('bücher.de'))
        self.assertTrue(is_valid_domain_name('example.xn--p1ai'))
        self.assertTrue(is_valid_pubkey_domain('_a._dck.example.com'))
        self.assertTrue(is_valid_pubkey_domain('keys.example.com'))
        self.assertTrue(is_valid_host_list('example.org'))
        self.assertTrue(is_valid_host_list('example.org , bücher.de,example.net'))

    def test_helpers_reject(self):
        for label in ('_', '_a_b', 'dck', '_' + 'a' * 63, '', None, 5):
            self.assertFalse(is_valid_underscore_label(label), repr(label))
        for name in ('_dck.example.com', 'localhost', 'example.com.', '192.0.2.1',
                     'Bücher.de', 'xn--zz.com', '', None, 5, b'example.com'):
            self.assertFalse(is_valid_domain_name(name), repr(name))
        for name in ('keys._dck.example.com', '_dck.com', '', None, 5):
            self.assertFalse(is_valid_pubkey_domain(name), repr(name))
        for value in ('', 'a.org,', 'a.org,,b.org', ' a.org', 'a.org\t,b.org',
                      '_x.a.org', None, 5, ['a.org']):
            self.assertFalse(is_valid_host_list(value), repr(value))

    def test_invalid_pubkey_domain_rejected_before_signature(self):
        for cm in self._COMPLIANCE_MODES:
            template = self._template(syncPubKeyDomain='keys..example.net')
            with self.assertRaises(InvalidTemplate, msg=cm):
                self._apply(template, cm)
            with self.assertRaises(InvalidTemplate, msg=cm):
                self._apply(template, cm, mode='async', qs='a=b', sig='bogus', key='_dck1')

    def test_non_string_pubkey_domain_rejected(self):
        for value in (5, ['keys.example.net'], True):
            for cm in self._COMPLIANCE_MODES:
                with self.assertRaises(InvalidTemplate, msg='{!r} {}'.format(value, cm)):
                    self._apply(self._template(syncPubKeyDomain=value), cm)

    def test_invalid_pubkey_domain_not_checked_without_verification(self):
        for cm in self._COMPLIANCE_MODES:
            template = self._template(syncPubKeyDomain='keys..example.net')
            new, deleted, final = self._apply(template, cm, ignore_signature=True)
            self.assertEqual(1, len(new), cm)
            new, deleted, final = self._apply(template, cm, mode='async')
            self.assertEqual(1, len(new), cm)

    def test_invalid_pubkey_domain_no_dns_query(self):
        template = self._template(syncPubKeyDomain='keys.example.net.')
        with patch('domainconnectzone.DomainConnectImpl.get_publickey') as gp:
            with self.assertRaises(InvalidTemplate):
                self._apply(template, 'legacy', qs='a=b', sig='bogus', key='_dck1')
            gp.assert_not_called()

    def test_order_host_required_before_pubkey_domain(self):
        for cm in self._COMPLIANCE_MODES:
            template = self._template(syncPubKeyDomain='keys..example.net', hostRequired=True)
            with self.assertRaises(HostRequired, msg=cm):
                self._apply(template, cm)


class CritTests(unittest.TestCase):
    """
    "crit" must-understand markers (#63, decision D8, draft-05 §6.1.1,
    §6.2.1), in both compliance modes.  Every draft-05 template property and
    record field is understood; callers declare more names with
    understood_extensions.  A listed name that is present (whatever its value)
    and not understood rejects the whole template with InvalidTemplate, also
    on records excluded by group filtering.  The draft-05 YAML cases cover
    standard-strict; these tests pin legacy and the Python API.
    """

    _MODES = ('standard-strict', 'legacy')
    _RECORDS = [{'type': 'A', 'host': '@', 'pointsTo': '192.0.2.1', 'ttl': 300}]

    _TEMPLATE_PROPERTIES = (
        'providerId', 'providerName', 'serviceId', 'serviceName', 'version',
        'templateSpecVersion', 'logoUrl', 'description', 'variableDescription',
        'syncBlock', 'shared', 'sharedProviderName', 'sharedServiceName',
        'syncPubKeyDomain', 'syncRedirectDomain', 'multiInstance',
        'warnPhishing', 'hostRequired', 'crit', 'records')

    _RECORD_FIELDS = (
        'type', 'groupId', 'essential', 'host', 'name', 'pointsTo', 'ttl',
        'data', 'txtConflictMatchingMode', 'txtConflictMatchingPrefix',
        'priority', 'weight', 'port', 'protocol', 'service', 'target',
        'spfRules', 'crit')

    # one record per RR type (SRV uses name), plus SPFM
    _TYPED_RECORDS = [
        {'type': 'A', 'host': '@', 'pointsTo': '192.0.2.1', 'ttl': 300},
        {'type': 'AAAA', 'host': '@', 'pointsTo': '2001:db8::1', 'ttl': 300},
        {'type': 'CNAME', 'host': 'www', 'pointsTo': 'target.example.net', 'ttl': 300},
        {'type': 'APEXCNAME', 'host': '@', 'pointsTo': 'target.example.net', 'ttl': 300},
        {'type': 'TXT', 'host': '@', 'data': 'hello', 'ttl': 300},
        {'type': 'MX', 'host': '@', 'pointsTo': 'mx.example.net', 'priority': 10, 'ttl': 300},
        {'type': 'NS', 'host': 'sub', 'pointsTo': 'ns1.example.net', 'ttl': 300},
        {'type': 'SRV', 'name': '@', 'service': '_sip', 'protocol': '_tcp', 'priority': 10,
         'weight': 20, 'port': 5060, 'target': 'sip.example.net', 'ttl': 300},
        {'type': 'CAA', 'host': '@', 'data': '0 issue "ca.example.net"', 'ttl': 300},
        {'type': 'SPFM', 'host': '@', 'spfRules': 'include:spf.example.net'},
    ]

    def _template(self, records=None, **extra):
        template = {'providerId': 'example.org', 'serviceId': 'svc',
                    'records': [dict(r) for r in (records or self._RECORDS)]}
        template.update(extra)
        return template

    def _apply(self, template, mode, zone=None, host='', understood_extensions=None,
               **kwargs):
        ctor = {'compliance_mode': mode}
        if understood_extensions is not None:
            ctor['understood_extensions'] = understood_extensions
        dc = DomainConnect(template=template, **ctor)
        return dc.apply_template(zone if zone is not None else [],
                                 'example.com', host, {}, **kwargs)

    def _process(self, records, mode, group_ids=(), **kwargs):
        return process_records(records, [], 'example.com', '', {}, group_ids,
                               compliance_mode=mode, **kwargs)

    # --- template level ---------------------------------------------------

    def test_template_unknown_present_rejected(self):
        for mode in self._MODES:
            for name in ('vnd.example.unknown', 'fooBar'):
                with self.assertRaisesRegex(InvalidTemplate, 'crit', msg=mode):
                    self._apply(self._template(crit=[name], **{name: 1}), mode)

    def test_template_present_with_null_value_rejected(self):
        for mode in self._MODES:
            with self.assertRaises(InvalidTemplate, msg=mode):
                self._apply(self._template(crit=['vnd.example.x'],
                                           **{'vnd.example.x': None}), mode)

    def test_template_listed_absent_applied(self):
        for mode in self._MODES:
            new, deleted, final = self._apply(
                self._template(crit=['vnd.example.absent']), mode)
            self.assertEqual(1, len(new), mode)

    def test_template_declared_extension_applied(self):
        for mode in self._MODES:
            template = self._template(crit=['vnd.example.foo'], **{'vnd.example.foo': 1})
            new, deleted, final = self._apply(
                template, mode, understood_extensions=['vnd.example.foo'])
            self.assertEqual(1, len(new), mode)

    def test_template_declared_unprefixed_extension_applied(self):
        for mode in self._MODES:
            template = self._template(crit=['futureThing'], futureThing=1)
            new, deleted, final = self._apply(
                template, mode, understood_extensions=('futureThing',))
            self.assertEqual(1, len(new), mode)

    def test_template_undeclared_extension_rejected(self):
        for mode in self._MODES:
            template = self._template(crit=['vnd.example.bar'], **{'vnd.example.bar': 1})
            with self.assertRaises(InvalidTemplate, msg=mode):
                self._apply(template, mode, understood_extensions={'vnd.example.foo'})

    def test_template_all_draft05_properties_understood(self):
        values = {
            'providerName': 'Example', 'serviceName': 'Service', 'version': 1,
            'templateSpecVersion': 1, 'logoUrl': 'https://example.org/logo.png',
            'description': 'd', 'variableDescription': 'v', 'syncBlock': False,
            'shared': False, 'sharedProviderName': False, 'sharedServiceName': False,
            'syncPubKeyDomain': 'keys.example.org',
            'syncRedirectDomain': 'example.org', 'multiInstance': False,
            'warnPhishing': True, 'hostRequired': False,
        }
        for mode in self._MODES:
            template = self._template(crit=list(self._TEMPLATE_PROPERTIES), **values)
            new, deleted, final = self._apply(template, mode, ignore_signature=True)
            self.assertEqual(1, len(new), mode)

    def test_template_record_fields_not_understood_at_template_level(self):
        # a record field name used as a template property is not understood there
        for mode in self._MODES:
            with self.assertRaises(InvalidTemplate, msg=mode):
                self._apply(self._template(crit=['pointsTo'], pointsTo='x'), mode)

    def test_template_malformed_crit_rejected(self):
        for value in ('vnd.example.x', None, 1, {'vnd.example.x': 1}, [1], ['ok', None]):
            for mode in self._MODES:
                with self.assertRaises(InvalidTemplate, msg='{!r} {}'.format(value, mode)):
                    self._apply(self._template(crit=value), mode)

    def test_template_empty_crit_applied(self):
        # "MUST NOT be empty" is a syntax rule checked by validate_template (#81)
        for mode in self._MODES:
            new, deleted, final = self._apply(self._template(crit=[]), mode)
            self.assertEqual(1, len(new), mode)

    def test_template_rejection_does_not_touch_zone(self):
        zone = [{'type': 'A', 'name': '@', 'data': '192.0.2.9', 'ttl': 300}]
        for mode in self._MODES:
            with self.assertRaises(InvalidTemplate, msg=mode):
                self._apply(self._template(crit=['vnd.x'], **{'vnd.x': 1}), mode, zone=zone)
            self.assertNotIn('_delete', zone[0])

    # --- record level -------------------------------------------------------

    def test_record_unknown_present_rejected_each_type_apply(self):
        for mode in self._MODES:
            for rec in self._TYPED_RECORDS:
                rec = dict(rec, crit=['vnd.example.unknown'], **{'vnd.example.unknown': 'x'})
                with self.assertRaisesRegex(InvalidTemplate, 'crit',
                                            msg='{} {}'.format(rec['type'], mode)):
                    self._apply(self._template(records=self._RECORDS + [rec]), mode)

    def test_record_unknown_present_rejected_each_type_process_records(self):
        for mode in self._MODES:
            for rec in self._TYPED_RECORDS:
                for name in ('vnd.example.unknown', 'fooBar'):
                    rec2 = dict(rec, crit=[name], **{name: 'x'})
                    with self.assertRaisesRegex(InvalidTemplate, 'crit',
                                                msg='{} {} {}'.format(rec['type'], name, mode)):
                        self._process([dict(r) for r in self._RECORDS] + [rec2], mode)

    def test_record_redir_unknown_present_rejected(self):
        redirect = [{'type': 'A', 'host': '@', 'pointsTo': '192.0.2.9', 'ttl': 600}]
        for mode in self._MODES:
            for rtype in ('REDIR301', 'REDIR302'):
                rec = {'type': rtype, 'host': 'www', 'target': 'https://example.net/',
                       'crit': ['vnd.example.unknown'], 'vnd.example.unknown': 1}
                with self.assertRaisesRegex(InvalidTemplate, 'crit', msg=rtype + mode):
                    self._process([rec], mode, redirect_records=redirect)

    def test_record_listed_absent_applied_each_type(self):
        for mode in self._MODES:
            for rec in self._TYPED_RECORDS:
                rec = dict(rec, crit=['vnd.example.absent'])
                new, deleted, final = self._process([rec], mode)
                self.assertEqual(1, len(new), '{} {}'.format(rec['type'], mode))

    def test_record_declared_extension_applied_each_type(self):
        for mode in self._MODES:
            for rec in self._TYPED_RECORDS:
                rec = dict(rec, crit=['vnd.example.foo'], **{'vnd.example.foo': 'x'})
                new, deleted, final = self._process(
                    [rec], mode, understood_extensions=['vnd.example.foo'])
                self.assertEqual(1, len(new), '{} {}'.format(rec['type'], mode))
                self.assertNotIn('vnd.example.foo', new[0])
                self.assertNotIn('crit', new[0])

    def test_record_declared_extension_applied_via_apply_template(self):
        for mode in self._MODES:
            rec = dict(self._RECORDS[0], crit=['vnd.example.foo'], **{'vnd.example.foo': 1})
            new, deleted, final = self._apply(self._template(records=[rec]), mode,
                                              understood_extensions=['vnd.example.foo'])
            self.assertEqual(1, len(new), mode)

    def test_record_all_draft05_fields_understood_any_type(self):
        # one global set of §6.2 fields, regardless of the record's type
        for mode in self._MODES:
            rec = {'type': 'A', 'host': '@', 'pointsTo': '192.0.2.1', 'ttl': 300,
                   'groupId': 'g1', 'essential': 'OnApply', 'priority': 10,
                   'weight': 1, 'port': 1, 'protocol': '_tcp', 'service': '_x',
                   'target': 't.example.net', 'data': 'x', 'name': 'n',
                   'txtConflictMatchingMode': 'None', 'txtConflictMatchingPrefix': 'x',
                   'spfRules': 'a', 'crit': list(self._RECORD_FIELDS)}
            new, deleted, final = self._process([rec], mode)
            self.assertEqual(1, len(new), mode)

    def test_record_template_property_not_understood_at_record_level(self):
        for mode in self._MODES:
            rec = dict(self._RECORDS[0], crit=['providerName'], providerName='x')
            with self.assertRaises(InvalidTemplate, msg=mode):
                self._process([rec], mode)

    def test_record_present_with_null_value_rejected(self):
        for mode in self._MODES:
            rec = dict(self._RECORDS[0], crit=['vnd.example.x'], **{'vnd.example.x': None})
            with self.assertRaises(InvalidTemplate, msg=mode):
                self._process([rec], mode)

    def test_record_inactive_rejects_template(self):
        for mode in self._MODES:
            records = [
                {'type': 'A', 'host': '@', 'pointsTo': '192.0.2.1', 'ttl': 300, 'groupId': 'g1'},
                {'type': 'TXT', 'host': '@', 'data': 'x', 'ttl': 300, 'groupId': 'g2',
                 'crit': ['vnd.example.unknown'], 'vnd.example.unknown': 1},
            ]
            with self.assertRaises(InvalidTemplate, msg=mode):
                self._process([dict(r) for r in records], mode, group_ids=['g1'])
            with self.assertRaises(InvalidTemplate, msg=mode):
                self._apply(self._template(records=records), mode, group_ids=['g1'])

    def test_record_malformed_crit_rejected(self):
        for value in ('vnd.example.x', None, 1, {'vnd.example.x': 1}, [1], ['ok', None]):
            for mode in self._MODES:
                rec = dict(self._RECORDS[0], crit=value)
                with self.assertRaises(InvalidTemplate, msg='{!r} {}'.format(value, mode)):
                    self._process([rec], mode)

    def test_record_empty_crit_applied(self):
        for mode in self._MODES:
            new, deleted, final = self._process([dict(self._RECORDS[0], crit=[])], mode)
            self.assertEqual(1, len(new), mode)

    def test_redirect_records_not_checked(self):
        # the caller's own redirect_records are not template records
        redirect = [{'type': 'A', 'host': '@', 'pointsTo': '192.0.2.9', 'ttl': 600,
                     'crit': ['vnd.example.unknown'], 'vnd.example.unknown': 1}]
        rec = {'type': 'REDIR301', 'host': 'www', 'target': 'https://example.net/'}
        for mode in self._MODES:
            new, deleted, final = self._process([rec], mode, redirect_records=redirect)
            self.assertEqual(2, len(new), mode)  # redirect A record + REDIR301

    # --- order --------------------------------------------------------------

    def test_order_template_spec_version_before_crit(self):
        template = self._template(templateSpecVersion=2, crit=['vnd.x'], **{'vnd.x': 1})
        with self.assertRaisesRegex(InvalidTemplate, 'templateSpecVersion'):
            self._apply(template, 'legacy')

    def test_order_crit_before_syncblock(self):
        template = self._template(syncBlock=True, crit=['vnd.x'], **{'vnd.x': 1})
        with self.assertRaisesRegex(InvalidTemplate, 'crit'):
            self._apply(template, 'legacy')

    def test_order_record_crit_before_host_required_and_signature(self):
        rec = dict(self._RECORDS[0], crit=['vnd.x'], **{'vnd.x': 1})
        for extra in ({'hostRequired': True}, {'syncPubKeyDomain': 'keys.example.net'}):
            with self.assertRaisesRegex(InvalidTemplate, 'crit', msg=repr(extra)):
                self._apply(self._template(records=[rec], **extra), 'legacy')

    def test_order_record_crit_before_group_check(self):
        rec = dict(self._RECORDS[0], crit=['vnd.x'], **{'vnd.x': 1})
        with self.assertRaisesRegex(InvalidTemplate, 'crit'):
            self._process([rec], 'standard-strict', group_ids=['nope'])

    def test_order_record_crit_before_redir_check(self):
        rec = {'type': 'REDIR301', 'host': 'www', 'target': 'https://example.net/',
               'crit': ['vnd.x'], 'vnd.x': 1}
        with self.assertRaisesRegex(InvalidTemplate, 'crit'):
            self._process([rec], 'legacy')

    # --- understood_extensions value ------------------------------------------

    def test_understood_extensions_default_none(self):
        dc = DomainConnect(template=self._template())
        self.assertEqual(frozenset(), dc.understood_extensions)

    def test_understood_extensions_iterables_accepted(self):
        template = self._template(crit=['vnd.a'], **{'vnd.a': 1})
        for value in (['vnd.a'], ('vnd.a',), {'vnd.a'}, frozenset(['vnd.a']),
                      (n for n in ['vnd.a'])):
            dc = DomainConnect(template=template, understood_extensions=value)
            self.assertEqual(frozenset(['vnd.a']), dc.understood_extensions)
            new, deleted, final = dc.apply_template([], 'example.com', '', {})
            self.assertEqual(1, len(new))

    def test_understood_extensions_invalid_rejected(self):
        for value in ('vnd.a', b'vnd.a', 1, [1], ['vnd.a', None], [b'vnd.a']):
            with self.assertRaises(ValueError, msg=repr(value)):
                DomainConnect(template=self._template(), understood_extensions=value)
            with self.assertRaises(ValueError, msg=repr(value)):
                self._process([dict(self._RECORDS[0])], 'legacy',
                              understood_extensions=value)


class GroupIdTests(unittest.TestCase):
    """
    groupId parameter matching no record (draft-05 §10.3, issue #66) and the
    shared group-filtering helpers.  Protocol behaviour per RR type is in the
    YAML suites (d05_group_no_match_raises_*).
    """

    _GROUPED = {'type': 'A', 'host': '@', 'pointsTo': '192.0.2.1', 'ttl': 300, 'groupId': 'g1'}
    _GROUPED2 = {'type': 'TXT', 'host': '@', 'data': 'hello', 'ttl': 300, 'groupId': 'g2'}
    _UNGROUPED = {'type': 'A', 'host': 'www', 'pointsTo': '192.0.2.2', 'ttl': 300}

    def _records(self):
        import copy
        return copy.deepcopy([self._GROUPED, self._GROUPED2, self._UNGROUPED])

    def _process(self, group_ids, mode, zone_records=None):
        return process_records(self._records(), zone_records or [], 'example.com', '', {},
                               group_ids, compliance_mode=mode)

    # --- exception class --------------------------------------------------

    def test_invalid_group_id_is_invalid_data(self):
        self.assertTrue(issubclass(InvalidGroupId, InvalidData))

    def test_invalid_group_id_exported(self):
        import domainconnectzone
        self.assertIs(domainconnectzone.InvalidGroupId, InvalidGroupId)

    # --- is_active_record ---------------------------------------------------

    def test_is_active_record_no_group_ids(self):
        for group_ids in (None, [], ()):
            self.assertTrue(is_active_record(self._GROUPED, group_ids))
            self.assertTrue(is_active_record(self._UNGROUPED, group_ids))

    def test_is_active_record_ungrouped_always_active(self):
        self.assertTrue(is_active_record(self._UNGROUPED, ['g1']))
        self.assertTrue(is_active_record(self._UNGROUPED, ['nope']))

    def test_is_active_record_grouped(self):
        self.assertTrue(is_active_record(self._GROUPED, ['g1']))
        self.assertTrue(is_active_record(self._GROUPED, ['nope', 'g1']))
        self.assertFalse(is_active_record(self._GROUPED, ['g2']))

    def test_is_active_record_empty_id_strict(self):
        # #67 (option b): under standard-strict '' counts as "not supplied"
        strict = 'standard-strict'
        self.assertTrue(is_active_record(self._GROUPED, [''], compliance_mode=strict))
        self.assertTrue(is_active_record(self._GROUPED2, [''], compliance_mode=strict))
        self.assertTrue(is_active_record(self._UNGROUPED, [''], compliance_mode=strict))
        self.assertTrue(is_active_record(self._GROUPED, ['', 'g1'], compliance_mode=strict))
        self.assertFalse(is_active_record(self._GROUPED2, ['', 'g1'], compliance_mode=strict))

    def test_is_active_record_empty_id_legacy(self):
        # legacy: '' is a real id (unchanged), also the default mode
        for kwargs in ({}, {'compliance_mode': 'legacy'}):
            self.assertFalse(is_active_record(self._GROUPED, [''], **kwargs))
            self.assertTrue(is_active_record(self._UNGROUPED, [''], **kwargs))
            self.assertTrue(is_active_record(self._GROUPED, ['', 'g1'], **kwargs))

    # --- get_active_records -------------------------------------------------

    def test_get_active_records(self):
        records = self._records()
        self.assertEqual(records, get_active_records(records, None))
        self.assertEqual([records[0], records[2]], get_active_records(records, ['g1']))
        self.assertEqual([records[2]], get_active_records(records, ['nope']))

    def test_get_active_records_empty_id(self):
        records = self._records()
        strict = 'standard-strict'
        self.assertEqual(records, get_active_records(records, [''], compliance_mode=strict))
        self.assertEqual([records[0], records[2]],
                         get_active_records(records, ['', 'g1'], compliance_mode=strict))
        self.assertEqual([records[2]], get_active_records(records, ['']))
        self.assertEqual([records[2]],
                         get_active_records(records, [''], compliance_mode='legacy'))

    # --- check_group_ids_match ----------------------------------------------

    def test_check_group_ids_match_no_group_ids(self):
        for group_ids in (None, [], ()):
            check_group_ids_match(self._records(), group_ids)

    def test_check_group_ids_match_match(self):
        check_group_ids_match(self._records(), ['g1'])
        check_group_ids_match(self._records(), ['g1', 'g2'])

    def test_check_group_ids_match_partial_match(self):
        # Q2 (provisional): unknown extra ids are ignored if another id matches.
        check_group_ids_match(self._records(), ['nope', 'g2'])

    def test_check_group_ids_match_no_match(self):
        with self.assertRaises(InvalidGroupId):
            check_group_ids_match(self._records(), ['nope'])
        with self.assertRaises(InvalidGroupId):
            check_group_ids_match(self._records(), ['nope', 'other'])

    def test_check_group_ids_match_no_grouped_records(self):
        with self.assertRaises(InvalidGroupId):
            check_group_ids_match([self._UNGROUPED], ['g1'])

    def test_check_group_ids_match_empty_template(self):
        with self.assertRaises(InvalidGroupId):
            check_group_ids_match([], ['g1'])

    # --- process_records ----------------------------------------------------

    def test_process_records_strict_no_match_raises_invalid_group_id(self):
        with self.assertRaises(InvalidGroupId):
            self._process(['nope'], 'standard-strict')

    def test_process_records_strict_no_match_is_invalid_data(self):
        with self.assertRaises(InvalidData):
            self._process(['nope'], 'standard-strict')

    def test_process_records_strict_no_match_leaves_zone_unchanged(self):
        import copy
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.9', 'ttl': 300}]
        before = copy.deepcopy(zone)
        with self.assertRaises(InvalidGroupId):
            self._process(['nope'], 'standard-strict', zone)
        self.assertEqual(before, zone)

    def test_process_records_strict_partial_match_applies(self):
        new, deleted, final = self._process(['nope', 'g1'], 'standard-strict')
        self.assertEqual(2, len(new))

    def test_process_records_strict_no_group_ids_applies_all(self):
        for group_ids in (None, []):
            new, deleted, final = self._process(group_ids, 'standard-strict')
            self.assertEqual(3, len(new))

    def test_process_records_legacy_no_match_applies_ungrouped(self):
        new, deleted, final = self._process(['nope'], 'legacy')
        self.assertEqual(1, len(new))
        self.assertEqual('www', new[0]['name'])

    # --- empty-string group ids (Q3: B) -------------------------------------
    # standard-strict: check_group_ids_match ignores '' ids, so [''] is not a
    # "supplied" groupId (Templates PR #2496).  #67 (option b): the
    # standard-strict filter drops '' as well; legacy filtering is unchanged.

    def test_check_group_ids_match_empty_string_ignored(self):
        check_group_ids_match(self._records(), [''])
        check_group_ids_match([self._UNGROUPED], [''])
        check_group_ids_match([], [''])

    def test_check_group_ids_match_empty_string_and_match(self):
        check_group_ids_match(self._records(), ['', 'g1'])

    def test_check_group_ids_match_empty_string_and_no_match(self):
        with self.assertRaises(InvalidGroupId):
            check_group_ids_match(self._records(), ['', 'nope'])

    def test_is_active_record_empty_string_unchanged(self):
        # [''] is truthy: grouped records are filtered out, as before.
        self.assertFalse(is_active_record(self._GROUPED, ['']))
        self.assertTrue(is_active_record(self._UNGROUPED, ['']))

    def test_process_records_empty_string_no_grouped_records(self):
        import copy
        for mode in ('standard-strict', 'legacy'):
            records = copy.deepcopy([self._UNGROUPED,
                                     {'type': 'TXT', 'host': '@', 'data': 'x', 'ttl': 300}])
            new, deleted, final = process_records(records, [], 'example.com', '', {},
                                                  [''], compliance_mode=mode)
            self.assertEqual(2, len(new), mode)

    def test_process_records_empty_string_and_group(self):
        for mode in ('standard-strict', 'legacy'):
            new, deleted, final = self._process(['', 'g1'], mode)
            self.assertEqual({('A', '@'), ('A', 'www')},
                             {(r['type'], r['name']) for r in new}, mode)

    def test_process_records_strict_empty_string_applies_all(self):
        # #67 (option b): [''] behaves like no groupId parameter
        new, deleted, final = self._process([''], 'standard-strict')
        self.assertEqual(3, len(new))

    def test_process_records_legacy_empty_string_applies_ungrouped(self):
        new, deleted, final = self._process([''], 'legacy')
        self.assertEqual([('A', 'www')], [(r['type'], r['name']) for r in new])

    def test_process_records_strict_empty_string_and_no_match_raises(self):
        with self.assertRaises(InvalidGroupId):
            self._process(['', 'nope'], 'standard-strict')

    # --- apply_template -----------------------------------------------------

    def _template(self):
        return {'providerId': 'example.org', 'serviceId': 'groups',
                'records': self._records()}

    def test_apply_template_strict_no_match_raises_invalid_group_id(self):
        dc = DomainConnect(template=self._template(), compliance_mode='standard-strict')
        with self.assertRaises(InvalidGroupId):
            dc.apply_template([], 'example.com', '', {}, group_ids=['nope'])

    def test_apply_template_legacy_no_match_applies_ungrouped(self):
        dc = DomainConnect(template=self._template(), compliance_mode='legacy')
        new, deleted, final = dc.apply_template([], 'example.com', '', {}, group_ids=['nope'])
        self.assertEqual(1, len(new))

    def test_apply_template_strict_group_reapply_keeps_instance_id(self):
        # #67 (Q4 a): apply_template generates a uuid, but a group re-apply
        # into an existing instance keeps that instance's id.
        owner = {'id': '1', 'providerId': 'example.org', 'serviceId': 'groups',
                 'host': '', 'essential': 'Always'}
        zone = [dict(type='TXT', name='@', data='hello', ttl=300,
                     _dc2=[dict(owner, groupId='g2')]),
                dict(type='A', name='www', data='192.0.2.2', ttl=300,
                     _dc2=[dict(owner)])]
        dc = DomainConnect(template=self._template(), compliance_mode='standard-strict')
        new, deleted, final = dc.apply_template(zone, 'example.com', '', {},
                                                group_ids=['g1'], multi_aware=True)
        self.assertEqual({'1'}, {e['id'] for r in final for e in r['_dc2']})
        self.assertIn(('TXT', '@'), {(r['type'], r['name']) for r in final})

    def test_apply_template_legacy_group_reapply_keeps_instance_id(self):
        # #67 follow-up (user decision 2026-12-13): legacy keeps the id too;
        # apply_template's generated uuid is not used.
        owner = {'id': '1', 'providerId': 'example.org', 'serviceId': 'groups',
                 'host': '', 'essential': 'Always'}
        zone = [dict(type='TXT', name='@', data='hello', ttl=300,
                     _dc=dict(owner, groupId='g2')),
                dict(type='A', name='www', data='192.0.2.2', ttl=300,
                     _dc=dict(owner))]
        dc = DomainConnect(template=self._template(), compliance_mode='legacy')
        new, deleted, final = dc.apply_template(zone, 'example.com', '', {},
                                                group_ids=['g1'], multi_aware=True)
        self.assertTrue(new)
        self.assertEqual({'1'}, {r['_dc']['id'] for r in final})
        self.assertIn(('TXT', '@'), {(r['type'], r['name']) for r in final})


class NumericFieldTests(unittest.TestCase):
    """
    #72 (draft-05 §3/§6.2, decision D3): ttl / priority / weight / port are
    checked after substitution in both compliance modes: ASCII digits only, no
    leading zero (a single 0 is valid), uint16 at most 65535; an invalid value
    raises InvalidData (never ValueError).  A TTL above 2147483647 is clamped.
    The optional ttl_policy (range or raster) moves valid TTLs to the nearest
    allowed value; an invalid policy raises ValueError.  The YAML suites cover
    standard-strict; these tests pin down legacy and the Python API.
    """

    _MODES = ('standard-strict', 'legacy')

    _RECORDS = {
        'A': {'type': 'A', 'host': '@', 'pointsTo': '192.0.2.1'},
        'AAAA': {'type': 'AAAA', 'host': '@', 'pointsTo': '2001:db8::1'},
        'CNAME': {'type': 'CNAME', 'host': 'www', 'pointsTo': 'target.example.net'},
        'APEXCNAME': {'type': 'APEXCNAME', 'host': '@', 'pointsTo': 'target.example.net'},
        'TXT': {'type': 'TXT', 'host': '@', 'data': 'hello'},
        'MX': {'type': 'MX', 'host': '@', 'pointsTo': 'mx.example.net', 'priority': 10},
        'NS': {'type': 'NS', 'host': 'sub', 'pointsTo': 'ns1.example.net'},
        'SRV': {'type': 'SRV', 'name': '@', 'service': '_sip', 'protocol': '_tcp',
                'priority': 10, 'weight': 20, 'port': 5060, 'target': 'sip.example.net'},
        'CAA': {'type': 'CAA', 'host': '@', 'data': '0 issue "ca.example.net"'},
        'SPFM': {'type': 'SPFM', 'host': '@', 'spfRules': 'include:spf.example.net'},
    }

    def _process(self, record, mode, params=None, **kwargs):
        return process_records([dict(record)], [], 'example.com', '', params or {},
                               [], compliance_mode=mode, **kwargs)

    def test_invalid_ttl_rejected_all_types_both_modes(self):
        for rtype, base in self._RECORDS.items():
            for value in (-5, '-5', '0300', '+300', ' 300', '300 ', '1_000',
                          '\u0663\u0660\u0660', '', '300.0', 300.0, True):
                for mode in self._MODES:
                    with self.assertRaises(InvalidData, msg='{} {!r} {}'.format(rtype, value, mode)):
                        self._process(dict(base, ttl=value), mode)

    def test_invalid_ttl_variable_rejected_both_modes(self):
        for rtype, base in self._RECORDS.items():
            for value in ('abc', '-5', '0300', ' 300', '', '300.0', True, 300.0):
                for mode in self._MODES:
                    with self.assertRaises(InvalidData, msg='{} {!r} {}'.format(rtype, value, mode)):
                        self._process(dict(base, ttl='%t%'), mode, {'t': value})

    def test_valid_ttl_both_modes(self):
        for rtype, base in self._RECORDS.items():
            for value, expected in ((0, 0), ('0', 0), (300, 300), ('300', 300),
                                    (2147483647, 2147483647), (2147483648, 2147483647)):
                for mode in self._MODES:
                    new, _, _ = self._process(dict(base, ttl=value), mode)
                    self.assertEqual([expected], [r['ttl'] for r in new],
                                     '{} {!r} {}'.format(rtype, value, mode))

    def test_ttl_variable_int_param_both_modes(self):
        for mode in self._MODES:
            new, _, _ = self._process(dict(self._RECORDS['A'], ttl='%t%'), mode, {'t': 300})
            self.assertEqual(300, new[0]['ttl'], mode)

    def test_invalid_uint16_rejected_both_modes(self):
        cases = [('MX', 'priority')] + [('SRV', f) for f in ('priority', 'weight', 'port')]
        for rtype, field in cases:
            for value in (-1, '-1', 65536, '65536', '010', '00080', '+10', ' 10', '10 ',
                          '1_0', '\u0661\u0660', '', '10.0', 10.0, True):
                for mode in self._MODES:
                    with self.assertRaises(InvalidData, msg='{} {} {!r} {}'.format(rtype, field, value, mode)):
                        self._process(dict(self._RECORDS[rtype], ttl=300, **{field: value}), mode)
                    with self.assertRaises(InvalidData, msg='{} {} var {!r} {}'.format(rtype, field, value, mode)):
                        self._process(dict(self._RECORDS[rtype], ttl=300, **{field: '%v%'}),
                                      mode, {'v': value})

    def test_valid_uint16_both_modes(self):
        cases = [('MX', 'priority')] + [('SRV', f) for f in ('priority', 'weight', 'port')]
        for rtype, field in cases:
            for value, expected in ((0, 0), ('0', 0), (65535, 65535), ('65535', 65535)):
                for mode in self._MODES:
                    new, _, _ = self._process(dict(self._RECORDS[rtype], ttl=300, **{field: value}), mode)
                    self.assertEqual(expected, new[0][field], '{} {} {!r} {}'.format(rtype, field, value, mode))

    def test_ttl_policy_process_records_both_modes(self):
        for rtype, base in self._RECORDS.items():
            for mode in self._MODES:
                new, _, _ = self._process(dict(base, ttl=60), mode, ttl_policy={'min': 300, 'max': 86400})
                self.assertEqual(300, new[0]['ttl'], '{} {}'.format(rtype, mode))
                new, _, _ = self._process(dict(base, ttl=2000), mode, ttl_policy={'raster': [300, 3600]})
                self.assertEqual(3600, new[0]['ttl'], '{} {}'.format(rtype, mode))

    def test_ttl_policy_none_is_no_policy(self):
        for mode in self._MODES:
            new, _, _ = self._process(dict(self._RECORDS['A'], ttl=1), mode, ttl_policy=None)
            self.assertEqual(1, new[0]['ttl'], mode)

    _BAD_POLICIES = ({'min': 600, 'max': 300}, {'raster': []}, {'min': 300, 'raster': [300]},
                     {'minimum': 300}, {}, {'min': -1}, {'min': True}, {'max': '300'},
                     {'max': 300.0}, {'raster': [300, '600']}, {'raster': [-300, 600]},
                     {'raster': [True]}, [300, 600], 300, 'raster', {'raster': 300})

    def test_invalid_ttl_policy_process_records(self):
        for policy in self._BAD_POLICIES:
            for mode in self._MODES:
                with self.assertRaises(ValueError, msg='{!r} {}'.format(policy, mode)):
                    self._process(dict(self._RECORDS['A'], ttl=300), mode, ttl_policy=policy)

    def test_invalid_ttl_policy_process_records_without_records(self):
        with self.assertRaises(ValueError):
            process_records([], [], 'example.com', '', {}, [], ttl_policy={'min': -1})

    def _template(self, ttl):
        return {'providerId': 'example.org', 'serviceId': 'svc',
                'records': [dict(self._RECORDS['A'], ttl=ttl)]}

    def test_constructor_ttl_policy(self):
        for mode in self._MODES:
            dc = DomainConnect(template=self._template(60), compliance_mode=mode,
                               ttl_policy={'min': 300})
            self.assertEqual({'min': 300}, dc.ttl_policy)
            new, _, _ = dc.apply_template([], 'example.com', '', {})
            self.assertEqual(300, new[0]['ttl'], mode)

    def test_constructor_ttl_policy_default_none(self):
        dc = DomainConnect(template=self._template(60))
        self.assertIsNone(dc.ttl_policy)
        new, _, _ = dc.apply_template([], 'example.com', '', {})
        self.assertEqual(60, new[0]['ttl'])

    def test_constructor_rejects_invalid_ttl_policy(self):
        for policy in self._BAD_POLICIES:
            with self.assertRaises(ValueError, msg=repr(policy)):
                DomainConnect(template=self._template(300), ttl_policy=policy)

    def test_invalid_ttl_does_not_touch_zone(self):
        zone = [{'type': 'A', 'name': '@', 'data': '192.0.2.9', 'ttl': 300}]
        for mode in self._MODES:
            dc = DomainConnect(template=self._template(-5), compliance_mode=mode)
            with self.assertRaises(InvalidData):
                dc.apply_template(zone, 'example.com', '', {})
            self.assertNotIn('_delete', zone[0])


class SrvProtocolServiceTests(unittest.TestCase):
    """
    #70: SRV protocol (dc-srv-protocol) and service (dc-srv-service plus the
    RFC 6335 service-name rules) helpers in validate.py, and the checks in
    process_records.  The rules apply in both compliance modes; only legacy
    still accepts a protocol without the leading underscore.  A bad literal
    template value raises InvalidTemplate, a bad value that came from a
    variable raises InvalidData.  Protocol behaviour that draft-05 defines is
    covered by the YAML suites; these tests cover the legacy mode and the
    Python helpers.
    """

    def _process(self, protocol, service, compliance_mode, params=None):
        template_records = [{'type': 'SRV', 'name': '@', 'service': service,
                             'protocol': protocol, 'priority': 10, 'weight': 20,
                             'port': 5060, 'target': 'sip.example.net', 'ttl': 300}]
        return process_records(template_records, [], 'example.com', '', params or {}, [],
                               compliance_mode=compliance_mode)

    def test_protocol_helper(self):
        for value in ('_tcp', '_udp', '_sctp', '_dccp', '_TCP', '_Udp'):
            self.assertTrue(is_valid_srv_protocol(value), repr(value))
        for value in ('tcp', 'udp', 'sctp', 'dccp', '_tls', 'tls', '__tcp', '_tcp.',
                      '_tcp ', '', '_', None, 5):
            self.assertFalse(is_valid_srv_protocol(value), repr(value))
        for value in ('tcp', 'UDP', 'sctp', 'dccp', '_tcp'):
            self.assertTrue(is_valid_srv_protocol(value, allow_no_underscore=True), repr(value))
        for value in ('tls', '_tls', '', None):
            self.assertFalse(is_valid_srv_protocol(value, allow_no_underscore=True), repr(value))

    def test_service_helper(self):
        for value in ('_sip', '_SIP', '_xmpp-client', '_h323', '_a', '_1a',
                      '_abcdefghijklmno', '_a-b-c'):
            self.assertTrue(is_valid_srv_service(value), repr(value))
        for value in ('sip', '_', '_123', '_-sip', '_sip-', '_si--p', '_si_p',
                      '_abcdefghijklmnop', '_sip._tcp', 'sip.example.com', '__sip',
                      '_sip ', '', None, 5):
            self.assertFalse(is_valid_srv_service(value), repr(value))

    def test_legacy_accepts_protocol_without_underscore(self):
        for protocol in ('tcp', 'UDP', 'sctp', 'dccp'):
            new, deleted, final = self._process(protocol, '_sip', 'legacy')
            self.assertEqual(protocol.lower(), new[0]['protocol'])

    def test_both_modes_accept_sctp_dccp(self):
        for cm in ('legacy', 'standard-strict'):
            for protocol in ('_sctp', '_DCCP'):
                new, deleted, final = self._process(protocol, '_sip', cm)
                self.assertEqual(protocol[1:].lower(), new[0]['protocol'], cm)

    def test_legacy_rejects_literal(self):
        for protocol, service in (('_tls', '_sip'), ('tls', '_sip'), ('_tcp', 'sip'),
                                  ('_tcp', 'sip.example.com'), ('_tcp', '_sip._foo'),
                                  ('_tcp', '_sip-'), ('_tcp', '_123'),
                                  ('_tcp', '_abcdefghijklmnop')):
            with self.assertRaises(InvalidTemplate, msg=(protocol, service)):
                self._process(protocol, service, 'legacy')

    def test_legacy_rejects_from_variable(self):
        with self.assertRaises(InvalidData):
            self._process('%p%', '_sip', 'legacy', {'p': '_tls'})
        with self.assertRaises(InvalidData):
            self._process('_tcp', '_%s%', 'legacy', {'s': 'sip.example'})
        # The legacy leniency also applies to a resolved value
        new, deleted, final = self._process('%p%', '_%s%', 'legacy', {'p': 'TCP', 's': 'Sip'})
        self.assertEqual(('tcp', '_sip'), (new[0]['protocol'], new[0]['service']))

    def test_invalid_data_is_not_invalid_template(self):
        # InvalidTemplate and InvalidData are distinct: a resolved value must not
        # raise InvalidTemplate, a literal must not raise InvalidData only.
        with self.assertRaises(InvalidData) as ctx:
            self._process('_tcp', '%s%', 'standard-strict', {'s': '_sip-'})
        self.assertNotIsInstance(ctx.exception, InvalidTemplate)
        with self.assertRaises(InvalidTemplate) as ctx:
            self._process('_tcp', '_sip-', 'standard-strict')
        self.assertNotIsInstance(ctx.exception, InvalidData)


class IdnRecordNameTests(unittest.TestCase):
    """
    #79 (D6): U-labels in domain-name record fields.  Per-label rule (NR-LDH,
    valid xn-- A-label or IDNA2008 U-label; labels containing "_" keep the old
    rule), lowercased first, 63/253 octets in A-label form; the domain
    parameter uses the full domain-name rule; names are compared in a
    normalised form.  Both compliance modes; the YAML suites cover
    standard-strict, these tests cover legacy and the Python helpers.
    """

    L63 = '\u00fc' + 'a' * 55   # 63 octets in A-label form
    L64 = '\u00fc' + 'a' * 56   # 64 octets in A-label form

    def _process(self, template_records, zone_records=None, domain='example.com',
                 host='', params=None, compliance_mode='legacy'):
        return process_records(template_records, zone_records or [], domain, host,
                               params or {}, [], compliance_mode=compliance_mode)

    def test_is_valid_record_name(self):
        for value in ('www', 'b\u00fccher', 'B\u00fccher', 'xn--bcher-kva', 'XN--BCHER-KVA',
                      '_dmarc.b\u00fccher', 'dkim1_key._domainkey', 'a', '1', 'a.1',
                      self.L63, 'sel._domainkey.b\u00fccher.example'):
            self.assertTrue(is_valid_record_name(value), repr(value))
        for value in ('', '.', 'a..b', '.a', '\u2603', 'xn--zz', 'ab--cd', '-a', 'a-',
                      self.L64, '.'.join([self.L63] * 4), 'a b', 'a%b', '*', '*.a',
                      'a.', None, 5):
            self.assertFalse(is_valid_record_name(value), repr(value))
        self.assertTrue(is_valid_record_name('*', wildcard=True))
        self.assertTrue(is_valid_record_name('*.b\u00fccher', wildcard=True))
        self.assertFalse(is_valid_record_name('a.*', wildcard=True))
        self.assertTrue(is_valid_record_name('b\u00fccher.example.', trailing_dot=True))
        self.assertFalse(is_valid_record_name('b\u00fccher.example..', trailing_dot=True))
        # 253 octets in A-label form, without the trailing dot
        name = '.'.join([self.L63] * 3 + ['a' * 61])
        self.assertTrue(is_valid_record_name(name))
        self.assertTrue(is_valid_record_name(name + '.', trailing_dot=True))
        self.assertFalse(is_valid_record_name(name + 'a'))

    def test_domain_name_key(self):
        self.assertEqual(domain_name_key('b\u00fccher'), 'xn--bcher-kva')
        self.assertEqual(domain_name_key('B\u00fccher.Example'), 'xn--bcher-kva.example')
        self.assertEqual(domain_name_key('XN--BCHER-KVA.example'), 'xn--bcher-kva.example')
        self.assertEqual(domain_name_key('_dmarc.b\u00fccher.'), '_dmarc.xn--bcher-kva.')
        self.assertEqual(domain_name_key('@'), '@')
        self.assertEqual(domain_name_key('*.WWW'), '*.www')
        # a name that cannot be converted is compared lowercased
        self.assertEqual(domain_name_key('\u2603.A'), '\u2603.a')

    def test_legacy_ulabel_accepted_in_host_and_pointsto(self):
        new, _, _ = self._process([
            {'type': 'CNAME', 'host': 'W\u00fcw', 'pointsTo': 'b\u00fccher.example', 'ttl': 300},
            {'type': 'SRV', 'name': 'b\u00fccher', 'service': '_sip', 'protocol': '_tcp',
             'priority': 10, 'weight': 20, 'port': 5060, 'target': 'b\u00fccher.example', 'ttl': 300},
        ])
        self.assertEqual(sorted((r['type'], r['name'], r['data']) for r in new),
                         [('CNAME', 'w\u00fcw', 'b\u00fccher.example'),
                          ('SRV', 'b\u00fccher', 'b\u00fccher.example')])

    def test_legacy_literal_invalid_is_invalid_template(self):
        for rec in ({'type': 'A', 'host': '\u2603', 'pointsTo': '192.0.2.1', 'ttl': 300},
                    {'type': 'CNAME', 'host': 'www', 'pointsTo': 'xn--zz.example', 'ttl': 300},
                    {'type': 'SRV', 'name': self.L64, 'service': '_sip', 'protocol': '_tcp',
                     'priority': 10, 'weight': 20, 'port': 5060, 'target': 'a.example', 'ttl': 300}):
            with self.assertRaises(InvalidTemplate, msg=repr(rec)):
                self._process([rec])

    def test_legacy_variable_invalid_is_invalid_data(self):
        with self.assertRaises(InvalidData) as ctx:
            self._process([{'type': 'CNAME', 'host': 'www', 'pointsTo': '%t%', 'ttl': 300}],
                          params={'t': '\u2603.example'})
        self.assertNotIsInstance(ctx.exception, InvalidTemplate)
        with self.assertRaises(InvalidData):
            self._process([{'type': 'A', 'host': '%h%', 'pointsTo': '192.0.2.1', 'ttl': 300}],
                          params={'h': 'ab--cd'})

    def test_domain_param_rejected_both_modes(self):
        rec = {'type': 'A', 'host': 'www', 'pointsTo': '192.0.2.1', 'ttl': 300}
        for mode in ('legacy', 'standard-strict'):
            for domain in ('', 'sub', 'example.com.', 'example.com ', 'example.com\u00a0',
                           '192.0.2.1', '_x.example.com', '\u2603.example', None):
                with self.assertRaises(InvalidData, msg=(mode, domain)):
                    self._process([dict(rec)], domain=domain, compliance_mode=mode)

    def test_domain_param_ulabel_lowercased_both_modes(self):
        rec = {'type': 'CNAME', 'host': 'www', 'pointsTo': '@', 'ttl': 300}
        for mode in ('legacy', 'standard-strict'):
            new, _, _ = self._process([dict(rec)], domain='B\u00fccher.example',
                                      compliance_mode=mode)
            self.assertEqual(new[0]['data'], 'b\u00fccher.example', mode)

    def test_host_param_both_modes(self):
        rec = {'type': 'A', 'host': '@', 'pointsTo': '192.0.2.1', 'ttl': 300}
        for mode in ('legacy', 'standard-strict'):
            for host in ('b\u00fc\u2603', 'xn--zz', 'a..b', 'a.'):
                with self.assertRaises(InvalidData, msg=(mode, host)):
                    self._process([dict(rec)], host=host, compliance_mode=mode)
            for host, name in (('B\u00fccher', 'b\u00fccher'), ('_token.app', '_token.app'),
                               ('dkim1_key', 'dkim1_key'), ('', '@')):
                new, _, _ = self._process([dict(rec)], host=host, compliance_mode=mode)
                self.assertEqual(new[0]['name'], name, (mode, host))

    def test_legacy_ulabel_conflicts_with_alabel(self):
        zone = [{'type': 'A', 'name': 'xn--bcher-kva', 'data': '192.0.2.9', 'ttl': 300},
                {'type': 'MX', 'name': 'b\u00fccher', 'data': 'old.example', 'priority': 5, 'ttl': 300},
                {'type': 'A', 'name': 'www.xn--bcher-kva', 'data': '192.0.2.9', 'ttl': 300}]
        new, deleted, _ = self._process([
            {'type': 'A', 'host': 'b\u00fccher', 'pointsTo': '192.0.2.1', 'ttl': 300},
            {'type': 'MX', 'host': 'xn--bcher-kva', 'pointsTo': 'mx.example', 'priority': 10, 'ttl': 300},
        ], zone_records=zone)
        self.assertEqual(len(new), 2)
        self.assertEqual(sorted((r['type'], r['name']) for r in deleted),
                         [('A', 'xn--bcher-kva'), ('MX', 'b\u00fccher')])

    def test_legacy_ns_zone_cut_normalised(self):
        zone = [{'type': 'A', 'name': 'www.xn--bcher-kva', 'data': '192.0.2.9', 'ttl': 300}]
        _, deleted, _ = self._process(
            [{'type': 'NS', 'host': 'b\u00fccher', 'pointsTo': 'ns1.example.net', 'ttl': 300}],
            zone_records=zone)
        self.assertEqual([r['name'] for r in deleted], ['www.xn--bcher-kva'])

    def test_legacy_identical_data_normalised(self):
        zone = [{'type': 'TXT', 'name': 'xn--bcher-kva', 'data': 'hello', 'ttl': 300}]
        new, deleted, final = self._process(
            [{'type': 'TXT', 'host': 'b\u00fccher', 'data': 'hello', 'ttl': 300}],
            zone_records=zone)
        self.assertEqual((len(new), len(deleted)), (0, 0))
        self.assertEqual([r['name'] for r in final], ['xn--bcher-kva'])


if __name__ == '__main__':
    unittest.main()
