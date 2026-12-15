# coding=utf-8
"""
Python API of issue #130: the draft-05-only v2 API (DomainConnectV2,
process_records_v2, get_records_variables_v2, get_variable_names_v2,
ApplyResult) and the deprecated legacy API (DomainConnect, process_records,
get_records_variables, get_variable_names) with its 4.x signatures.
"""
import dataclasses
import inspect
import unittest
import warnings

import domainconnectzone
from domainconnectzone import (
    ApplyResult, DomainConnect, DomainConnectTemplates, DomainConnectV2,
    InvalidData, InvalidGroupId, InvalidTemplate, InvalidSignature,
    process_records, process_records_v2)
from domainconnectzone.DomainConnectImpl import (
    get_active_records, get_records_variables, get_records_variables_v2,
    is_active_record)

DOMAIN = 'example.com'
A_TEMPLATE = [{'type': 'A', 'host': 'www', 'pointsTo': '%ip%', 'ttl': 300}]
GROUPED = [{'type': 'A', 'host': '@', 'pointsTo': '%ip%', 'ttl': 300, 'groupId': 'g1'}]


def _template(records=None, **extra):
    template = {'providerId': 'example.org', 'serviceId': 'svc',
                'records': [dict(r) for r in (records or A_TEMPLATE)]}
    template.update(extra)
    return template


def _v2(zone, records=None, params=None, **kwargs):
    return process_records_v2(records or A_TEMPLATE, zone, DOMAIN, '',
                              params or {'ip': '192.0.2.1'}, **kwargs)


class ApplyResultTests(unittest.TestCase):

    def test_dataclass_in_result_module(self):
        from domainconnectzone.result import ApplyResult as R
        self.assertIs(R, ApplyResult)
        self.assertIs(domainconnectzone.ApplyResult, ApplyResult)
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
        result = DomainConnectV2(template=_template()).apply_template(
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
        params = list(inspect.signature(DomainConnectV2.__init__).parameters)
        self.assertEqual(['self', 'provider_id', 'service_id', 'template_path', 'template',
                          'redir_template_records', 'ttl_policy', 'understood_extensions'],
                         params)
        params = list(inspect.signature(DomainConnectV2.apply_template).parameters)
        self.assertEqual(['self', 'zone_records', 'domain', 'host', 'params', 'group_ids',
                          'qs', 'sig', 'key', 'ignore_signature', 'multi_aware',
                          'unique_id', 'mode'], params)
        self.assertNotIn('compliance_mode', inspect.signature(process_records_v2).parameters)

    def test_v2_is_draft05(self):
        # #66: a group id matching no record raises InvalidGroupId
        with self.assertRaises(InvalidGroupId):
            process_records_v2(GROUPED, [], DOMAIN, '', {'ip': '192.0.2.1'}, ['nope'])
        with self.assertRaises(InvalidGroupId):
            get_records_variables_v2(GROUPED, group=['nope'])
        with self.assertRaises(InvalidGroupId):
            DomainConnectTemplates.get_variable_names_v2(_template(GROUPED), group=['nope'])

    def test_v2_keeps_mode(self):
        dc = DomainConnectV2(template=_template(syncBlock=True))
        with self.assertRaises(InvalidTemplate):
            dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'})
        result = dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'}, mode='async')
        self.assertEqual(1, len(result.created))

    def test_v2_ttl_policy_and_extensions(self):
        dc = DomainConnectV2(template=_template(), ttl_policy={'min': 600},
                             understood_extensions=['vnd.example.foo'])
        result = dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'})
        self.assertEqual(600, result.created[0]['ttl'])
        self.assertEqual(frozenset(['vnd.example.foo']), dc.understood_extensions)

    def test_v2_emits_no_deprecation_warning(self):
        with warnings.catch_warnings():
            warnings.simplefilter('error', DeprecationWarning)
            dc = DomainConnectV2(template=_template())
            dc.apply_template([], DOMAIN, '', {'ip': '192.0.2.1'})
            _v2([])
            get_records_variables_v2(A_TEMPLATE)
            DomainConnectTemplates.get_variable_names_v2(_template())

    def test_v2_writes_dc2(self):
        result = _v2([], multi_aware=True, provider_id='example.org', service_id='svc',
                     unique_id='u1')
        self.assertIn('_dc2', result.created[0])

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
            self.assertIn('V2' if name == 'DomainConnect' else name + '_v2', messages[0])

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


if __name__ == '__main__':
    unittest.main()
