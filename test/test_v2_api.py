# coding=utf-8
"""
Python API of issue #130: the draft-05-only v2 API in the module
domainconnectzone.v2 (DomainConnect, process_records, get_records_variables,
DomainConnectTemplates.get_variable_names, ApplyResult) and the deprecated
legacy API of the package (the same names, as in 4.7.3).
"""
import dataclasses
import inspect
import unittest
import warnings

import domainconnectzone
from domainconnectzone import (
    DomainConnect, DomainConnectTemplates,
    InvalidData, InvalidGroupId, InvalidTemplate, InvalidSignature,
    process_records)
from domainconnectzone import v2
from domainconnectzone.v2 import ApplyResult
from domainconnectzone.DomainConnectImpl import (
    get_active_records, get_records_variables, is_active_record)


DOMAIN = 'example.com'
A_TEMPLATE = [{'type': 'A', 'host': 'www', 'pointsTo': '%ip%', 'ttl': 300}]
GROUPED = [{'type': 'A', 'host': '@', 'pointsTo': '%ip%', 'ttl': 300, 'groupId': 'g1'}]


def _template(records=None, **extra):
    template = {'providerId': 'example.org', 'serviceId': 'svc',
                'records': [dict(r) for r in (records or A_TEMPLATE)]}
    template.update(extra)
    return template


def _v2(zone, records=None, params=None, **kwargs):
    return v2.process_records(records or A_TEMPLATE, zone, DOMAIN, '',
                              params or {'ip': '192.0.2.1'}, **kwargs)


class V2ModuleTests(unittest.TestCase):
    """#130: the draft-05 API lives in domainconnectzone.v2 under the names of
    the existing API; no DomainConnectV2 / *_v2 names."""

    def test_names(self):
        from domainconnectzone.v2 import (  # noqa: F401
            DomainConnect as D, DomainConnectTemplates as T, process_records as P,
            get_records_variables as G)
        self.assertIsNot(D, domainconnectzone.DomainConnect)
        self.assertIsNot(P, domainconnectzone.process_records)
        self.assertIsNot(G, get_records_variables)
        self.assertTrue(issubclass(T, DomainConnectTemplates))
        self.assertEqual('DomainConnect', D.__name__)
        self.assertEqual('process_records', P.__name__)
        self.assertEqual('get_records_variables', G.__name__)
        self.assertEqual('DomainConnectTemplates', T.__name__)
        for obj in (D, T, P, G):
            self.assertEqual('domainconnectzone.v2', obj.__module__, obj)

    def test_no_v2_suffix_names(self):
        from domainconnectzone import DomainConnectImpl, DomainConnectTemplates as DCT
        for mod in (domainconnectzone, DomainConnectImpl, v2):
            for name in ('DomainConnectV2', 'process_records_v2', 'get_records_variables_v2'):
                self.assertFalse(hasattr(mod, name), (mod.__name__, name))
        for cls in (DCT, v2.DomainConnectTemplates):
            self.assertFalse(hasattr(cls, 'get_variable_names_v2'))
        self.assertFalse(hasattr(domainconnectzone, 'ApplyResult'))

    def test_package_keeps_the_472_names(self):
        for name in ('DomainConnect', 'process_records', 'DomainConnectTemplates',
                     'InvalidTemplate', 'HostRequired', 'InvalidSignature',
                     'MissingParameter', 'InvalidData', 'resolve_variables',
                     'verify_sig', 'generate_sig', 'get_publickey', 'qs2dict', 'qsfilter'):
            self.assertTrue(hasattr(domainconnectzone, name), name)
        self.assertIs(domainconnectzone.DomainConnect,
                      domainconnectzone.DomainConnectImpl.DomainConnect)

    def test_v2_templates_class_same_except_variable_names(self):
        import tempfile
        tdir = tempfile.mkdtemp()
        with warnings.catch_warnings():
            warnings.simplefilter('error', DeprecationWarning)
            t = v2.DomainConnectTemplates(tdir)
            t.validate_template(_template(providerName='Example', serviceName='Service'))
            v2.DomainConnectTemplates.get_variable_names(_template())
            t.get_variable_names(_template())
        with self.assertRaises(InvalidGroupId):
            t.get_variable_names(_template(GROUPED), group=['nope'])


