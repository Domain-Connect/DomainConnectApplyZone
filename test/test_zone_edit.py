# coding=utf-8
"""
Python API of issues #142 and #143 (v2 API, project-specific):

- #142: remove an applied template instance (v2.remove_template,
  v2.remove_template_instance, v2.DomainConnect.remove_template);
- #143: edit records of a tracked zone by hand (v2.edit_records): remove and
  add records, with the conflicts of the added records and the ownership
  cascade of every deleted record.

All return an EditResult (an ApplyResult with removed_instances).  The zones
are built with v2.process_records(multi_aware=True), so the ownership data
is the one the library writes.
"""
import copy
import unittest

from domainconnectzone import InvalidData, InvalidGroupId
from domainconnectzone import v2
from domainconnectzone.v2 import ApplyResult, EditResult


DOMAIN = 'example.com'

MAIL = [
    {'type': 'MX', 'host': '@', 'pointsTo': 'mx.example.net', 'priority': 10,
     'ttl': 3600},
    {'type': 'A', 'host': 'mail', 'pointsTo': '192.0.2.1', 'ttl': 3600},
    {'type': 'TXT', 'host': '@', 'data': 'mail-verify=1', 'ttl': 3600,
     'essential': 'OnApply'},
]
WEB = [{'type': 'A', 'host': 'www', 'pointsTo': '192.0.2.2', 'ttl': 300}]
# shares the A record at mail with MAIL
MAIL_A = [{'type': 'A', 'host': 'mail', 'pointsTo': '192.0.2.1', 'ttl': 3600}]
GROUPED = [
    {'type': 'A', 'host': 'g1', 'pointsTo': '192.0.2.11', 'ttl': 300, 'groupId': 'g1'},
    {'type': 'A', 'host': 'g2', 'pointsTo': '192.0.2.12', 'ttl': 300, 'groupId': 'g2'},
    {'type': 'TXT', 'host': '@', 'data': 'grouped=1', 'ttl': 300},
]
SPF_A = [{'type': 'SPFM', 'host': '@', 'spfRules': 'include:a.example'},
         {'type': 'A', 'host': 'spfa', 'pointsTo': '192.0.2.21', 'ttl': 300}]
SPF_B = [{'type': 'SPFM', 'host': '@', 'spfRules': 'include:b.example'}]


def _apply(zone, records, provider='mail.example', service='svc', host='',
           unique_id='u1', **kwargs):
    return v2.process_records(records, zone, DOMAIN, host, {},
                              multi_aware=True, provider_id=provider,
                              service_id=service, unique_id=unique_id,
                              **kwargs).final


def _find(records, rtype, name, data=None):
    found = [r for r in records if r['type'] == rtype and r['name'] == name and
             (data is None or r['data'] == data)]
    assert len(found) == 1, (rtype, name, data, records)
    return found[0]


def _has(records, rtype, name, data=None):
    return any(r['type'] == rtype and r['name'] == name and
               (data is None or r['data'] == data) for r in records)


def _owners(record):
    return [e.get('id') for e in record.get('_dc2') or []]


def _with_ids(zone):
    zone = copy.deepcopy(zone)
    for i, record in enumerate(zone):
        record['id'] = 'r{}'.format(i)
    return zone


def _instance(instance_id, provider='mail.example', service='svc', host=''):
    return {'id': instance_id, 'providerId': provider, 'serviceId': service,
            'host': host}


class EditResultTests(unittest.TestCase):

    def test_edit_result_is_apply_result(self):
        result = v2.edit_records([])
        self.assertIsInstance(result, ApplyResult)
        self.assertIsInstance(result, EditResult)
        self.assertEqual([], result.created)
        self.assertEqual([], result.deleted)
        self.assertEqual([], result.changed)
        self.assertEqual([], result.final)
        self.assertEqual([], result.removed_instances)

    def test_exported_names(self):
        for name in ('remove_template', 'remove_template_instance',
                     'edit_records', 'EditResult'):
            self.assertIn(name, v2.__all__)


