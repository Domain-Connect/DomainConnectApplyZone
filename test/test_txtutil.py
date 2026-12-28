# coding=utf-8
"""
Unit tests for parse_txt_data: TXT data in presentation format (draft-05
Section 6.2, issue #133, decisions Q2.1 to Q2.7).

Quoted form (the value starts with '"', white space before it ignored): one or
more quoted character-strings separated by white space, joined. Unquoted form:
the whole value is one character-string, white space kept. Escapes (\\X and
\\DDD) are decoded in both forms; \\DDD octets are decoded as UTF-8.
"""
import unittest

from domainconnectzone import InvalidData
from domainconnectzone.txtutil import parse_txt_data


class TestParseTxtData(unittest.TestCase):

    def check(self, value, expected):
        with self.subTest(value=value):
            self.assertEqual(parse_txt_data(value), expected)

    def test_unquoted(self):
        self.check('hello', 'hello')
        self.check('Hello World', 'Hello World')
        self.check('v=spf1 include:a.example ~all', 'v=spf1 include:a.example ~all')
        self.check('@', '@')
        self.check('', '')
        self.check('  lead and trail  ', '  lead and trail  ')
        self.check('100%', '100%')

    def test_unquoted_escapes(self):
        self.check('a\\059b', 'a;b')
        self.check('a\\"b', 'a"b')
        self.check('a\\\\b', 'a\\b')
        self.check('a\;b', 'a;b')

    def test_unquoted_bare_quote_literal(self):
        # Q2.2 (a): a bare '"' inside the unquoted form is a literal character
        self.check('p=AB" "CD', 'p=AB" "CD')
        self.check('a"b', 'a"b')
        self.check('abc"', 'abc"')

    def test_quoted_single(self):
        self.check('"Hello World"', 'Hello World')
        self.check('""', '')
        self.check('"@"', '@')

    def test_quoted_several(self):
        self.check('"abc" "def"', 'abcdef')
        self.check('"abc"\t"def"', 'abcdef')
        self.check('"a"  ""  "b"', 'ab')

    def test_quoted_white_space_outside_ignored(self):
        self.check('  "abc"  ', 'abc')
        self.check(' "a" "b" ', 'ab')

    def test_quoted_escapes(self):
        self.check('"say \\"hi\\""', 'say "hi"')
        self.check('"a\\\\b"', 'a\\b')
        self.check('"a\\059b"', 'a;b')
        self.check('"\\065\\066"', 'AB')
        self.check('"a b\\ c"', 'a b c')

    def test_utf8(self):
        self.check('"\\195\\164"', 'ä')
        self.check('"ä"', 'ä')
        self.check('ä x', 'ä x')

    def test_long_value_not_split(self):
        # Q4 (a): no splitting, no length check
        self.check('"' + 'a' * 300 + '"', 'a' * 300)
        self.check('b' * 300, 'b' * 300)

    def test_malformed(self):
        for value in ['"abc', '"abc" "def', '"a"b', '"a" b', '"a"  b "c"',
                      '"a\\256"', '"a\\"', 'a\\', '"a\\12"', 'a\\1',
                      '"\\195"', '\\255', '"a"""']:
            with self.subTest(value=value):
                with self.assertRaises(InvalidData):
                    parse_txt_data(value)

    def test_not_a_string(self):
        with self.assertRaises(InvalidData):
            parse_txt_data(5)


if __name__ == '__main__':
    unittest.main()