class ApplyResultTests(unittest.TestCase):

    def test_dataclass_in_result_module(self):
        from domainconnectzone.result import ApplyResult as R
        self.assertIs(R, ApplyResult)
        self.assertIs(v2.ApplyResult, ApplyResult)
        self.assertTrue(dataclasses.is_dataclass(ApplyResult))
        self.assertEqual(['created', 'deleted', 'changed', 'final'],
                         [f.name for f in dataclasses.fields(ApplyResult)])

    def test_process_records_v2_returns_apply_result(self):
        result = _v2([])
        self.assertIsInstance(result, ApplyResult)
        self.assertEqual(1, len(result.created))
        self.assertEqual([], result.deleted)
        self.assertEqual([], result.changed)
        self.assertEqual(result.created, result.final)

    def test_apply_template_v2_returns_apply_result(self):
        result = v2.DomainConnect(template=_template()).apply_template(
            [], DOMAIN, '', {'ip': '192.0.2.1'})
        self.assertIsInstance(result, ApplyResult)
        self.assertEqual(1, len(result.created))


class PairingTests(unittest.TestCase):
    """created / deleted / changed (#130)."""

    def test_unique_host_and_type_is_a_change(self):
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.9', 'ttl': 300}]
        result = _v2(zone)
        self.assertEqual([], result.created)
        self.assertEqual([], result.deleted)
        self.assertEqual(1, len(result.changed))
        before, after = result.changed[0]
        self.assertEqual('192.0.2.9', before['data'])
        self.assertEqual('192.0.2.1', after['data'])

    def test_ambiguous_is_delete_and_create(self):
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.8', 'ttl': 300},
                {'type': 'A', 'name': 'www', 'data': '192.0.2.9', 'ttl': 300}]
        result = _v2(zone)
        self.assertEqual(1, len(result.created))
        self.assertEqual(2, len(result.deleted))
        self.assertEqual([], result.changed)

    def test_two_added_one_deleted_is_ambiguous(self):
        records = A_TEMPLATE + [{'type': 'A', 'host': 'www', 'pointsTo': '192.0.2.2',
                                 'ttl': 300}]
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.9', 'ttl': 300}]
        result = _v2(zone, records)
        self.assertEqual(2, len(result.created))
        self.assertEqual(1, len(result.deleted))
        self.assertEqual([], result.changed)

    def test_other_host_or_type_is_not_a_change(self):
        # CNAME at www deletes the TXT at www: different type, not a change
        zone = [{'type': 'TXT', 'name': 'www', 'data': 'x', 'ttl': 300}]
        records = [{'type': 'CNAME', 'host': 'www', 'pointsTo': 'target.example.net',
                    'ttl': 300}]
        result = _v2(zone, records)
        self.assertEqual(1, len(result.created))
        self.assertEqual(1, len(result.deleted))
        self.assertEqual([], result.changed)

    def test_ownership_only_change(self):
        # identical unowned record becomes shared (#75): only its _dc2 changes
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.1', 'ttl': 300}]
        result = _v2(zone, multi_aware=True, provider_id='example.org',
                     service_id='svc', unique_id='u1')
        self.assertEqual([], result.created)
        self.assertEqual([], result.deleted)
        self.assertEqual(1, len(result.changed))
        before, after = result.changed[0]
        self.assertNotIn('_dc2', before)
        self.assertEqual('u1', after['_dc2'][-1]['id'])

    def test_no_internal_flags_in_output(self):
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.8', 'ttl': 300},
                {'type': 'A', 'name': 'www', 'data': '192.0.2.9', 'ttl': 300},
                {'type': 'A', 'name': 'other', 'data': '192.0.2.7', 'ttl': 300}]
        result = _v2(zone)
        records = result.created + result.deleted + result.final + \
            [r for pair in result.changed for r in pair]
        for record in records:
            self.assertNotIn('_delete', record)
            self.assertNotIn('_replace', record)
        result = _v2([{'type': 'A', 'name': 'www', 'data': '192.0.2.9', 'ttl': 300}])
        for record in result.changed[0]:
            self.assertNotIn('_delete', record)