class RemoveTemplateTests(unittest.TestCase):
    """#142: remove an applied template instance."""

    def setUp(self):
        self.zone = _apply([], MAIL)
        self.zone = _apply(self.zone, WEB, provider='web.example', unique_id='w1')
        self.zone.append({'type': 'A', 'name': 'other', 'data': '192.0.2.99',
                          'ttl': 60})

    def test_removes_all_records_of_the_instance(self):
        before = copy.deepcopy(self.zone)
        result = v2.remove_template(self.zone, 'mail.example', 'svc', '')
        self.assertEqual(before, self.zone, 'input must not be modified')
        self.assertEqual([], result.created)
        self.assertEqual([], result.changed)
        self.assertEqual(3, len(result.deleted))
        for rtype, name in (('MX', '@'), ('A', 'mail'), ('TXT', '@')):
            self.assertTrue(_has(result.deleted, rtype, name))
            self.assertFalse(_has(result.final, rtype, name))
        self.assertTrue(_has(result.final, 'A', 'www'))
        self.assertTrue(_has(result.final, 'A', 'other'))
        self.assertEqual([_instance('u1')], result.removed_instances)

    def test_no_match_is_a_no_op(self):
        result = v2.remove_template(self.zone, 'nope.example', 'svc', '')
        self.assertEqual(([], [], []),
                         (result.created, result.deleted, result.changed))
        self.assertEqual(len(self.zone), len(result.final))
        self.assertEqual([], result.removed_instances)

    def test_host_must_match(self):
        result = v2.remove_template(self.zone, 'mail.example', 'svc', 'sub')
        self.assertEqual([], result.deleted)

    def test_shared_record_stays_with_shortened_ownership(self):
        zone = _apply(self.zone, MAIL_A, provider='other.example', unique_id='o1')
        self.assertEqual(['u1', 'o1'], _owners(_find(zone, 'A', 'mail')))
        result = v2.remove_template(zone, 'mail.example', 'svc', '')
        self.assertFalse(_has(result.deleted, 'A', 'mail'))
        # ownership-only change (#77 Q5(2)): reported as a change
        changed = [(b, a) for b, a in result.changed if a['name'] == 'mail']
        self.assertEqual(1, len(changed))
        before, after = changed[0]
        self.assertEqual(['u1', 'o1'], _owners(before))
        self.assertEqual(['o1'], _owners(after))
        self.assertEqual(['o1'], _owners(_find(result.final, 'A', 'mail')))

    def test_pre_existing_record_becomes_unowned(self):
        zone = [{'type': 'A', 'name': 'mail', 'data': '192.0.2.1', 'ttl': 600}]
        zone = _apply(zone, MAIL)
        self.assertEqual([None, 'u1'], _owners(_find(zone, 'A', 'mail')))
        result = v2.remove_template(zone, 'mail.example', 'svc', '')
        record = _find(result.final, 'A', 'mail')
        self.assertNotIn('_dc2', record)
        self.assertEqual(600, record['ttl'])
        self.assertFalse(_has(result.deleted, 'A', 'mail'))
        self.assertTrue(_has(result.deleted, 'MX', '@'))

    def test_spf_record_recomputed_without_the_instance(self):
        zone = _apply([], SPF_A, provider='a.example', unique_id='a1')
        zone = _apply(zone, SPF_B, provider='b.example', unique_id='b1')
        self.assertEqual('v=spf1 include:b.example include:a.example ~all',
                         _find(zone, 'TXT', '@')['data'])
        result = v2.remove_template(zone, 'a.example', 'svc', '')
        self.assertEqual(1, len(result.changed))
        before, after = result.changed[0]
        self.assertEqual('v=spf1 include:b.example include:a.example ~all',
                         before['data'])
        self.assertEqual('v=spf1 include:b.example ~all', after['data'])
        self.assertEqual(['b1'], _owners(after))
        self.assertTrue(_has(result.deleted, 'A', 'spfa'))
        self.assertEqual([_instance('a1', provider='a.example')],
                         result.removed_instances)

    def test_spf_record_deleted_when_no_rule_is_left(self):
        zone = _apply([], SPF_A, provider='a.example', unique_id='a1')
        result = v2.remove_template(zone, 'a.example', 'svc', '')
        self.assertTrue(_has(result.deleted, 'TXT', '@'))
        self.assertEqual([], result.final)

    def test_spf_record_keeps_pre_existing_terms(self):
        zone = [{'type': 'TXT', 'name': '@', 'data': 'v=spf1 mx -all', 'ttl': 900}]
        zone = _apply(zone, SPF_A, provider='a.example', unique_id='a1')
        result = v2.remove_template(zone, 'a.example', 'svc', '')
        record = _find(result.final, 'TXT', '@')
        self.assertEqual('v=spf1 mx -all', record['data'])
        self.assertEqual(900, record['ttl'])

    def test_group_ids_remove_only_these_groups_and_ungrouped(self):
        zone = _apply([], GROUPED, provider='g.example', unique_id='g')
        result = v2.remove_template(zone, 'g.example', 'svc', '',
                                    group_ids=['g1'])
        self.assertTrue(_has(result.deleted, 'A', 'g1'))
        self.assertTrue(_has(result.deleted, 'TXT', '@'))
        self.assertTrue(_has(result.final, 'A', 'g2'))
        self.assertEqual([], result.removed_instances,
                         'the instance is still applied (group g2)')

    def test_empty_group_id_means_all(self):
        zone = _apply([], GROUPED, provider='g.example', unique_id='g')
        result = v2.remove_template(zone, 'g.example', 'svc', '', group_ids=[''])
        self.assertEqual(3, len(result.deleted))

    def test_instance_id_selects_one_instance(self):
        # TXT records (txtConflictMatchingMode None): the second instance
        # does not replace the first one
        def txt(value):
            return [{'type': 'TXT', 'host': 'www', 'data': value, 'ttl': 300}]
        zone = _apply([], txt('one'), provider='web.example', unique_id='w1',
                      multi_instance=True)
        zone = _apply(zone, txt('two'), provider='web.example', unique_id='w2',
                      multi_instance=True)
        result = v2.remove_template(zone, 'web.example', 'svc', '',
                                    instance_id='w2')
        self.assertTrue(_has(result.deleted, 'TXT', 'www', 'two'))
        self.assertTrue(_has(result.final, 'TXT', 'www', 'one'))
        self.assertEqual([_instance('w2', provider='web.example')],
                         result.removed_instances)

    def test_remove_template_instance(self):
        result = v2.remove_template_instance(self.zone, 'w1')
        self.assertEqual(1, len(result.deleted))
        self.assertTrue(_has(result.deleted, 'A', 'www'))
        self.assertEqual([_instance('w1', provider='web.example')],
                         result.removed_instances)

    def test_remove_template_instance_requires_id(self):
        with self.assertRaises(ValueError):
            v2.remove_template_instance(self.zone, None)

    def test_client_ids_are_kept(self):
        zone = _with_ids(self.zone)
        result = v2.remove_template_instance(zone, 'w1')
        self.assertEqual(1, len(result.deleted))
        www = [r for r in zone if r['name'] == 'www'][0]
        self.assertEqual(www['id'], result.deleted[0]['id'])
        self.assertTrue(all('id' in r for r in result.final))

    def test_legacy_dc_is_read(self):
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.2', 'ttl': 300,
                 '_dc': {'id': 'w1', 'providerId': 'web.example',
                         'serviceId': 'svc', 'host': '', 'essential': 'Always'}}]
        result = v2.remove_template(zone, 'web.example', 'svc', '')
        self.assertEqual(1, len(result.deleted))
        self.assertEqual([], result.final)

    def test_domain_connect_method(self):
        dc = v2.DomainConnect(template={'providerId': 'g.example', 'serviceId': 'svc',
                                        'records': GROUPED})
        zone = _apply([], GROUPED, provider='g.example', unique_id='g')
        result = dc.remove_template(zone, DOMAIN, '', group_ids=['g2'])
        self.assertTrue(_has(result.deleted, 'A', 'g2'))
        self.assertTrue(_has(result.final, 'A', 'g1'))
        with self.assertRaises(InvalidGroupId):
            dc.remove_template(zone, DOMAIN, '', group_ids=['nope'])
        result = dc.remove_template(zone, DOMAIN, '')
        self.assertEqual(3, len(result.deleted))

    def test_domain_connect_method_checks_domain(self):
        dc = v2.DomainConnect(template={'providerId': 'g.example', 'serviceId': 'svc',
                                        'records': GROUPED})
        with self.assertRaises(InvalidData):
            dc.remove_template([], 'not a domain', '')


