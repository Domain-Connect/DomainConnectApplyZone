# coding=utf-8
"""
Unit tests for the SPF term parser and term-level merge helpers (issue #78,
draft-05 Section 6.2, RFC 7208 Section 5 / Section 7).

Syntax check is the "lighter" one (decision Q2 in #78): known mechanism or
modifier name, non-empty argument where one is required, valid macro syntax.
IP addresses, CIDR lengths and domain-end are not checked.
"""
import unittest

from domainconnectzone import InvalidData
from domainconnectzone.spfutil import (
    is_spf_record, parse_spf_term, spf_term_key, parse_spf_rules,
    parse_spf_record, merge_spf_terms, build_spf_record, process_spfm_record)


class TestIsSpfRecord(unittest.TestCase):

    def test_recognised(self):
        for data in ['v=spf1', 'v=spf1 mx -all', 'V=SPF1 mx', 'V=spf1', 'v=SPF1 -all']:
            with self.subTest(data=data):
                self.assertTrue(is_spf_record(data))

    def test_not_recognised(self):
        for data in ['', 'v=spf10 mx', 'v=spf1mx', ' v=spf1 mx', 'v=spf2 mx',
                     'spf1 mx', 'v=DMARC1; p=none', 'xv=spf1 mx']:
            with self.subTest(data=data):
                self.assertFalse(is_spf_record(data))


class TestParseSpfTerm(unittest.TestCase):

    VALID = [
        'all', '-all', '~all', '?all', '+all',
        'include:_spf.example.net', '-include:a.example', 'Include:A.Example',
        'a', 'a:mail.example', 'a/24', 'a:mail.example/24//64', 'a//64',
        'mx', 'mx:example.net', 'mx/30', '~mx',
        'ptr', 'ptr:example.net',
        'ip4:192.0.2.1', 'ip4:192.0.2.0/24', 'ip6:2001:db8::/32', 'IP4:192.0.2.1',
        # lighter check: no IP / CIDR validation
        'ip4:999.1.1.1', 'a/99',
        'exists:%{i}._spf.example', 'exists:%{ir}.%{v}._spf.%{d}',
        'exists:%{d2r.}.example', 'exists:%{l-}.example', 'exists:%{S}.example',
        'exists:%{i/}.example', 'exists:%{ir.-+,/_=}.example',
        'include:%{d}', 'include:a%%b.example', 'include:a%_b.example',
        'include:a%-b.example',
        'redirect=_spf.example.net', 'REDIRECT=_spf.example.net',
        'exp=explain.example', 'exp=explain.%{d}', 'exp=%{c}.%{r}.%{t}.example',
        'foo=bar', 'x-custom.mod_1=value.example', 'foo=%{d}',
    ]

    INVALID = [
        '', 'garbage!!', 'foo', 'include', 'include:', 'exists', 'exists:',
        'ip4', 'ip4:', 'ip6:', 'a:', 'mx:', 'ptr:', 'a/', 'all:x.example',
        'all/24', 'ptr/24', 'include/24', 'redirect=', 'exp=', 'foo=',
        '+redirect=a.example', '-foo=bar', '1foo=bar', 'fo!o=bar', '=bar',
        'exists:%{x}.example', 'exists:%{i.example', 'exists:%i.example',
        'exists:%', 'exists:a%', 'exists:%{}', 'exists:%{i/x}.example',
        # c, r, t only in exp= (RFC 7208 Section 7.2)
        'exists:%{c}.example', 'include:%{r}.example', 'a:%{t}.example',
        'v=spf1', 'V=SPF1', 'v=spf2', 'v=x',
        'include:a\x7f.example', 'include:aü.example',
        '--all', '+-mx',
    ]

    def test_valid_terms(self):
        for term in self.VALID:
            with self.subTest(term=term):
                parse_spf_term(term)

    def test_invalid_terms(self):
        for term in self.INVALID:
            with self.subTest(term=term):
                with self.assertRaises(InvalidData):
                    parse_spf_term(term)

    def test_parts_mechanism(self):
        t = parse_spf_term('-Include:A.example')
        self.assertEqual(t.qualifier, '-')
        self.assertEqual(t.name, 'include')
        self.assertEqual(t.sep, ':')
        self.assertEqual(t.value, 'A.example')

    def test_parts_mechanism_no_argument(self):
        t = parse_spf_term('mx')
        self.assertEqual((t.qualifier, t.name, t.sep, t.value), ('', 'mx', '', ''))

    def test_parts_cidr(self):
        t = parse_spf_term('a/24')
        self.assertEqual((t.qualifier, t.name, t.sep, t.value), ('', 'a', '/', '24'))

    def test_parts_modifier(self):
        t = parse_spf_term('Exp=explain.example')
        self.assertEqual((t.qualifier, t.name, t.sep, t.value), ('', 'exp', '=', 'explain.example'))