class RecordIdTests(unittest.TestCase):
    """Client record ids on input zone records (#130, Q3, Q6)."""

    def test_deleted_keeps_id(self):
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.8', 'ttl': 300, 'id': 'R1'},
                {'type': 'A', 'name': 'www', 'data': '192.0.2.9', 'ttl': 300, 'id': 'R2'}]
        result = _v2(zone)
        self.assertEqual(['R1', 'R2'], sorted(r['id'] for r in result.deleted))
        self.assertNotIn('id', result.created[0])

    def test_change_before_and_after_carry_id(self):
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.9', 'ttl': 300, 'id': 'AbC'}]
        result = _v2(zone)
        before, after = result.changed[0]
        self.assertEqual('AbC', before['id'])
        self.assertEqual('AbC', after['id'])

    def test_surviving_record_keeps_id_unchanged_case(self):
        zone = [{'type': 'TXT', 'name': 'other', 'data': 'x', 'ttl': 300, 'id': 'MixedCase'}]
        result = _v2(zone)
        self.assertIn('MixedCase', [r.get('id') for r in result.final])

    def test_id_not_compared_for_identical_records(self):
        # an identical record with an id is still identical (#75): no change
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.1', 'ttl': 300, 'id': 'R1'}]
        result = _v2(zone)
        self.assertEqual(([], [], []), (result.created, result.deleted, result.changed))
        self.assertEqual('R1', result.final[0]['id'])

    def test_ownership_only_change_keeps_id(self):
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.1', 'ttl': 300, 'id': 'R1'},
                {'type': 'A', 'name': 'www', 'data': '192.0.2.2', 'ttl': 300, 'id': 'R2'}]
        records = A_TEMPLATE + [{'type': 'A', 'host': 'www', 'pointsTo': '192.0.2.2',
                                 'ttl': 300}]
        result = _v2(zone, records, multi_aware=True, provider_id='example.org',
                     service_id='svc', unique_id='u1')
        self.assertEqual([], result.created)
        self.assertEqual([], result.deleted)
        self.assertEqual(['R1', 'R2'], sorted(b['id'] for b, a in result.changed))
        for before, after in result.changed:
            self.assertEqual(before['id'], after['id'])

    def test_unchanged_reapply_keeps_id(self):
        # #141: nothing is reported, the client id stays
        ids = dict(multi_aware=True, provider_id='example.org', service_id='svc')
        zone = _v2([], unique_id='u1', **ids).final
        zone[0]['id'] = 'R1'
        result = _v2(zone, unique_id='u2', **ids)
        self.assertEqual(([], [], []), (result.created, result.deleted, result.changed))
        self.assertEqual(zone, result.final)

    def test_caller_records_not_mutated(self):
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.9', 'ttl': 300, 'id': 'R1'}]
        _v2(zone)
        self.assertEqual([{'type': 'A', 'name': 'www', 'data': '192.0.2.9', 'ttl': 300,
                           'id': 'R1'}], zone)

    def test_invalid_ids_raise_invalid_data(self):
        for ids in ((1, None), ('R1', 'R1'), ([], None), (None, b'x')):
            zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.9', 'ttl': 300},
                    {'type': 'TXT', 'name': 'x', 'data': 'y', 'ttl': 300}]
            for rec, value in zip(zone, ids):
                if value is not None:
                    rec['id'] = value
            with self.assertRaises(InvalidData, msg=repr(ids)):
                _v2(zone)
            self.assertNotIn('_delete', zone[0])