class EditRecordsRemoveTests(unittest.TestCase):
    """#143: remove records by hand, with the ownership cascade."""

    def setUp(self):
        self.zone = _with_ids(_apply([], MAIL))
        self.zone = _apply(self.zone, WEB, provider='web.example', unique_id='w1')
        self.mx = _find(self.zone, 'MX', '@')
        self.txt = _find(self.zone, 'TXT', '@')

    def test_cascade_drops_the_instance(self):
        before = copy.deepcopy(self.zone)
        result = v2.edit_records(self.zone, remove=[self.mx['id']])
        self.assertEqual(before, self.zone, 'input must not be modified')
        for rtype, name in (('MX', '@'), ('A', 'mail'), ('TXT', '@')):
            self.assertTrue(_has(result.deleted, rtype, name), (rtype, name))
        self.assertTrue(_has(result.final, 'A', 'www'))
        self.assertEqual([_instance('u1')], result.removed_instances)

    def test_no_cascade(self):
        result = v2.edit_records(self.zone, remove=[self.mx['id']], cascade=False)
        self.assertEqual(1, len(result.deleted))
        self.assertEqual(self.mx['id'], result.deleted[0]['id'])
        self.assertEqual(['u1'], _owners(_find(result.final, 'A', 'mail')))
        self.assertEqual([], result.removed_instances)

    def test_non_essential_record_does_not_cascade(self):
        result = v2.edit_records(self.zone, remove=[self.txt['id']])
        self.assertEqual(1, len(result.deleted))
        self.assertTrue(_has(result.final, 'MX', '@'))
        self.assertEqual([], result.removed_instances)

    def test_last_record_of_instance_removed_without_cascade(self):
        result = v2.edit_records(self.zone, remove=[
            r['id'] for r in self.zone if r.get('_dc2') and
            _owners(r) == ['u1']], cascade=False)
        self.assertEqual(3, len(result.deleted))
        self.assertEqual([_instance('u1')], result.removed_instances)

    def test_remove_by_record_content(self):
        www = {'type': 'A', 'name': 'WWW', 'data': '192.0.2.2'}
        result = v2.edit_records(self.zone, remove=[www])
        self.assertEqual(1, len(result.deleted))
        self.assertEqual('www', result.deleted[0]['name'])
        self.assertEqual([_instance('w1', provider='web.example')],
                         result.removed_instances)

    def test_remove_by_record_with_id(self):
        result = v2.edit_records(self.zone, remove=[{'id': self.txt['id']}])
        self.assertEqual([self.txt], result.deleted)

    def test_remove_unknown_record(self):
        with self.assertRaises(InvalidData):
            v2.edit_records(self.zone, remove=['nope'])
        with self.assertRaises(InvalidData):
            v2.edit_records(self.zone, remove=[
                {'type': 'A', 'name': 'www', 'data': '192.0.2.200'}])
        with self.assertRaises(InvalidData):
            v2.edit_records(self.zone, remove=[self.mx['id'], self.mx['id']])

    def test_shared_record_cascades_all_essential_owners(self):
        zone = _apply(self.zone, MAIL_A, provider='other.example', unique_id='o1')
        zone = _apply(zone, [{'type': 'A', 'host': 'x', 'pointsTo': '192.0.2.5',
                              'ttl': 300}] + MAIL_A,
                      provider='third.example', unique_id='t1')
        mail = _find(zone, 'A', 'mail')
        self.assertEqual(['u1', 'o1', 't1'], _owners(mail))
        result = v2.edit_records(zone, remove=[mail['id']])
        self.assertTrue(_has(result.deleted, 'A', 'x'))
        self.assertTrue(_has(result.deleted, 'MX', '@'))
        self.assertEqual(sorted(['u1', 'o1', 't1']),
                         sorted(i['id'] for i in result.removed_instances))

    def test_cascade_recomputes_spf(self):
        zone = _apply([], SPF_A, provider='a.example', unique_id='a1')
        zone = _apply(zone, SPF_B, provider='b.example', unique_id='b1')
        result = v2.edit_records(zone, remove=[
            {'type': 'A', 'name': 'spfa', 'data': '192.0.2.21'}])
        self.assertEqual(1, len(result.deleted))
        self.assertEqual(1, len(result.changed))
        self.assertEqual('v=spf1 include:b.example ~all',
                         result.changed[0][1]['data'])
        self.assertEqual([_instance('a1', provider='a.example')],
                         result.removed_instances)

    def test_removing_spf_record_does_not_cascade(self):
        zone = _apply([], SPF_A, provider='a.example', unique_id='a1')
        spf = _find(zone, 'TXT', '@')
        result = v2.edit_records(zone, remove=[spf])
        self.assertEqual(1, len(result.deleted))
        self.assertEqual(['a1'], _owners(_find(result.final, 'A', 'spfa')))
        self.assertEqual([], result.removed_instances)


