import hashlib
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import reader  # noqa: E402
import demo  # noqa: E402

GOOD = """struck: 2026-11-20 18:30 UTC
transmitted: 2026-11-20 18:31 UTC
identity: Jane Smith+0000-0002-1825-0097
nucleus: EXAMPLE Corp shares down about 20 percent.
input: filings
method: reading
scaling: inapplicable
transmit: default
output: Margins fell.
engagement: days
substrate: person
links: references https://example.org/judgementprotocol#2026-11-01T12:00Z
data: https://doi.org/10.5281/zenodo.0000000"""


def check(raw, **kw):
    return reader.validate(raw, **kw)


def without(text, name):
    return "\n".join(l for l in text.split("\n") if not l.startswith(name + ":"))


class Markers(unittest.TestCase):
    def test_both_families_case_insensitive(self):
        text = "x #BEIERTENSOR\na: b\n#beiertensorend y #JudgementTensor\nc: d\n#judgmenttensorend"
        entries, _ = reader.extract(text)
        self.assertEqual(len(entries), 2)
        self.assertTrue(all(e["terminated"] for e in entries))

    def test_end_marker_is_not_a_start(self):
        entries, _ = reader.extract("#beierTensor\nstruck: x\n#BeierTensorEnd")
        self.assertEqual(len(entries), 1)

    def test_overlap_marks_first_unterminated(self):
        entries, _ = reader.extract("#beierTensor\na: 1\n#beierTensor\nb: 2\n#BeierTensorEnd")
        self.assertEqual([e["terminated"] for e in entries], [False, True])

    def test_both_marker_names_accepted_silently(self):
        pairs = [("#beierTensor", "#BeierTensorEnd"), ("#JudgmentTensor", "#JudgmentTensorEnd"),
                 ("#judgementTensor", "#JudgementTensorEnd"), ("#beierTensor", "#JudgmentTensorEnd"),
                 ("#JudgmentTensor", "#BeierTensorEnd")]
        for a, b in pairs:
            e, w = reader.extract(a + "\n" + GOOD + "\n" + b)
            self.assertEqual((len(e), w, e[0]["notes"]), (1, [], []))
            v = check(e[0]["raw"], terminated=True, notes_in=e[0]["notes"])
            self.assertTrue(v["conforming"])
            self.assertFalse(any("marker" in x.lower() or "closed with" in x for x in v["notes"]))


class Hashing(unittest.TestCase):
    def test_line_endings_and_edge_whitespace(self):
        a = reader.entry_hash("\n" + GOOD + "\n")
        b = reader.entry_hash("  " + GOOD.replace("\n", "\r\n") + "  \r\n")
        self.assertEqual(a, b)

    def test_marker_family_does_not_change_hash(self):
        a, _ = reader.extract("#beierTensor\n" + GOOD + "\n#BeierTensorEnd")
        b, _ = reader.extract("#judgementTensor\n" + GOOD + "\n#JudgementTensorEnd")
        self.assertEqual(reader.entry_hash(a[0]["raw"]), reader.entry_hash(b[0]["raw"]))

    def test_any_change_changes_hash(self):
        self.assertNotEqual(reader.entry_hash(GOOD), reader.entry_hash(GOOD + "x"))