class V2ApiTests(unittest.TestCase):

    def test_v2_signatures(self):
        params = list(inspect.signature(v2.DomainConnect.__init__).parameters)
        self.assertEqual(['self', 'provider_id', 'service_id', 'template_path', 'template',
                          'redir_template_records', 'ttl_policy', 'understood_extensions'],
                         params)
        params = list(inspect.signature(v2.DomainConnect.apply_template).parameters)
        self.assertEqual(['self', 'zone_records', 'domain', 'host', 'params', 'group_ids',
                          'query_string', 'ignore_signature', 'multi_aware',
                          'unique_id', 'mode'], params)
        self.assertEqual(['self', 'query_string', 'ignore_signature'],
                         list(inspect.signature(v2.DomainConnect.verify_sig).parameters))
        self.assertNotIn('compliance_mode', inspect.signature(v2.process_records).parameters)

    def test_v2_is_draft05(self):
        # #66: a group id matching no record raises InvalidGroupId
        with self.assertRaises(InvalidGroupId):
            v2.process_records(GROUPED, [], DOMAIN, '', {'ip': '192.0.2.1'}, ['nope'])
        with self.assertRaises(InvalidGroupId):
            v2.get_records_variables(GROUPED, group=['nope'])
        with self.assertRaises(InvalidGroupId):
            v2.DomainConnectTemplates.get_variable_names(_template(GROUPED), group=['nope'])

    def test_v2_keeps_mode(self):
        dc = v2.DomainConnect(template=_template(syncBlock=True))
        with self.assertRaises(InvalidTemplate):
            dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'})
        result = dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'}, mode='async')
        self.assertEqual(1, len(result.created))

    def test_v2_ttl_policy_and_extensions(self):
        dc = v2.DomainConnect(template=_template(), ttl_policy={'min': 600},
                             understood_extensions=['vnd.example.foo'])
        result = dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'})
        self.assertEqual(600, result.created[0]['ttl'])
        self.assertEqual(frozenset(['vnd.example.foo']), dc.understood_extensions)

    def test_v2_emits_no_deprecation_warning(self):
        with warnings.catch_warnings():
            warnings.simplefilter('error', DeprecationWarning)
            dc = v2.DomainConnect(template=_template())
            dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'})
            _v2([])
            v2.get_records_variables(A_TEMPLATE)
            v2.DomainConnectTemplates.get_variable_names(_template())

    def test_v2_writes_dc2(self):
        result = _v2([], multi_aware=True, provider_id='example.org', service_id='svc',
                     unique_id='u1')
        self.assertIn('_dc2', result.created[0])

    def test_reapply_keeps_generated_id(self):
        # #141: the generated uuid of the first apply is kept by a re-apply
        dc = v2.DomainConnect(template=_template())
        first = dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'}, multi_aware=True)
        second = dc.apply_template(first.final, DOMAIN, '', {'ip': '192.0.2.2'},
                                   multi_aware=True)
        self.assertEqual(first.final[0]['_dc2'], second.final[0]['_dc2'])
        self.assertEqual('192.0.2.2', second.final[0]['data'])

    def test_reapply_at_apex_keeps_instance_id(self):
        # #181: None and '' name the same host. Only the A record changes.
        records = [{'type': 'A', 'host': '@', 'pointsTo': '%ip%', 'ttl': 300},
                   {'type': 'TXT', 'host': '@', 'data': 'hello', 'ttl': 300}]
        dc = v2.DomainConnect(template=_template(records))
        for host in (None, ''):
            first = dc.apply_template([], DOMAIN, host, {'ip': '192.0.2.1'},
                                      multi_aware=True, unique_id='u1')
            self.assertEqual({''}, {e['host'] for r in first.final for e in r['_dc2']})
            for again in (None, ''):
                with self.subTest(host=host, again=again):
                    result = dc.apply_template(first.final, DOMAIN, again, {'ip': '192.0.2.2'},
                                               multi_aware=True, unique_id='u2')
                    self.assertEqual({'u1'}, {e['id'] for r in result.final for e in r['_dc2']})
                    self.assertEqual(([], []), (result.created, result.deleted))
                    self.assertEqual(['A'], [before['type'] for before, _ in result.changed])
                    self.assertEqual('192.0.2.2', result.changed[0][1]['data'])

    def test_reapply_matches_stored_null_host(self):
        # #181: records of one instance can have both spellings after an update.
        owner = {'id': 'u1', 'providerId': 'example.org', 'serviceId': 'svc',
                 'host': None, 'essential': 'Always'}
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.1', 'ttl': 300,
                 '_dc2': [owner]},
                {'type': 'TXT', 'name': '@', 'data': 'hello', 'ttl': 300,
                 '_dc2': [dict(owner, host='')]}]
        records = A_TEMPLATE + [{'type': 'TXT', 'host': '@', 'data': 'hello', 'ttl': 300}]
        result = _v2(zone, records, multi_aware=True, provider_id='example.org',
                     service_id='svc', unique_id='u2')
        self.assertEqual(([], [], []), (result.created, result.deleted, result.changed))
        self.assertEqual(zone, result.final)

    def test_reapply_at_apex_requires_an_explicit_host(self):
        owner = {'id': 'u1', 'providerId': 'example.org', 'serviceId': 'svc',
                 'essential': 'Always'}
        for entry in (owner, dict(owner, host=False), dict(owner, host='sub')):
            with self.subTest(entry=entry):
                zone = [{'type': 'TXT', 'name': 'other', 'data': 'hello', 'ttl': 300,
                         '_dc2': [entry]}]
                result = _v2(zone, multi_aware=True, provider_id='example.org',
                             service_id='svc', unique_id='u2')
                self.assertIn(zone[0], result.final)
                self.assertEqual('u2', result.created[0]['_dc2'][0]['id'])

    def test_reapply_conflict_does_not_cascade_into_itself(self):
        # #141: the instance owns the SPF record as a plain TXT record
        # (essential Always) next to another template's SPF rules.  A re-apply
        # that replaces the SPF record must not remove the entries it has just
        # written on a shared record.
        me = {'id': 'u1', 'providerId': 'example.org', 'serviceId': 'svc', 'host': '',
              'essential': 'Always'}
        other = dict(me, id='u2', providerId='example.net')
        spf = dict(other, essential='OnApply', spfTerms=['include:a.example'])
        zone = [{'type': 'TXT', 'name': 'www', 'data': 'v=spf1 include:a.example ~all',
                 'ttl': 300, '_dc2': [spf, me]},
                {'type': 'A', 'name': 'a', 'data': '192.0.2.1', 'ttl': 300,
                 '_dc2': [other, me]}]
        records = [{'type': 'TXT', 'host': 'www', 'data': 'new', 'ttl': 300,
                    'txtConflictMatchingMode': 'All'},
                   {'type': 'A', 'host': 'a', 'pointsTo': '192.0.2.1', 'ttl': 300}]
        result = _v2(zone, records, multi_aware=True, provider_id='example.org',
                     service_id='svc', unique_id='u3')
        owners = {r['name']: [e['id'] for e in r['_dc2']] for r in result.final}
        self.assertEqual({'www': ['u1'], 'a': ['u2', 'u1']}, owners)

    def test_is_active_record_draft05_only(self):
        self.assertNotIn('compliance_mode', inspect.signature(is_active_record).parameters)
        self.assertNotIn('compliance_mode', inspect.signature(get_active_records).parameters)
        # draft-05 (#67): '' counts as not supplied
        self.assertTrue(is_active_record(GROUPED[0], ['']))
        self.assertEqual(GROUPED, get_active_records(GROUPED, ['']))


