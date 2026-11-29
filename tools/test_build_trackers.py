"""Tests for build_trackers.py.

Run from the registry repo: python -m unittest discover -s tools
"""

from __future__ import annotations

import datetime as dt
import json
import unittest

import build_trackers as b

DAY = dt.date(2026, 12, 1)


class SourceTests(unittest.TestCase):
    def test_reads_plain_hosts_and_skips_comments(self) -> None:
        text = "# header\n\ndoubleclick.net\nad.example.org\n"
        self.assertEqual(b.read_source(text), ["doubleclick.net", "ad.example.org"])

    def test_any_line_that_is_not_a_plain_host_fails_the_build(self) -> None:
        for bad in ["Upper.com", "*.wild.com", "0.0.0.0 x.com", "1.2.3.4", "single", "-a.com", "a_b.com"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                b.read_source(f"ok.com\n{bad}\n")

    def test_an_empty_or_repeating_source_fails(self) -> None:
        with self.assertRaises(ValueError):
            b.read_source("# nothing\n")
        with self.assertRaises(ValueError):
            b.read_source("a.com\na.com\n")


class DigestTests(unittest.TestCase):
    def test_the_digest_matches_the_app(self) -> None:
        # The same vector as domain::trackers::the_digest_names_the_domains_in_order
        self.assertEqual(b.digest(["a.com", "b.com"]), "18352c8245cbba65ec25cb456df9b53edec15d7d")
        self.assertNotEqual(b.digest(["a.com", "b.com"]), b.digest(["b.com", "a.com"]))


class BuildTests(unittest.TestCase):
    def test_a_build_is_unsigned_valid_and_credits_its_sources(self) -> None:
        data = b.build(["a.com", "b.com"], DAY)
        self.assertEqual(data["version"], "2026.12.1")
        self.assertEqual(data["signature"], "")
        self.assertEqual(b.check(data), [])
        urls = [source["url"] for source in data["sources"]]
        self.assertIn("https://pgl.yoyo.org/adservers/", urls)
        self.assertIn("https://domainintelligence.uk/", urls)
        self.assertIn("--release 2026.12.1 --commit", b.sign_command(data))
        self.assertIn("--key keyring:publisher", b.sign_command(data))

    def test_a_second_list_on_one_day_gets_a_higher_version(self) -> None:
        self.assertEqual(b.next_version(DAY, None), "2026.12.1")
        self.assertEqual(b.next_version(DAY, "2026.11.28"), "2026.12.1")
        self.assertEqual(b.next_version(DAY, "2026.12.1"), "2026.12.1.1")
        self.assertEqual(b.next_version(DAY, "2026.12.1.1"), "2026.12.1.2")

    def test_check_finds_a_tampered_list(self) -> None:
        data = b.build(["a.com", "b.com"], DAY)
        data["domains"].append("c.com")
        self.assertIn("digest doesn't match the domains", b.check(data))
        data = b.build(["a.com"], DAY)
        data["domains"] = ["*.a.com"]
        self.assertTrue(b.check(data))
        data["domains"] = []
        self.assertTrue(b.check(data))

    def test_the_committed_list_is_valid(self) -> None:
        data = json.loads(b.TRACKERS.read_text("utf-8"))
        self.assertEqual(b.check(data), [])


if __name__ == "__main__":
    unittest.main()