class Fields(unittest.TestCase):
    def test_good_entry_conforms(self):
        v = check(GOOD)
        self.assertEqual(v["errors"], [])
        self.assertEqual(v["fragment"], "2026-11-20T18:30Z")

    def test_missing_required(self):
        for name in reader.REQUIRED:
            self.assertFalse(check(without(GOOD, name))["conforming"], name)

    def test_did_you_mean(self):
        v = check(without(GOOD, "transmitted") + "\ntransmit ted: 2026-11-20 18:31 UTC")
        v2 = check(without(GOOD, "nucleus") + "\nnucleous: x")
        self.assertTrue(any("did you mean" in e for e in v2["errors"]))

    def test_facet_must_be_present_and_typed_when_empty(self):
        self.assertFalse(check(without(GOOD, "scaling"))["conforming"])
        self.assertFalse(check(GOOD.replace("scaling: inapplicable", "scaling:"))["conforming"])
        self.assertTrue(check(GOOD.replace("output: Margins fell.", "output: withheld"))["conforming"])

    def test_output_may_be_typed_null(self):
        v = check(GOOD.replace("output: Margins fell.", "output: unknown"))
        self.assertTrue(v["facets"]["output"]["typed_null"])

    def test_field_names_case_insensitive_and_free_lines(self):
        v = check(GOOD.replace("nucleus:", "NUCLEUS:") + "\nStakes: high")
        self.assertTrue(v["conforming"])
        self.assertEqual(v["free"], [["Stakes", "high"]])

    def test_engagement_substrate_seq(self):
        self.assertFalse(check(GOOD.replace("days", "years"))["conforming"])
        self.assertFalse(check(GOOD.replace("person", "robot"))["conforming"])
        self.assertFalse(check(GOOD + "\nseq: 0")["conforming"])
        v = check(GOOD + "\nseq: 2")
        self.assertEqual(v["fragment"], "2026-11-20T18:30Z-2")

    def test_engagement_substrate_must_be_present(self):
        self.assertFalse(check(GOOD.replace("engagement: days\n", ""))["conforming"])
        self.assertFalse(check(GOOD.replace("substrate: person\n", ""))["conforming"])
        self.assertFalse(check(GOOD.replace("substrate: person", "substrate:"))["conforming"])
        self.assertTrue(check(GOOD.replace("engagement: days", "engagement: withheld"))["conforming"])
        self.assertTrue(check(GOOD.replace("substrate: person", "substrate: unknown"))["conforming"])
        self.assertTrue(check(GOOD.replace("substrate: person", "substrate: human"))["conforming"])

    def test_links_and_data(self):
        self.assertFalse(check(GOOD + "\nlinks: loves https://x.org/a")["conforming"])
        self.assertFalse(check(GOOD.replace("https://doi.org/10.5281/zenodo.0000000", "nope"))["conforming"])

    def test_duplicate_field(self):
        self.assertFalse(check(GOOD + "\nnucleus: second")["conforming"])


class Times(unittest.TestCase):
    def test_precisions(self):
        for s in ("2026-11-20 18:30 UTC", "2026-11-20 18:30:15 UTC", "2026-11-20 18:30:15.25 UTC",
                  "2026-11-20T18:30:15.25Z"):
            self.assertIsNone(reader.parse_ts(s)[1], s)

    def test_one_digit_centisecond_rejected_extra_digits_truncated(self):
        self.assertIsNotNone(reader.parse_ts("2026-11-20 18:30:15.2 UTC")[1])
        info, err = reader.parse_ts("2026-11-20 18:30:15.259 UTC")
        self.assertEqual(info["canon"], "2026-11-20T18:30:15.25Z")
        self.assertTrue(info["note"])

    def test_bad_dates(self):
        self.assertIsNotNone(reader.parse_ts("2026-13-20 18:30 UTC")[1])
        self.assertIsNotNone(reader.parse_ts("2026-11-20 18:30")[1])

    def test_transmitted_not_before_struck_at_coarser_precision(self):
        ok = GOOD.replace("struck: 2026-11-20 18:30 UTC", "struck: 2026-11-20 18:30:40 UTC")
        ok = ok.replace("transmitted: 2026-11-20 18:31 UTC", "transmitted: 2026-11-20 18:30 UTC")
        self.assertTrue(check(ok)["conforming"])
        bad = GOOD.replace("transmitted: 2026-11-20 18:31 UTC", "transmitted: 2026-11-20 18:29 UTC")
        self.assertFalse(check(bad)["conforming"])