class LegacyApiTests(unittest.TestCase):
    """The deprecated API: 4.x signatures, legacy behaviour (#130)."""

    def test_legacy_signatures(self):
        params = list(inspect.signature(DomainConnect.__init__).parameters)
        self.assertEqual(['self', 'provider_id', 'service_id', 'template_path', 'template',
                          'redir_template_records'], params)
        params = list(inspect.signature(DomainConnect.apply_template).parameters)
        self.assertEqual(['self', 'zone_records', 'domain', 'host', 'params', 'group_ids',
                          'qs', 'sig', 'key', 'ignore_signature', 'multi_aware',
                          'unique_id'], params)
        params = list(inspect.signature(process_records).parameters)
        self.assertEqual(['template_records', 'zone_records', 'domain', 'host', 'params',
                          'group_ids', 'multi_aware', 'multi_instance', 'provider_id',
                          'service_id', 'unique_id', 'redirect_records'], params)
        self.assertEqual(['template_records', 'group'],
                         list(inspect.signature(get_records_variables).parameters))
        self.assertEqual(['template', 'variables', 'group'], list(
            inspect.signature(DomainConnectTemplates.get_variable_names).parameters))

    def test_no_compliance_mode_constants(self):
        from domainconnectzone import checks
        for name in ('COMPLIANCE_STANDARD_STRICT', 'COMPLIANCE_LEGACY', 'COMPLIANCE_MODES',
                     'DEFAULT_COMPLIANCE_MODE', 'check_compliance_mode'):
            self.assertFalse(hasattr(checks, name), name)

    def test_deprecation_warnings(self):
        calls = {
            'DomainConnect': lambda: DomainConnect(template=_template()),
            'process_records': lambda: process_records(
                A_TEMPLATE, [], DOMAIN, '', {'ip': '192.0.2.1'}, None),
            'get_records_variables': lambda: get_records_variables(A_TEMPLATE),
            'get_variable_names': lambda: DomainConnectTemplates.get_variable_names(
                _template()),
        }
        for name, call in calls.items():
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                call()
            messages = [str(w.message) for w in caught
                        if issubclass(w.category, DeprecationWarning)]
            self.assertEqual(1, len(messages), name)
            self.assertIn('deprecated', messages[0], name)
            target = 'DomainConnectTemplates.' + name if name == 'get_variable_names' else name
            self.assertIn('Use domainconnectzone.v2.' + target, messages[0], name)

    def test_apply_template_warns_only_in_constructor(self):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            dc = DomainConnect(template=_template())
        with warnings.catch_warnings():
            warnings.simplefilter('error', DeprecationWarning)
            dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'})

    def _legacy(self, template):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            return DomainConnect(template=template)

    def test_legacy_returns_tuple_and_dc(self):
        new, deleted, final = self._legacy(_template()).apply_template(
            [], DOMAIN, '', {'ip': '192.0.2.1'}, multi_aware=True, unique_id='u1')
        self.assertIn('_dc', new[0])
        self.assertNotIn('_dc2', new[0])

    def test_legacy_group_no_match_not_raised(self):
        # legacy (pre-#66): no InvalidGroupId
        new, deleted, final = self._legacy(_template(GROUPED)).apply_template(
            [], DOMAIN, '', {'ip': '192.0.2.1'}, group_ids=['nope'])
        self.assertEqual([], new)

    def test_legacy_group_reapply_matches_stored_null_host(self):
        owner = {'id': 'u1', 'providerId': 'example.org', 'serviceId': 'svc',
                 'host': None, 'essential': 'Always', 'groupId': 'g1'}
        zone = [{'type': 'A', 'name': '@', 'data': '192.0.2.1', 'ttl': 300,
                 '_dc': owner},
                {'type': 'TXT', 'name': 'keep', 'data': 'hello', 'ttl': 300,
                 '_dc': dict(owner, groupId='g2')}]
        dc = self._legacy(_template(GROUPED))
        new, deleted, final = dc.apply_template(zone, DOMAIN, '', {'ip': '192.0.2.2'},
                                                group_ids=['g1'], multi_aware=True, unique_id='u2')
        self.assertEqual('u1', new[0]['_dc']['id'])
        self.assertIn(zone[1], final)

    def test_legacy_no_syncblock_check(self):
        new, deleted, final = self._legacy(_template(syncBlock=True)).apply_template(
            [], DOMAIN, '', {'ip': '192.0.2.1'})
        self.assertEqual(1, len(new))

    def test_legacy_signature_rule(self):
        dc = self._legacy(_template(syncPubKeyDomain='keys.example.net'))
        with self.assertRaises(InvalidSignature):
            dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'})
        new, deleted, final = dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'},
                                                ignore_signature=True)
        self.assertEqual(1, len(new))