class EditRecordsAddTests(unittest.TestCase):
    """#143: add records by hand, with conflicts and the ownership cascade."""

    def setUp(self):
        self.zone = _apply([], MAIL)
        self.zone = _apply(self.zone, WEB, provider='web.example', unique_id='w1')

    def test_add_unrelated_record(self):
        record = {'type': 'A', 'name': 'new', 'data': '192.0.2.50', 'ttl': 60}
        result = v2.edit_records(self.zone, add=[record])
        self.assertEqual([record], result.created)
        self.assertEqual([], result.deleted)
        self.assertEqual(len(self.zone) + 1, len(result.final))

    def test_add_cname_deletes_records_and_cascades(self):
        result = v2.edit_records(self.zone, add=[
            {'type': 'CNAME', 'name': 'mail', 'data': 'host.example.net', 'ttl': 60}])
        self.assertTrue(_has(result.created, 'CNAME', 'mail'))
        for rtype, name in (('MX', '@'), ('A', 'mail'), ('TXT', '@')):
            self.assertTrue(_has(result.deleted, rtype, name), (rtype, name))
        self.assertEqual([_instance('u1')], result.removed_instances)

    def test_add_cname_conflict_without_cascade(self):
        result = v2.edit_records(self.zone, cascade=False, add=[
            {'type': 'CNAME', 'name': 'mail', 'data': 'host.example.net', 'ttl': 60}])
        self.assertEqual(1, len(result.deleted))
        self.assertTrue(_has(result.final, 'MX', '@'))

    def test_add_record_deletes_existing_cname(self):
        zone = _apply([], [{'type': 'CNAME', 'host': 'www', 'pointsTo': 'a.example.net',
                            'ttl': 300}], provider='web.example', unique_id='w1')
        result = v2.edit_records(zone, add=[
            {'type': 'TXT', 'name': 'www', 'data': 'hello', 'ttl': 300}])
        self.assertTrue(_has(result.deleted, 'CNAME', 'www'))
        self.assertEqual([_instance('w1', provider='web.example')],
                         result.removed_instances)

    def test_dns_conflicts_keep_other_records(self):
        result = v2.edit_records(self.zone, add=[
            {'type': 'A', 'name': 'www', 'data': '192.0.2.60', 'ttl': 300},
            {'type': 'MX', 'name': '@', 'data': 'mx2.example.net', 'priority': 20,
             'ttl': 3600}])
        self.assertEqual(2, len(result.created))
        self.assertEqual([], result.deleted)

    def test_template_conflicts(self):
        result = v2.edit_records(self.zone, conflicts='template', add=[
            {'type': 'A', 'name': 'www', 'data': '192.0.2.60', 'ttl': 300}])
        self.assertEqual(1, len(result.changed))
        before, after = result.changed[0]
        self.assertEqual('192.0.2.2', before['data'])
        self.assertEqual('192.0.2.60', after['data'])
        self.assertNotIn('_dc2', after)
        self.assertEqual([_instance('w1', provider='web.example')],
                         result.removed_instances)

    def test_template_conflicts_mx(self):
        result = v2.edit_records(self.zone, conflicts='template', add=[
            {'type': 'MX', 'name': '@', 'data': 'mx2.example.net', 'priority': 20,
             'ttl': 3600}])
        self.assertTrue(_has(result.deleted, 'A', 'mail'))
        self.assertEqual([_instance('u1')], result.removed_instances)

    def test_no_conflicts(self):
        result = v2.edit_records(self.zone, conflicts='none', add=[
            {'type': 'CNAME', 'name': 'mail', 'data': 'host.example.net', 'ttl': 60}])
        self.assertEqual([], result.deleted)
        self.assertEqual(1, len(result.created))

    def test_invalid_conflicts_mode(self):
        with self.assertRaises(ValueError):
            v2.edit_records(self.zone, conflicts='bogus')

    def test_add_identical_unowned_record_is_a_no_op(self):
        zone = self.zone + [{'type': 'A', 'name': 'other', 'data': '192.0.2.99',
                             'ttl': 60}]
        for conflicts in ('dns', 'template', 'none'):
            result = v2.edit_records(zone, conflicts=conflicts, add=[
                {'type': 'A', 'name': 'OTHER', 'data': '192.0.2.99', 'ttl': 300}])
            self.assertEqual(([], [], []),
                             (result.created, result.deleted, result.changed),
                             conflicts)

    def test_add_identical_owned_record_marks_it_pre_existing(self):
        # review of #144: a record added by hand that a template already
        # owns gets the preExisting sentinel, so that it is not deleted with
        # the last template owning it
        for conflicts in ('dns', 'template', 'none'):
            result = v2.edit_records(self.zone, conflicts=conflicts, add=[
                {'type': 'A', 'name': 'WWW', 'data': '192.0.2.2', 'ttl': 60}])
            self.assertEqual(([], []), (result.created, result.deleted), conflicts)
            self.assertEqual(1, len(result.changed), conflicts)
            before, after = result.changed[0]
            self.assertEqual(['w1'], _owners(before))
            self.assertEqual([None, 'w1'], _owners(after))
            self.assertEqual({'preExisting': True}, after['_dc2'][0])
            self.assertEqual(300, after['ttl'], 'the existing record is kept')
            self.assertEqual([], result.removed_instances)

            removed = v2.remove_template(result.final, 'web.example', 'svc', '')
            self.assertEqual([], removed.deleted)
            record = _find(removed.final, 'A', 'www')
            self.assertNotIn('_dc2', record)

    def test_add_identical_owned_record_already_pre_existing(self):
        zone = [{'type': 'A', 'name': 'www', 'data': '192.0.2.2', 'ttl': 300}]
        zone = _apply(zone, WEB, provider='web.example', unique_id='w1')
        self.assertEqual([None, 'w1'], _owners(_find(zone, 'A', 'www')))
        result = v2.edit_records(zone, add=[
            {'type': 'A', 'name': 'www', 'data': '192.0.2.2', 'ttl': 300}])
        self.assertEqual(([], [], []),
                         (result.created, result.deleted, result.changed))

    def test_add_identical_owned_record_survives_cascade(self):
        # the record conflicting with the CNAME cascades w1; the hand-added
        # copy of the A record at www stays, unowned
        zone = _apply([], WEB + [{'type': 'A', 'host': 'x', 'pointsTo': '192.0.2.7',
                                  'ttl': 300}],
                      provider='web.example', unique_id='w1')
        result = v2.edit_records(zone, add=[
            {'type': 'A', 'name': 'www', 'data': '192.0.2.2', 'ttl': 300},
            {'type': 'CNAME', 'name': 'x', 'data': 'h.example.net', 'ttl': 300}])
        self.assertTrue(_has(result.deleted, 'A', 'x'))
        record = _find(result.final, 'A', 'www')
        self.assertNotIn('_dc2', record)
        self.assertEqual([_instance('w1', provider='web.example')],
                         result.removed_instances)

    def test_add_identical_spf_record_keeps_its_terms(self):
        zone = _apply([], SPF_A, provider='a.example', unique_id='a1')
        zone = _apply(zone, SPF_B, provider='b.example', unique_id='b1')
        spf = _find(zone, 'TXT', '@')
        result = v2.edit_records(zone, add=[
            {'type': 'TXT', 'name': '@', 'data': spf['data'], 'ttl': 6000}])
        self.assertEqual(([], []), (result.created, result.deleted))
        self.assertEqual(1, len(result.changed))
        after = result.changed[0][1]
        self.assertEqual(spf['data'], after['data'])
        self.assertTrue(after['_dc2'][0].get('preExisting'))

        zone = v2.remove_template(result.final, 'a.example', 'svc', '').final
        zone = v2.remove_template(zone, 'b.example', 'svc', '').final
        record = _find(zone, 'TXT', '@')
        self.assertEqual(spf['data'], record['data'],
                         'the record added by hand stays as it was added')
        self.assertNotIn('_dc2', record)

    def test_added_record_joins_rrset_ttl(self):
        result = v2.edit_records(self.zone, add=[
            {'type': 'A', 'name': 'www', 'data': '192.0.2.60', 'ttl': 60}])
        self.assertEqual(300, result.created[0]['ttl'])

    def test_change_record_by_remove_and_add(self):
        zone = _with_ids(self.zone)
        www = _find(zone, 'A', 'www')
        result = v2.edit_records(zone, remove=[www['id']], add=[
            {'type': 'A', 'name': 'www', 'data': '192.0.2.61', 'ttl': 600}])
        self.assertEqual([], result.created)
        self.assertEqual([], result.deleted)
        self.assertEqual(1, len(result.changed))
        before, after = result.changed[0]
        self.assertEqual(www, before)
        self.assertEqual({'type': 'A', 'name': 'www', 'data': '192.0.2.61',
                          'ttl': 600, 'id': www['id']}, after)
        self.assertEqual([_instance('w1', provider='web.example')],
                         result.removed_instances)

    def test_added_records_conflicting_with_each_other(self):
        with self.assertRaises(InvalidData):
            v2.edit_records(self.zone, add=[
                {'type': 'CNAME', 'name': 'x', 'data': 'a.example.net', 'ttl': 60},
                {'type': 'A', 'name': 'x', 'data': '192.0.2.1', 'ttl': 60}])

    def test_invalid_added_records(self):
        for record in ({'type': 'A', 'name': 'x', 'data': '192.0.2.1', 'id': 'r1'},
                       {'type': 'A', 'name': 'x', 'data': '192.0.2.1',
                        '_dc2': [{'id': 'u9'}]},
                       {'type': 'SPFM', 'name': '@', 'data': 'include:x'},
                       {'type': 'A', 'data': '192.0.2.1'},
                       {'type': 'A', 'name': 'bad name', 'data': '192.0.2.1'},
                       'A x 192.0.2.1'):
            with self.assertRaises(InvalidData, msg=record):
                v2.edit_records(self.zone, add=[record])


if __name__ == '__main__':
    unittest.main()