class Identity(unittest.TestCase):
    def test_orcid_checksums(self):
        self.assertTrue(reader.orcid_ok("0000-0002-1825-0097"))
        self.assertFalse(reader.orcid_ok("0000-0000-0000-0000"))

    def test_forms(self):
        self.assertIsNone(reader.parse_identity("Jane+0000-0002-1825-0097")[1])
        self.assertIsNone(reader.parse_identity("anonymous (institution: Acme Bank (EU))")[1])
        i, _ = reader.parse_identity("anonymous (institution: Acme Bank (EU))")
        self.assertEqual(i["institution"], "Acme Bank (EU)")
        self.assertIsNone(reader.parse_identity("k3y-77 (institution: Acme)")[1])

    def test_rejections(self):
        self.assertIsNotNone(reader.parse_identity("anonymous")[1])
        self.assertIsNotNone(reader.parse_identity("k3y-77")[1])
        self.assertIsNotNone(reader.parse_identity("Jane+0000-0000-0000-0000")[1])


class Html(unittest.TestCase):
    def test_block_boundaries_become_lines(self):
        t = reader.to_text("<p>#beierTensor</p><p>struck: a</p>line<br>two<pre>x\n  y</pre>", "text/html")
        lines = [l.strip() for l in t.split("\n") if l.strip()]
        self.assertEqual(lines[:2], ["#beierTensor", "struck: a"])
        self.assertIn("x", lines)
        self.assertIn("y", lines)

    def test_script_ignored(self):
        t = reader.to_text("<script>#beierTensor</script><p>ok</p>", "text/html")
        self.assertNotIn("beierTensor", t)


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "site")
        self.model = demo.build(self.out)

    def tearDown(self):
        self.tmp.cleanup()

    def test_export_hash_matches_file(self):
        data = open(os.path.join(self.out, "export.json"), "rb").read()
        line = open(os.path.join(self.out, "export.json.sha256")).read().split()[0]
        self.assertEqual(hashlib.sha256(data).hexdigest(), line)

    def test_nonconforming_kept_and_pending_not_fetched(self):
        bad = [e for e in self.model["entries"] if not e["conforming"]]
        self.assertTrue(bad)
        pending = [p for p in self.model["participants"] if p["status"] == "pending"][0]
        self.assertIsNone(pending["last_fetch"])

    def test_edited_entry_keeps_both_versions(self):
        jane = [e for e in self.model["entries"] if e["orcid"] == "0000-0002-1825-0097"
                and "EXAMPLE Corp" in e["text"]]
        self.assertEqual(len(jane), 2)
        self.assertTrue(all(e["changed_versions"] == 2 for e in jane))

    def test_score_entries_link_to_target(self):
        target = [e for e in self.model["entries"] if e["orcid"] == "0009-0008-3263-2447"][0]
        self.assertEqual({l["relation"] for l in target["linked_by"]} - {"references", "endorses"}, set())
        self.assertGreaterEqual(len(target["linked_by"]), 2)

    def test_page_has_no_ranking_words(self):
        page = open(os.path.join(self.out, "index.html"), encoding="utf-8").read().lower()
        for word in ("top entries", "reputation", "leaderboard", "rank "):
            self.assertNotIn(word, page)

    def test_second_run_is_idempotent_on_unchanged_pages(self):
        n = len(self.model["entries"])
        db = os.path.join(self.out, "demo.sqlite")
        model, _ = reader.run(demo.PARTICIPANTS, db, self.out,
                              fetcher=demo.fake_fetcher(demo.JANE_PAGE_V2),
                              archive=lambda u: (None, None), now="2026-11-28 06:00:00 UTC")
        self.assertEqual(len(model["entries"]), n)

    def test_fetch_error_keeps_old_entries(self):
        db = os.path.join(self.out, "demo.sqlite")
        model, _ = reader.run(demo.PARTICIPANTS, db, self.out,
                              fetcher=lambda u: (None, None, None, "timeout"),
                              archive=lambda u: (None, None), now="2026-11-29 06:00:00 UTC")
        self.assertEqual(len(model["entries"]), len(self.model["entries"]))
        greg = [p for p in model["participants"] if p["orcid"] == "0009-0008-3263-2447"][0]
        self.assertEqual(greg["last_result"], "timeout")


if __name__ == "__main__":
    unittest.main()