# ---------------------------------------------------------------------------
# Signatures from the full query string (#130 rework): v2 takes the received
# query string with sig and key and splits it itself.
# ---------------------------------------------------------------------------
def _sig_fixture():
    import os
    import yaml
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'compliance',
                        'verify_signature', 'signature.yaml')
    with open(path) as handle:
        suite = yaml.safe_load(handle)
    case = [c for c in suite['tests'] if c['id'] == 'd05_sig_valid'][0]['input']
    import urllib.parse
    if 'query_string' in case:
        # SIGNED + '&sig=' + SIG + '&key=_dck1'
        signed, rest = case['query_string'].split('&sig=', 1)
        sig = rest.split('&key=', 1)[0]
    else:
        signed, sig = case['qs'], case['sig']
    return case['dns'], signed, sig


try:
    from .harness_utils import mock_dns
except ImportError:
    from harness_utils import mock_dns  # type: ignore[no-redef]

SIG_DNS, SIGNED_QS, SIG = _sig_fixture()
SIG_ENC = SIG.replace('/', '%2F').replace('+', '%2B').replace('=', '%3D')
SIG_RECORDS = [{'type': 'A', 'host': '@', 'pointsTo': '%IP%', 'ttl': 300}]


class InputNotModifiedTests(unittest.TestCase):
    """#138: process_records leaves its template_records and redirect_records
    arguments unchanged, in both APIs (also tracking)."""

    TEMPLATE = [
        {'type': 'A', 'host': 'foo', 'pointsTo': '%ip%', 'ttl': 300},
        {'type': 'CNAME', 'host': 'www', 'pointsTo': 'target.example.net', 'ttl': '300'},
        {'type': 'SRV', 'name': '@', 'service': '_SIP', 'protocol': '_TCP', 'priority': '1',
         'weight': 1, 'port': 5060, 'target': 'sip.example.net', 'ttl': 300},
        {'type': 'TXT', 'host': '@', 'data': '"a" "b"', 'ttl': 300},
        {'type': 'SPFM', 'host': '@', 'spfRules': 'include:spf.example.net'},
        {'type': 'CAA', 'host': 'caa', 'data': '0 issue "ca.example.net"', 'ttl': 300},
        {'type': 'REDIR301', 'host': 'go', 'target': 'https://example.net/'},
    ]
    REDIRECT = [{'type': 'A', 'pointsTo': '192.0.2.80', 'ttl': 300}]

    def _check(self, fn):
        import copy
        for multi_aware in (False, True):
            with self.subTest(multi_aware=multi_aware):
                template = copy.deepcopy(self.TEMPLATE)
                redirect = copy.deepcopy(self.REDIRECT)
                fn(template, [], DOMAIN, 'bar', {'ip': '192.0.2.1'}, None,
                   multi_aware=multi_aware, redirect_records=redirect)
                self.assertEqual(self.TEMPLATE, template)
                self.assertEqual(self.REDIRECT, redirect)

    def test_v2_process_records(self):
        self._check(v2.process_records)

    def test_legacy_process_records(self):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            self._check(process_records)

    def test_repeated_call_same_result(self):
        template = [dict(r) for r in self.TEMPLATE[:1]]
        first = v2.process_records(template, [], DOMAIN, 'bar', {'ip': '192.0.2.1'})
        second = v2.process_records(template, [], DOMAIN, 'bar', {'ip': '192.0.2.1'})
        self.assertEqual(first.created, second.created)
        self.assertEqual('foo.bar', second.created[0]['name'])