class TestSpfTermKey(unittest.TestCase):

    def assertSame(self, a, b):
        self.assertEqual(spf_term_key(a), spf_term_key(b), (a, b))

    def assertDifferent(self, a, b):
        self.assertNotEqual(spf_term_key(a), spf_term_key(b), (a, b))

    def test_name_case_insensitive(self):
        self.assertSame('Include:a.example', 'include:a.example')
        self.assertSame('MX', 'mx')
        self.assertSame('REDIRECT=a.example', 'redirect=a.example')

    def test_plus_equals_no_qualifier(self):
        self.assertSame('+include:a.example', 'include:a.example')
        self.assertSame('+all', 'all')

    def test_other_qualifier_differs(self):
        self.assertDifferent('-include:a.example', 'include:a.example')
        self.assertDifferent('~all', '-all')

    def test_domain_case_insensitive(self):
        self.assertSame('include:A.Example', 'include:a.example')
        self.assertSame('exp=Explain.Example', 'exp=explain.example')
        self.assertSame('ip6:2001:DB8::1', 'ip6:2001:db8::1')

    def test_macro_letter_case_sensitive(self):
        self.assertDifferent('exists:%{I}.example', 'exists:%{i}.example')
        self.assertSame('exists:%{i}.Example', 'exists:%{i}.example')

    def test_not_a_substring_match(self):
        self.assertDifferent('include:a.example', 'include:a.example.net')

    def test_unknown_modifier_value_as_written(self):
        self.assertSame('Foo=bar', 'foo=bar')
        self.assertDifferent('foo=Bar', 'foo=bar')


class TestParseSpfRules(unittest.TestCase):

    def test_single(self):
        self.assertEqual(parse_spf_rules('include:a.example'), ['include:a.example'])

    def test_multiple_whitespace(self):
        self.assertEqual(parse_spf_rules('  include:a.example   ip4:192.0.2.1 exp=e.example '),
                         ['include:a.example', 'ip4:192.0.2.1', 'exp=e.example'])

    def test_macro(self):
        self.assertEqual(parse_spf_rules('exists:%{i}._spf.example'),
                         ['exists:%{i}._spf.example'])

    def test_unknown_modifier_accepted(self):
        self.assertEqual(parse_spf_rules('foo=bar.example'), ['foo=bar.example'])

    def test_rejected(self):
        for rules in ['v=spf1 include:a.example', 'include:a.example -all', 'all', '?all',
                      'redirect=_spf.example', 'include:a.example garbage!!', 'include:',
                      'exists:%{x}.example', 'V=SPF1', '', '   ']:
            with self.subTest(rules=rules):
                with self.assertRaises(InvalidData):
                    parse_spf_rules(rules)


