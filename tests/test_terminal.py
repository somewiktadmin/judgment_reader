import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import reader
import terminal

GOOD = {
    "nucleus": "EXAMPLE Corp shares down about 20 percent.",
    "identity": "Jane Smith+0000-0002-1825-0097",
    "input": "two quarters of public filings",
    "method": "reading of the filings",
    "scaling": "inapplicable",
    "transmit": "public",
    "output": "Margins fell.",
    "engagement": "days",
    "substrate": "person",
    "links": ["references https://example.org/judgmentprotocol#2026-11-01T12:00Z"],
}


def fixed(_prec="minute"):
    return "2026-12-02 22:00 UTC"


class Terminal(unittest.TestCase):
    def tmp(self):
        d = tempfile.mkdtemp()
        return os.path.join(d, "struck.jsonl")

    def test_acceptance_reader_agrees_on_hash(self):
        # The terminal's entry is conforming to the reader, and the hash the
        # terminal shows equals the hash the reader computes from the markers.
        out = os.path.join(tempfile.mkdtemp(), "entry.txt")
        res = terminal.produce(GOOD, self.tmp(), "https://example.org/judgmentprotocol",
                               "minute", out, False, assume_yes=True, now_fn=fixed)
        self.assertIsNotNone(res)
        inner, wrapped, digest, v = res
        entries, warn = reader.extract(open(out).read())
        self.assertEqual((len(entries), warn), (1, []))
        rv = reader.validate(entries[0]["raw"])
        self.assertTrue(rv["conforming"], rv["errors"])
        self.assertEqual(reader.entry_hash(entries[0]["raw"]), digest)

    def test_wrong_entry_cannot_be_produced(self):
        bad = dict(GOOD)
        del bad["nucleus"]                       # floor violation
        res = terminal.produce(bad, self.tmp(), None, "minute", None, False,
                               assume_yes=True, now_fn=fixed)
        self.assertIsNone(res)

    def test_empty_facet_needs_a_reason(self):
        bad = dict(GOOD)
        bad["scaling"] = ""                       # empty facet, no reason
        self.assertIsNone(terminal.produce(bad, self.tmp(), None, "minute", None,
                                           False, assume_yes=True, now_fn=fixed))
        ok = dict(GOOD)
        ok["scaling"] = "inapplicable"
        self.assertIsNotNone(terminal.produce(ok, self.tmp(), None, "minute", None,
                                              False, assume_yes=True, now_fn=fixed))

    def test_seq_increments_within_same_minute(self):
        rec = self.tmp()
        terminal.produce(GOOD, rec, None, "minute", None, False, assume_yes=True, now_fn=fixed)
        res = terminal.produce(GOOD, rec, None, "minute", None, False, assume_yes=True, now_fn=fixed)
        inner = res[0]
        self.assertIn("seq: 2", inner)
        self.assertEqual(res[3]["fragment"], "2026-12-02T22:00Z-2")

    def test_optional_fields_omitted_when_absent(self):
        minimal = {k: GOOD[k] for k in ("nucleus", "identity", "input", "method",
                                        "scaling", "transmit", "output")}
        res = terminal.produce(minimal, self.tmp(), None, "minute", None, False,
                               assume_yes=True, now_fn=fixed)
        inner = res[0]
        self.assertNotIn("engagement:", inner)
        self.assertNotIn("substrate:", inner)
        self.assertNotIn("links:", inner)
        self.assertTrue(res[3]["conforming"])



class Addresses(unittest.TestCase):
    def test_links_lose_tracking_tags_and_keep_the_entry_fragment(self):
        fields = {"links": ["references https://example.org/judgmentprotocol?fbclid=abc#2026-11-01T12:00Z",
                            "endorses https://example.org/jp#2026-11-02T08:00Z"]}
        out = terminal.clean_links(fields)
        self.assertEqual(out["links"], ["references https://example.org/judgmentprotocol#2026-11-01T12:00Z",
                                        "endorses https://example.org/jp#2026-11-02T08:00Z"])

    def test_page_address_that_cannot_work_stops_the_terminal(self):
        code = terminal.main(["--page-url", "https://wordpress.com/reader/feeds/1/posts/2", "--field", "nucleus=x"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