class QueryStringSignatureTests(unittest.TestCase):
    """v2 apply_template / verify_sig take the full received query string."""

    def _dc(self, **extra):
        return v2.DomainConnect(template=_template(SIG_RECORDS, syncPubKeyDomain='keys.example.net',
                                                  **extra))

    def _apply(self, query_string, **kwargs):
        with mock_dns(SIG_DNS):
            return self._dc().apply_template([], DOMAIN, '', {'IP': '192.0.2.1'},
                                             query_string=query_string, **kwargs)

    def _verify(self, query_string):
        with mock_dns(SIG_DNS):
            return self._dc().verify_sig(query_string)

    def _rejected(self, query_string, **kwargs):
        with self.assertRaises(InvalidSignature):
            self._apply(query_string, **kwargs)

    # valid
    def test_sig_key_at_end(self):
        self.assertEqual(1, len(self._apply(SIGNED_QS + '&sig=' + SIG + '&key=_dck1').created))

    def test_percent_encoded_sig(self):
        self.assertEqual(1, len(self._apply(SIGNED_QS + '&sig=' + SIG_ENC + '&key=_dck1').created))

    def test_key_first_sig_middle(self):
        first, rest = SIGNED_QS.split('&', 1)
        qs = 'key=_dck1&' + first + '&sig=' + SIG_ENC + '&' + rest
        self.assertEqual(1, len(self._apply(qs).created))

    def test_percent_encoded_key_value(self):
        self._verify(SIGNED_QS + '&sig=' + SIG_ENC + '&key=%5Fdck1')

    def test_percent_encoded_names(self):
        # names are matched after percent-decoding (qsfilter contract)
        self._verify(SIGNED_QS + '&si%67=' + SIG_ENC + '&%6Bey=_dck1')

    def test_verify_sig_valid(self):
        self.assertIsNone(self._verify(SIGNED_QS + '&sig=' + SIG + '&key=_dck1'))

    def test_ignore_signature(self):
        with mock_dns(SIG_DNS):
            self._dc().verify_sig('a=1', ignore_signature=True)
        self.assertEqual(1, len(self._apply(None, ignore_signature=True).created))

    # invalid
    def test_signed_part_changed(self):
        self._rejected(SIGNED_QS + '&x=1&sig=' + SIG + '&key=_dck1')

    def test_signed_part_reordered(self):
        first, rest = SIGNED_QS.split('&', 1)
        self._rejected(rest + '&' + first + '&sig=' + SIG + '&key=_dck1')

    def test_no_sig_no_key_sync(self):
        self._rejected(SIGNED_QS)

    def test_no_query_string_sync(self):
        self._rejected(None)

    def test_sig_without_key(self):
        self._rejected(SIGNED_QS + '&sig=' + SIG)
        self._rejected(SIGNED_QS + '&sig=' + SIG, mode='async')

    def test_key_without_sig(self):
        self._rejected(SIGNED_QS + '&key=_dck1')
        self._rejected(SIGNED_QS + '&key=_dck1', mode='async')

    def test_empty_sig(self):
        self._rejected(SIGNED_QS + '&sig=&key=_dck1')

    def test_duplicate_sig(self):
        self._rejected(SIGNED_QS + '&sig=' + SIG + '&sig=' + SIG + '&key=_dck1')

    def test_duplicate_key(self):
        self._rejected(SIGNED_QS + '&sig=' + SIG + '&key=_dck1&key=_dck1')

    def test_duplicate_sig_verify_sig(self):
        with self.assertRaises(InvalidSignature):
            self._verify(SIGNED_QS + '&sig=' + SIG + '&si%67=' + SIG + '&key=_dck1')

    def test_malformed_name_escape(self):
        with self.assertRaises(InvalidData):
            self._apply(SIGNED_QS + '&s%zz=1&sig=' + SIG + '&key=_dck1')

    # async: no signature needed, but verified if sig or key is present
    def test_async_without_sig_and_key(self):
        self.assertEqual(1, len(self._apply(SIGNED_QS, mode='async').created))
        self.assertEqual(1, len(self._apply(None, mode='async').created))

    def test_async_with_valid_sig(self):
        self.assertEqual(1, len(self._apply(SIGNED_QS + '&sig=' + SIG_ENC + '&key=_dck1',
                                            mode='async').created))

    def test_async_with_bad_sig(self):
        self._rejected(SIGNED_QS + '&x=1&sig=' + SIG_ENC + '&key=_dck1', mode='async')

    def test_legacy_api_keeps_qs_sig_key(self):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            dc = DomainConnect(template=_template(SIG_RECORDS, syncPubKeyDomain='keys.example.net'))
            with mock_dns(SIG_DNS):
                dc.verify_sig(SIGNED_QS, SIG, '_dck1')
                new, _, _ = dc.apply_template([], DOMAIN, '', {'IP': '192.0.2.1'},
                                              qs=SIGNED_QS, sig=SIG, key='_dck1')
        self.assertEqual(1, len(new))


if __name__ == '__main__':
    unittest.main()