class TestParseSpfRecord(unittest.TestCase):

    def test_terms(self):
        self.assertEqual(parse_spf_record('v=spf1 include:a.example mx -all'),
                         ['include:a.example', 'mx', '-all'])

    def test_uppercase_version_and_spaces(self):
        self.assertEqual(parse_spf_record('V=SPF1  mx   -all'), ['mx', '-all'])

    def test_bare_version(self):
        self.assertEqual(parse_spf_record('v=spf1'), [])

    def test_redirect_parses(self):
        # Syntax only; mergeability is decided by merge_spf_terms.
        self.assertEqual(parse_spf_record('v=spf1 redirect=_spf.example'),
                         ['redirect=_spf.example'])

    def test_invalid_term(self):
        with self.assertRaises(InvalidData):
            parse_spf_record('v=spf1 garbage!! -all')

    def test_not_spf(self):
        with self.assertRaises(InvalidData):
            parse_spf_record('hello world')


class TestMergeSpfTerms(unittest.TestCase):

    def test_prepend_new(self):
        self.assertEqual(merge_spf_terms(['mx', '-all'], ['include:a.example']),
                         ['include:a.example', 'mx', '-all'])

    def test_already_present_unchanged(self):
        existing = ['include:a.example', '-all']
        self.assertEqual(merge_spf_terms(existing, ['include:a.example']), existing)

    def test_normalised_duplicate_unchanged(self):
        existing = ['+Include:A.Example', '-all']
        self.assertEqual(merge_spf_terms(existing, ['include:a.example']), existing)

    def test_only_missing_terms_added(self):
        self.assertEqual(
            merge_spf_terms(['include:a.example', '-all'],
                            ['include:a.example', 'include:b.example']),
            ['include:b.example', 'include:a.example', '-all'])

    def test_new_terms_deduplicated(self):
        self.assertEqual(
            merge_spf_terms([], ['include:a.example', 'Include:A.example', 'mx']),
            ['include:a.example', 'mx'])

    def test_substring_is_not_present(self):
        self.assertEqual(
            merge_spf_terms(['include:a.example.net', '-all'], ['include:a.example']),
            ['include:a.example', 'include:a.example.net', '-all'])

    def test_other_qualifier_same_rule(self):
        # Q14: same rule, the least restrictive qualifier (here the existing pass) stays.
        existing = ['include:a.example', '-all']
        self.assertEqual(merge_spf_terms(existing, ['-include:a.example']), existing)

    def test_no_all_mergeable(self):
        self.assertEqual(merge_spf_terms(['mx'], ['include:a.example']),
                         ['include:a.example', 'mx'])

    def test_all_not_last_mergeable(self):
        self.assertEqual(merge_spf_terms(['a', '-all', 'mx'], ['include:x.example']),
                         ['include:x.example', 'a', '-all', 'mx'])

    def test_existing_order_and_text_kept(self):
        self.assertEqual(merge_spf_terms(['MX', '+a', '~ALL'], ['ptr']),
                         ['ptr', 'MX', '+a', '~ALL'])

    def test_existing_redirect_unmergeable(self):
        with self.assertRaises(InvalidData):
            merge_spf_terms(['redirect=_spf.example'], ['include:a.example'])

    def test_existing_two_exp_unmergeable(self):
        with self.assertRaises(InvalidData):
            merge_spf_terms(['mx', 'exp=a.example', 'exp=b.example', '-all'], ['ptr'])

    def test_exp_added(self):
        self.assertEqual(merge_spf_terms(['mx', '-all'], ['exp=e.example']),
                         ['exp=e.example', 'mx', '-all'])

    def test_same_exp_deduplicated(self):
        existing = ['mx', 'exp=e.example', '-all']
        self.assertEqual(merge_spf_terms(existing, ['exp=E.example']), existing)

    def test_different_exp_raises(self):
        with self.assertRaises(InvalidData):
            merge_spf_terms(['mx', 'exp=a.example', '-all'], ['exp=b.example'])

    def test_two_different_exp_in_new_terms_raises(self):
        with self.assertRaises(InvalidData):
            merge_spf_terms([], ['exp=a.example', 'exp=b.example'])

    def test_deterministic(self):
        a = merge_spf_terms(['mx', '-all'], ['include:a.example', 'include:b.example'])
        b = merge_spf_terms(['mx', '-all'], ['include:a.example', 'include:b.example'])
        self.assertEqual(a, b)

    def test_inputs_not_mutated(self):
        existing = ['mx', '-all']
        new = ['include:a.example']
        merge_spf_terms(existing, new)
        self.assertEqual(existing, ['mx', '-all'])
        self.assertEqual(new, ['include:a.example'])


