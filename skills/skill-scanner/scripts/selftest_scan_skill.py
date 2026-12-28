"""Self-tests for the homoglyph check in scan_skill.py.

Run with: python3 selftest_scan_skill.py
"""

import unittest

from scan_skill import check_obfuscation


def homoglyph_findings(content):
    return [
        finding
        for finding in check_obfuscation(content, "SKILL.md")
        if finding["type"] == "Homoglyph Characters"
    ]


class HomoglyphTests(unittest.TestCase):
    def test_cyrillic_lookalike_in_ascii_word_is_flagged(self):
        findings = homoglyph_findings("Run p\u0430ypal now")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["severity"], "high")
        self.assertEqual(findings[0]["location"], "SKILL.md:1")

    def test_greek_lookalike_in_ascii_word_is_flagged(self):
        findings = homoglyph_findings("Use g\u03bfogle instead")
        self.assertEqual(len(findings), 1)

    def test_pure_cyrillic_word_is_not_flagged(self):
        # Every letter is a homoglyph, but there is no ASCII letter to
        # impersonate, so this is not flagged.
        findings = homoglyph_findings("\u0440\u0430\u0443\u0440\u0430")
        self.assertEqual(findings, [])

    def test_pure_greek_and_accented_words_are_not_flagged(self):
        findings = homoglyph_findings("\u03b1\u03bb\u03c6\u03b1 caf\u00e9 r\u00e9sum\u00e9")
        self.assertEqual(findings, [])

    def test_one_finding_per_line(self):
        findings = homoglyph_findings("p\u0430ypal and g\u03bfogle\nplain text\nsc\u043epe")
        self.assertEqual(len(findings), 2)
        self.assertEqual(findings[0]["location"], "SKILL.md:1")
        self.assertEqual(findings[1]["location"], "SKILL.md:3")


if __name__ == "__main__":
    unittest.main()