class TestMergeSpfTermsLegacy(unittest.TestCase):
    """merge_spf_terms(..., strict=False): legacy mode (decision Q11 in #78)."""

    def test_unparsable_terms_exact(self):
        self.assertEqual(merge_spf_terms(['foo', '-all'], ['foo', 'bar'], strict=False),
                         ['bar', 'foo', '-all'])

    def test_unparsable_terms_case_sensitive(self):
        self.assertEqual(merge_spf_terms(['Foo', '-all'], ['foo'], strict=False),
                         ['foo', 'Foo', '-all'])

    def test_parsable_terms_normalised(self):
        existing = ['+Include:A.Example', '-all']
        self.assertEqual(merge_spf_terms(existing, ['include:a.example'], strict=False), existing)

    def test_substring_is_not_present(self):
        self.assertEqual(
            merge_spf_terms(['include:a.example.net', '-all'], ['include:a.example'], strict=False),
            ['include:a.example', 'include:a.example.net', '-all'])

    def test_new_terms_deduplicated(self):
        self.assertEqual(merge_spf_terms([], ['foo', 'foo', 'bar'], strict=False), ['foo', 'bar'])

    def test_redirect_does_not_raise(self):
        self.assertEqual(
            merge_spf_terms(['redirect=_spf.example'], ['include:a.example'], strict=False),
            ['include:a.example', 'redirect=_spf.example'])

    def test_exp_does_not_raise(self):
        self.assertEqual(
            merge_spf_terms(['exp=a.example', 'exp=b.example'], ['exp=c.example'], strict=False),
            ['exp=c.example', 'exp=a.example', 'exp=b.example'])

    def test_all_and_version_terms_not_rejected(self):
        self.assertEqual(merge_spf_terms(['mx'], ['v=spf1', '-all'], strict=False),
                         ['v=spf1', '-all', 'mx'])


class TestMergeSpfTermsLeastRestrictive(unittest.TestCase):
    """Same rule with different qualifiers: the least restrictive wins (draft-05 SPFM, Q14 in #78)."""

    def test_new_less_restrictive_replaces_existing_in_place(self):
        self.assertEqual(
            merge_spf_terms(['-include:x.example', 'mx', '-all'], ['~include:x.example']),
            ['~include:x.example', 'mx', '-all'])

    def test_existing_keeps_position(self):
        self.assertEqual(
            merge_spf_terms(['mx', '-include:x.example', '-all'], ['?include:x.example']),
            ['mx', '?include:x.example', '-all'])

    def test_new_more_restrictive_ignored(self):
        existing = ['~include:x.example', '-all']
        self.assertEqual(merge_spf_terms(existing, ['-include:x.example']), existing)

    def test_order_pass_neutral_softfail_fail(self):
        order = ['include:x.example', '?include:x.example', '~include:x.example', '-include:x.example']
        for i, winner in enumerate(order):
            for loser in order[i + 1:]:
                with self.subTest(winner=winner, loser=loser):
                    self.assertEqual(merge_spf_terms([loser], [winner]), [winner])
                    self.assertEqual(merge_spf_terms([winner], [loser]), [winner])

    def test_plus_and_none_tie_earlier_stays(self):
        self.assertEqual(merge_spf_terms(['include:x.example'], ['+include:x.example']),
                         ['include:x.example'])
        self.assertEqual(merge_spf_terms(['+include:x.example'], ['include:x.example']),
                         ['+include:x.example'])

    def test_normalised_comparison(self):
        self.assertEqual(merge_spf_terms(['-Include:X.Example'], ['~include:x.example']),
                         ['~include:x.example'])

    def test_within_new_terms_first_position(self):
        self.assertEqual(
            merge_spf_terms([], ['-include:x.example', 'mx', '~include:x.example']),
            ['~include:x.example', 'mx'])

    def test_different_rules_not_merged(self):
        self.assertEqual(merge_spf_terms(['-include:x.example'], ['~include:y.example']),
                         ['~include:y.example', '-include:x.example'])

    def test_cidr_is_part_of_rule(self):
        self.assertEqual(merge_spf_terms(['-a/24'], ['~a/24', '?a/16']),
                         ['?a/16', '~a/24'])

    def test_existing_duplicates_left_alone(self):
        existing = ['-include:x.example', '~include:x.example', '-all']
        self.assertEqual(merge_spf_terms(existing, ['mx']), ['mx'] + existing)

    def test_existing_duplicates_first_occurrence_replaced(self):
        self.assertEqual(
            merge_spf_terms(['-include:x.example', '~include:x.example'], ['?include:x.example']),
            ['?include:x.example', '~include:x.example'])

    def test_all_excluded(self):
        self.assertEqual(merge_spf_terms(['-all'], ['~all'], strict=False), ['~all', '-all'])

    def test_legacy_same_rule(self):
        self.assertEqual(
            merge_spf_terms(['-include:x.example', 'foo'], ['~include:x.example', 'foo'],
                            strict=False),
            ['~include:x.example', 'foo'])

    def test_legacy_unparsable_exact_only(self):
        self.assertEqual(merge_spf_terms(['-foo'], ['~foo'], strict=False), ['~foo', '-foo'])

    def test_inputs_not_mutated(self):
        existing = ['-include:x.example']
        merge_spf_terms(existing, ['~include:x.example'])
        self.assertEqual(existing, ['-include:x.example'])


class TestBuildSpfRecord(unittest.TestCase):

    def test_build(self):
        self.assertEqual(build_spf_record(['include:a.example', 'mx', '-all']),
                         'v=spf1 include:a.example mx -all')

    def test_build_empty(self):
        self.assertEqual(build_spf_record([]), 'v=spf1')


if __name__ == '__main__':
    unittest.main()


class TestProcessSpfmReplaceRecord(unittest.TestCase):
    """#76 (decision Q1a/Q2a): an SPF record flagged '_replace' (re-apply of
    the instance that wrote it) is the existing record: the rules are merged
    into its data and a new record is always returned, in both modes."""

    def _run(self, strict, rules):
        zone = [{'type': 'TXT', 'name': '@', 'ttl': 300, '_replace': True,
                 'data': 'v=spf1 include:a.example -all'}]
        tr = {'type': 'SPFM', 'host': '@', 'spfRules': rules, 'ttl': 600}
        return process_spfm_record(tr, zone, strict=strict), zone

    def test_same_rules_returns_record(self):
        for strict in (False, True):
            with self.subTest(strict=strict):
                rec, zone = self._run(strict, 'include:a.example')
                self.assertEqual(rec, {'type': 'TXT', 'name': '@', 'ttl': 300,
                                       'data': 'v=spf1 include:a.example -all'})
                self.assertIn('_replace', zone[0])

    def test_new_rules_merged(self):
        for strict in (False, True):
            with self.subTest(strict=strict):
                rec, zone = self._run(strict, 'include:b.example')
                self.assertEqual(rec, {'type': 'TXT', 'name': '@', 'ttl': 300,
                                       'data': 'v=spf1 include:b.example include:a.example -all'})
                self.assertIn('_replace', zone[0])
