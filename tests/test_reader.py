import hashlib
import json
import os
import re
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


class OldStyle(unittest.TestCase):
    GREG = ("menu\n\n#beierprotocol\n\nnucleus: testing.\n\nidentity: 0009-0008-3263-2447\n\n"
            "input: test\n\nmethod: simple\n\noutput: unkown\n\nscaling: unknown\n\n"
            "transmit: now\n\n#beierprotocol\n\nlegal | orcid 0009-0008-3263-2447 | #beierprotocol\n\n(c) someone")

    def test_old_wrapper_found_without_comment(self):
        e, w = reader.extract(self.GREG)
        self.assertEqual((len(e), w), (1, []))
        self.assertTrue(e[0]["terminated"])
        self.assertEqual(e[0]["notes"], [])   # accepted without comment
        self.assertIn("nucleus: testing.", e[0]["raw"])
        self.assertNotIn("legal", e[0]["raw"])

    def test_all_three_old_tags_any_case(self):
        for tag in ("#beierprotocol", "#JudgmentProtocol", "#JUDGEMENTPROTOCOL"):
            e, w = reader.extract(tag + "\n" + GOOD + "\n" + tag)
            self.assertEqual(len(e), 1, tag)
            v = check(e[0]["raw"], terminated=True, notes_in=e[0]["notes"])
            self.assertTrue(v["conforming"], tag)
            self.assertFalse(any("wrapper" in n for n in v["notes"]), tag)

    def test_old_tag_inside_a_line_is_not_a_marker(self):
        e, w = reader.extract("we publish with #beierprotocol every day\nname: value\n")
        self.assertEqual(e, [])

    def test_lone_old_tag_without_fields_is_ignored(self):
        e, w = reader.extract("heading\n#beierprotocol\njust some prose here\n")
        self.assertEqual(e, [])
        self.assertTrue(any("ignored" in x for x in w))

    def test_old_tag_closed_by_tensor_end_and_ignored_inside_tensor(self):
        e, _ = reader.extract("#beierprotocol\n" + GOOD + "\n#JudgmentTensorEnd")
        self.assertEqual((len(e), e[0]["terminated"]), (1, True))
        e, _ = reader.extract("#JudgmentTensor\n" + GOOD + "\n#beierprotocol\n#JudgmentTensorEnd")
        self.assertEqual(len(e), 1)
        self.assertFalse(any("old-style" in n for n in e[0]["notes"]))

    def test_gregs_first_sample(self):
        e, _ = reader.extract(self.GREG)
        p = {"orcid": "0009-0008-3263-2447", "name": "Gregory Caldwell Beier"}
        v = check(e[0]["raw"], terminated=True, notes_in=e[0]["notes"], participant=p)
        self.assertEqual(v["identity"]["display"], "Gregory Caldwell Beier+0009-0008-3263-2447")
        self.assertFalse(any(x.startswith("identity") for x in v["errors"]))
        self.assertFalse(v["conforming"])  # struck:, transmitted: and others are still missing
        self.assertTrue(any("struck" in x for x in v["errors"]))


class ForgivingIdentity(unittest.TestCase):
    P = {"orcid": "0000-0002-1825-0097", "name": "Jane Smith"}

    def ident(self, value, participant=None):
        return reader.parse_identity(value, participant)

    def test_bare_orcid_takes_registry_name(self):
        i, err = self.ident("0000-0002-1825-0097", self.P)
        self.assertIsNone(err)
        self.assertEqual((i["name"], i["key"]), ("Jane Smith", "orcid:0000-0002-1825-0097"))
        self.assertTrue(any("bare ORCID" in n for n in i["notes"]))

    def test_bare_orcid_of_someone_else_is_kept_without_a_name(self):
        i, err = self.ident("0009-0008-3263-2447", self.P)
        self.assertIsNone(err)
        self.assertIsNone(i["name"])
        self.assertTrue(any("no name could be found" in n for n in i["notes"]))

    def test_loose_forms(self):
        for v in ("Jane Smith 0000-0002-1825-0097", "Jane Smith, ORCID 0000-0002-1825-0097",
                  "Jane Smith (https://orcid.org/0000-0002-1825-0097)",
                  "0000-0002-1825-0097 Jane Smith"):
            i, err = self.ident(v)
            self.assertIsNone(err, v)
            self.assertEqual((i["name"], i["orcid"]), ("Jane Smith", "0000-0002-1825-0097"), v)
            self.assertTrue(any("standard form" in n for n in i["notes"]))

    def test_standard_form_has_no_note_and_bad_checksum_still_fails(self):
        i, err = self.ident("Jane Smith+0000-0002-1825-0097")
        self.assertNotIn("notes", i)
        self.assertIsNotNone(self.ident("0000-0000-0000-0000")[1])
        self.assertIsNotNone(self.ident("just a name")[1])


class OrcidLookup(unittest.TestCase):
    JANE = "0000-0002-1825-0097"

    def book(self, **names):
        calls = []

        def lookup(orcid):
            calls.append(orcid)
            return names.get(orcid.replace("-", "_"))
        lookup.calls = calls
        return lookup

    def test_missing_name_is_filled_from_orcid(self):
        i, err = reader.parse_identity(self.JANE, None, self.book(**{"0000_0002_1825_0097": "Jane Q Smith"}))
        self.assertIsNone(err)
        self.assertEqual(i["display"], "Jane Q Smith+" + self.JANE)
        self.assertTrue(any("comes from orcid.org" in n for n in i["notes"]))

    def test_mismatch_is_a_note_not_an_error(self):
        look = self.book(**{"0000_0002_1825_0097": "Jane Q Smith"})
        v = check(GOOD.replace("Jane Smith+", "Robert Jones+"), orcid_lookup=look)
        self.assertTrue(v["conforming"])
        self.assertTrue(any("name mismatch" in n and "Robert Jones" in n and "Jane Q Smith" in n
                            for n in v["notes"]))

    def test_agreeing_names_stay_quiet(self):
        look = self.book(**{"0000_0002_1825_0097": "Jane Q Smith"})
        for written in ("Jane Smith", "SMITH, Jane", "jane q. smith"):
            i, _ = reader.parse_identity("%s+%s" % (written, self.JANE), None, look)
            self.assertNotIn("notes", i, written)

    def test_failed_or_private_lookup_changes_nothing(self):
        i, err = reader.parse_identity("Jane Smith+" + self.JANE, None, self.book())
        self.assertIsNone(err)
        self.assertNotIn("notes", i)

    def test_registry_name_checked_against_orcid(self):
        p = {"orcid": self.JANE, "name": "Jane Smith"}
        i, _ = reader.parse_identity(self.JANE, p, self.book(**{"0000_0002_1825_0097": "Someone Else"}))
        self.assertEqual(i["name"], "Jane Smith")
        self.assertTrue(any("name mismatch" in n for n in i["notes"]))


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
        # bad engagement/substrate values are notes now, not conformance failures
        self.assertTrue(check(GOOD.replace("days", "years"))["conforming"])
        self.assertTrue(check(GOOD.replace("person", "robot"))["conforming"])
        self.assertFalse(check(GOOD + "\nseq: 0")["conforming"])
        v = check(GOOD + "\nseq: 2")
        self.assertEqual(v["fragment"], "2026-11-20T18:30Z-2")

    def test_engagement_substrate_are_optional(self):
        # absent -> still conforms (they are optional, not required-present)
        self.assertTrue(check(GOOD.replace("engagement: days\n", ""))["conforming"])
        self.assertTrue(check(GOOD.replace("substrate: person\n", ""))["conforming"])
        both_gone = GOOD.replace("engagement: days\n", "").replace("substrate: person\n", "")
        self.assertTrue(check(both_gone)["conforming"])
        self.assertTrue(check(GOOD.replace("substrate: person", "substrate: human"))["conforming"])
        # present but unrecognised -> a note, never non-conforming
        v = check(GOOD.replace("substrate: person", "substrate: alien"))
        self.assertTrue(v["conforming"])
        self.assertTrue(any("substrate" in n and "alien" in n for n in v["notes"]))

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

    def test_every_entry_is_drawn_with_seven_clickable_parts(self):
        # identity is the upper-left slope of a point-up hexagon; the rest follow clockwise
        self.assertEqual(reader.FACET_RING[0], "identity")
        self.assertEqual(reader.RING_ANGLES[0], 240)
        page = open(os.path.join(self.out, "index.html"), encoding="utf-8").read()
        n = len(self.model["entries"])
        self.assertEqual(page.count("<g class='part "), 7 * n)
        self.assertEqual(page.count("<div class=panel id="), 7 * n)
        for name in ("nucleus", "identity", "input", "method", "output", "scaling", "transmit"):
            self.assertEqual(page.count(" aria-label='%s' " % name), n)
        for target in re.findall(r"data-panel=(e\d+-\w+)>", page):
            self.assertIn("<div class=panel id=%s>" % target, page)

    def test_nucleus_price_for_the_drawing(self):
        self.assertEqual(reader.nucleus_price("100 IBM at $180, a buy."), ("100 IBM", "$180"))
        self.assertEqual(reader.nucleus_price("100 IBM $180, a buy."), ("100 IBM", "$180"))
        self.assertEqual(reader.nucleus_price("A record with no price in it."), ("", ""))
        self.assertEqual(reader.nucleus_price(
            "EXAMPLE Corp shares down about 20 percent, from $50 to $40."), ("", ""))

    def test_no_em_dashes_on_the_page(self):
        page = open(os.path.join(self.out, "index.html"), encoding="utf-8").read()
        self.assertNotIn("\u2014", page)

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



class HashRule(unittest.TestCase):
    """Section 8. The vector and the awkward cases the site plan names."""
    VECTOR = "d9aba5bd693475da98215a0a8be760b1958375c8e7b88ed912a2dfbaef76442f"
    TEXT = ("struck: 2026-12-02 22:00 UTC\ntransmitted: 2026-12-02 22:01 UTC\n"
            "identity: Jane Smith+0000-0002-1825-0097\nnucleus: 100 IBM at $180, a buy.\n"
            "input: two quarters of public filings\n"
            "method: reading of the filings against the company's stated margins\n"
            "scaling: inapplicable\ntransmit: public\noutput: Margins rose in both quarters.")

    def test_vector(self):
        self.assertEqual(reader.entry_hash(self.TEXT), self.VECTOR)

    def test_layout_does_not_change_the_hash(self):
        same = [self.TEXT.replace("\n", "\r\n"), self.TEXT.replace("\n", "\r"),
                self.TEXT.replace("\n", "\n\n"), "\n\n  " + self.TEXT + "\t \n\n",
                self.TEXT.replace("nucleus: 100", "nucleus:\u00a0100"),
                self.TEXT.replace("public filings", "public  \t filings"),
                self.TEXT.replace("\n", " \n\t")]
        for text in same:
            self.assertEqual(reader.entry_hash(text), self.VECTOR, repr(text[:60]))

    def test_marks_that_hosts_swap_do_not_change_the_hash(self):
        t = self.TEXT
        same = [t.replace("company's", "company\u2019s"), t.replace("company's", "company\u2018s"),
                t.replace("company's", "company`s"), t.replace("company's", "company\u02bbs"),
                t.replace("company's", "company\u2032s"),
                t.replace("public filings", "public\x0b\x0c filings")]
        for text in same:
            self.assertEqual(reader.entry_hash(text), self.VECTOR, repr(text[90:200]))
        quoted = t.replace("a buy.", "a \"buy\".")
        for text in (t.replace("a buy.", "a \u201cbuy\u201d."), t.replace("a buy.", "a \u2033buy\u2033.")):
            self.assertEqual(reader.entry_hash(text), reader.entry_hash(quoted))

    def test_quotes_are_mapped_and_never_deleted(self):
        # Greg's change to step 3, 4 December 2026
        for a, b in (("can't", "cant"), ("he'll", "hell"), ("won't", "wont"),
                     ("the \"safe\" asset", "the safe asset"), ("5'", "5\"")):
            self.assertNotEqual(reader.entry_hash("nucleus: " + a), reader.entry_hash("nucleus: " + b), (a, b))
        self.assertNotEqual(reader.entry_hash(self.TEXT.replace("company's", "companys")), self.VECTOR)
        self.assertEqual(reader.normalize("\u201cq\u201d \u2018s\u2019 940\u2032 7\u2033 `x` can't"),
                         "\"q\" 's' 940' 7\" 'x' can't")

    def test_low_9_quotes_map_to_the_quote_they_stand_in_for(self):
        # Greg's clarification, 4 December 2026: German-style opening quotes
        self.assertEqual(reader.normalize("\u201eq\u201c \u201as\u2018"), "\"q\" 's'")
        self.assertEqual(reader.entry_hash("nucleus: a \u201ebuy\u201c"), reader.entry_hash("nucleus: a \"buy\""))
        self.assertEqual(reader.entry_hash("nucleus: a \u201abuy\u2018"), reader.entry_hash("nucleus: a 'buy'"))
        self.assertNotEqual(reader.entry_hash("nucleus: a \u201abuy"), reader.entry_hash("nucleus: a ,buy"))

    def test_wordpress_substitutions_hash_the_same_as_what_was_typed(self):
        typed = "nucleus: vent, 940' 7\" away -- a silly estimate... a 2x4, a 3 - 4 split --- done."
        shown = ("nucleus: vent, 940\u2032 7\u2033 away \u2014 a silly estimate\u2026 a 2\u00d74, "
                 "a 3 \u2013 4 split \u2014 done.")
        self.assertEqual(reader.entry_hash(typed), reader.entry_hash(shown))
        self.assertEqual(reader.normalize(typed), "nucleus: vent, 940' 7\" away - a silly estimate... a 2x4, a 3 - 4 split - done.")
        self.assertEqual(reader.normalize(shown), reader.normalize(typed))

    def test_trade_mark_copyright_and_registered_are_left_alone(self):
        # the one WordPress substitution the rule does not undo, by decision
        for typed, sign in (("(tm)", "\u2122"), ("(c)", "\u00a9"), ("(r)", "\u00ae")):
            self.assertIn(typed, reader.normalize("option " + typed + " stands"))
            self.assertIn(sign, reader.normalize("brand " + sign + " stands"))
            self.assertNotEqual(reader.entry_hash("a " + typed + " b"), reader.entry_hash("a " + sign + " b"))
            self.assertNotEqual(reader.entry_hash("a " + typed + " b"), reader.entry_hash("a b"))

    def test_financially_relevant_marks_pass_through_untouched(self):
        line = "really!? yes?! wait.... 1.5 vs 15; -5% [x] {y} a/b c\\d e|f ~g *h &i ^j $180 #k @l (m) n+o=p <q>"
        self.assertEqual(reader.normalize(line), line)
        pairs = [("1.5", "15"), ("-5%", "5"), ("3/4", "34"), ("$180", "180"), ("$180", "\u20ac180"),
                 ("up!", "up?"), ("a, b", "a b"), ("12:30", "1230"), ("a...", "a....")]
        for a, b in pairs:
            self.assertNotEqual(reader.entry_hash("nucleus: " + a), reader.entry_hash("nucleus: " + b), (a, b))

    def test_one_person_three_spellings(self):
        marked = ["Hawai'i", "Hawai`i", "Hawai\u02bbi", "Hawai\u2018i", "Hawai\u2019i"]
        self.assertEqual({reader.normalize(s) for s in marked}, {"Hawai'i"})
        self.assertEqual(reader.normalize("Hawaii"), "Hawaii")   # no mark at all is a different spelling

    def test_what_is_shown_keeps_every_mark(self):
        raw = "nucleus: Don't (c) trust \u201cHawai\u02bbi\u201d -- 940' 7\"\x0b\tok"
        self.assertEqual(reader.tidy(raw), "nucleus: Don't (c) trust \u201cHawai\u02bbi\u201d -- 940' 7\" ok")
        fields, _, _ = reader.parse_fields(raw)
        self.assertEqual(fields["nucleus"], ["Don't (c) trust \u201cHawai\u02bbi\u201d -- 940' 7\" ok"])

    def test_substance_still_changes_the_hash(self):
        different = [self.TEXT.replace("company's", "companies"), self.TEXT.replace("$180", "$181"),
                     self.TEXT.replace("Jane", "Jos\u00e9"),
                     self.TEXT + "\u0085", self.TEXT + "\ufeff",
                     self.TEXT.replace("a buy.", "a  buy!"), self.TEXT.replace("\n", " ", 1)]
        for text in different:
            self.assertNotEqual(reader.entry_hash(text), self.VECTOR, repr(text[-30:]))


class Transmit(unittest.TestCase):
    def with_value(self, value):
        return check(GOOD.replace("transmit: default", "transmit: " + value))

    def test_the_four_values_and_default(self):
        for value in ("public", "Public", "PRIVATE", "default", "Default", "group: fund staff",
                      "Group: Fund Staff", "delayed-public: 2027-01-01", "delayed-public: 30 days"):
            self.assertTrue(self.with_value(value)["conforming"], value)

    def test_anything_else_is_an_error_and_is_kept(self):
        for value in ("now", "everyone", "group:", "delayed-public:", "unknown", "withheld",
                      "inapplicable"):
            v = self.with_value(value)
            self.assertFalse(v["conforming"], value)
            self.assertTrue(any(e.startswith("transmit:") for e in v["errors"]), value)
            self.assertIn("transmit", v["fields"], value)   # kept, not dropped


class StoreWipe(unittest.TestCase):
    def test_store_from_an_earlier_hash_rule_is_emptied(self):
        import sqlite3, tempfile
        path = os.path.join(tempfile.mkdtemp(), "old.sqlite")
        con = sqlite3.connect(path)
        con.executescript(reader.SCHEMA.replace(
            "CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);", ""))
        con.execute("INSERT INTO entries(orcid,hash,text) VALUES('x','oldhash','old')")
        con.commit(); con.close()
        con = reader.connect(path)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM entries").fetchone()[0], 0)
        con.execute("INSERT INTO entries(orcid,hash,text) VALUES('x','newhash','new')")
        con.commit(); con.close()
        con = reader.connect(path)   # same rule: kept
        self.assertEqual(con.execute("SELECT COUNT(*) FROM entries").fetchone()[0], 1)



class CheckPaste(unittest.TestCase):
    ENTRY = "#JudgmentTensor\r\n" + HashRule.TEXT.replace("\n", "\r\n") + "\r\n#JudgmentTensorEnd\r\n"

    def page(self, text):
        body = ("<html><body><p>%s</p></body></html>" % text.replace("\n", "<br>")).encode("utf-8")
        return lambda url: (200, "text/html", body, None)

    def test_match(self):
        ok, lines = reader.check_paste("https://x.example/p", self.ENTRY,
                                       self.page("#JudgmentTensor\n" + HashRule.TEXT + "\n#JudgmentTensorEnd"))
        self.assertTrue(ok)
        self.assertIn("the hashes match", lines)

    def test_difference_is_named(self):
        curled = HashRule.TEXT.replace("stated margins", "stated margin")
        ok, lines = reader.check_paste("https://x.example/p", self.ENTRY,
                                       self.page("#JudgmentTensor\n" + curled + "\n#JudgmentTensorEnd"))
        self.assertIs(ok, False)
        report = "\n".join(lines)
        self.assertIn("line 6 (method)", report)
        self.assertIn("U+0073 LATIN SMALL LETTER S", report)
        self.assertIn("(nothing)", report)

    def test_unreadable_page_and_empty_page(self):
        ok, lines = reader.check_paste("https://x.example/p", self.ENTRY,
                                       lambda url: (None, None, None, "timeout"))
        self.assertIsNone(ok)
        ok, lines = reader.check_paste("https://x.example/p", self.ENTRY, self.page("nothing here"))
        self.assertIsNone(ok)



class Robots(unittest.TestCase):
    """robots.txt is asked for under the reader's own name (found on Carrd, 3 December 2026)."""
    URL = "https://x.example/judgmentprotocol"

    def ask(self, opener):
        import urllib.parse
        return reader.robots_allow(self.URL, urllib.parse.urlsplit(self.URL), opener)

    def serving(self, text, seen=None):
        import io, contextlib
        def opener(req, timeout=None):
            if seen is not None:
                seen.append(req.get_header("User-agent"))
            return contextlib.closing(io.BytesIO(text.encode()))
        return opener

    def failing(self, code):
        import urllib.error
        def opener(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, None)
        return opener

    def test_asks_under_its_own_name(self):
        seen = []
        self.assertTrue(self.ask(self.serving("User-agent: *\nAllow: /\n", seen)))
        self.assertEqual(seen, [reader.USER_AGENT])

    def test_disallow_is_obeyed(self):
        self.assertFalse(self.ask(self.serving("User-agent: *\nDisallow: /\n")))

    def test_missing_file_means_no_rules_and_refusal_means_stay_out(self):
        self.assertTrue(self.ask(self.failing(404)))
        self.assertFalse(self.ask(self.failing(403)))



class Addresses(unittest.TestCase):
    """People paste whatever is in the address bar (seen 3 December 2026)."""
    POST = "https://fantastic-meerkat-balloon.wordpress.com/2026/12/03/b0f2e0b/"

    def test_tracking_tags_come_off(self):
        url, removed = reader.clean_url("  " + self.POST + "?_gl=1*x4sos5*_gcl_au*OTU4MjY3MTU5LjE3OTYzNTQyMTc.  ")
        self.assertEqual(url, self.POST)
        self.assertEqual(removed, ["_gl"])
        url, removed = reader.clean_url("https://x.example/p?utm_source=a&id=7&fbclid=zz&UTM_Medium=b")
        self.assertEqual(url, "https://x.example/p?id=7")
        self.assertEqual(len(removed), 3)

    def test_real_query_is_kept(self):
        thread = "https://b0f2e0b.proboards.com/thread/1/welcome-new-forum?page=1&scrollTo=3"
        self.assertEqual(reader.clean_url(thread), (thread, []))
        self.assertEqual(reader.clean_url("not an address")[0], "not an address")

    def test_fragment_goes_from_a_page_address_and_stays_in_a_link(self):
        topic = "https://b0f2e0b.forumotion.com/t2-b0f2e0b-first#3"
        self.assertEqual(reader.clean_url(topic), ("https://b0f2e0b.forumotion.com/t2-b0f2e0b-first", ["#3"]))
        link = "https://example.org/judgmentprotocol?utm_campaign=x#2026-11-01T12:00Z"
        self.assertEqual(reader.clean_url(link, keep_fragment=True),
                         ("https://example.org/judgmentprotocol#2026-11-01T12:00Z", ["utm_campaign"]))

    def test_advice_for_addresses_the_reader_cannot_use(self):
        self.assertIn("Reader view", reader.url_advice("https://wordpress.com/reader/feeds/183596447/posts/6266321316"))
        self.assertIn("editing side", reader.url_advice("https://wordpress.com/post/fantastic-meerkat-balloon.wordpress.com/7"))
        self.assertIsNone(reader.url_advice(self.POST))
        self.assertIsNone(reader.url_advice("https://b0f2e0b.blogspot.com/2026/12/b0f2e0b.html"))


class IdentityOfPage(unittest.TestCase):
    """Greg's ruling of 4 December 2026: an entry whose identity is not the
    page's registered participant is kept, shown with a note and not
    attributed to them."""
    GREG = "0009-0008-3263-2447"

    def entry(self, identity, nucleus):
        return ("#JudgmentTensor\nstruck: 2026-12-04 20:30 UTC\n"
                "transmitted: 2026-12-04 20:31 UTC\nidentity: %s\nnucleus: %s\n"
                "input: i\nmethod: m\nscaling: inapplicable\ntransmit: public\n"
                "output: o\n#JudgmentTensorEnd\n" % (identity, nucleus))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        page = "<pre>%s</pre><pre>%s</pre><pre>%s</pre><pre>%s</pre>" % (
            self.entry("Gregory Caldwell Beier+" + self.GREG, "own entry."),
            self.entry("Jane Smith+0000-0002-1825-0097", "a visitor's entry."),
            self.entry("anonymous (institution: paste test)", "an anonymous entry."),
            self.entry("nobody in particular", "an unreadable identity."))
        people = [{"orcid": self.GREG, "name": "Gregory Caldwell Beier",
                   "url": "https://example.org/jp", "added": "2026-11-30",
                   "status": "approved", "kind": "page"}]
        self.out = os.path.join(self.tmp.name, "site")
        self.model, _ = reader.run(
            people, os.path.join(self.tmp.name, "s.db"), self.out,
            fetcher=lambda url: (200, "text/html", page.encode(), None),
            archive=lambda url: (None, None), now="2026-12-04T21:00:00Z")
        self.by = {e["parsed"]["fields"]["nucleus"][0]: e for e in self.model["entries"]}

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def read(path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def test_all_four_are_kept(self):
        self.assertEqual(len(self.model["entries"]), 4)

    def test_same_orcid_is_the_participants_and_has_no_note(self):
        e = self.by["own entry."]
        self.assertFalse(e["identity_differs"])
        self.assertFalse(any("registrant" in n for n in e["notes"]))

    def test_other_orcid_and_anonymous_are_flagged_not_rejected(self):
        for nucleus in ("a visitor's entry.", "an anonymous entry."):
            e = self.by[nucleus]
            self.assertTrue(e["identity_differs"], nucleus)
            self.assertTrue(e["conforming"], nucleus)
            self.assertIn(reader.IDENTITY_DIFFERS, e["notes"])

    def test_unreadable_identity_is_flagged_too(self):
        e = self.by["an unreadable identity."]
        self.assertTrue(e["identity_differs"])
        self.assertIn(reader.IDENTITY_UNREAD, e["notes"])

    def test_export_carries_the_flag(self):
        data = json.loads(self.read(os.path.join(self.out, "export.json")))
        flags = sorted(e["identity_differs"] for e in data["entries"])
        self.assertEqual(flags, [False, True, True, True])

    def test_page_lists_own_entry_first_and_says_whose_the_others_are(self):
        html = self.read(os.path.join(self.out, "index.html"))
        divider = html.index("also found on this page, under another identity")
        self.assertLess(html.index("own entry."), divider)
        for text in ("a visitor&#x27;s entry.", "an anonymous entry.", "an unreadable identity."):
            self.assertGreater(html.index(text), divider, text)
        self.assertEqual(html.count("also found on this page"), 1)
        self.assertIn("Jane Smith+0000-0002-1825-0097", html)
        self.assertIn("identity is not this page&#x27;s registrant; shown here, not attributed to them.", html)
        self.assertNotIn("—", html)

    def test_entries_that_share_an_address_say_so(self):
        # all four were struck in the same minute with seq 1, on one page; the one
        # whose identity cannot be read has no address at all
        for nucleus, e in self.by.items():
            self.assertEqual(e["shares_address"], 0 if nucleus == "an unreadable identity." else 2, nucleus)
            self.assertEqual(e["changed_versions"], 0)
        html = self.read(os.path.join(self.out, "index.html"))
        said = ("2 other entries on this page have the same address: the same strike time and seq. "
                "a link to this address reaches all of them.")
        self.assertEqual(html.count(said), 3)
        self.assertEqual(reader.shared_address(1),
                         "1 other entry on this page has the same address: the same strike time "
                         "and seq. a link to this address reaches both.")

    def test_two_devices_in_one_minute_are_not_called_a_changed_entry(self):
        who = "Gregory Caldwell Beier+" + self.GREG
        page = "<pre>%s</pre><pre>%s</pre><pre>%s</pre>" % (
            self.entry(who, "from the phone."), self.entry(who, "from the desk."),
            self.entry(who, "a minute later.").replace("20:30 UTC", "20:31 UTC"))
        out = os.path.join(self.tmp.name, "two")
        model, _ = reader.run(
            [{"orcid": self.GREG, "name": "Gregory Caldwell Beier",
              "url": "https://example.org/jp", "status": "approved"}],
            os.path.join(self.tmp.name, "two.db"), out,
            fetcher=lambda url: (200, "text/html", page.encode(), None),
            archive=lambda url: (None, None), now="2026-12-04T21:00:00Z")
        by = {e["parsed"]["fields"]["nucleus"][0]: e for e in model["entries"]}
        self.assertEqual([by[n]["shares_address"] for n in
                          ("from the phone.", "from the desk.", "a minute later.")], [1, 1, 0])
        html = self.read(os.path.join(out, "index.html"))
        self.assertEqual(html.count("1 other entry on this page has the same address"), 2)
        self.assertNotIn("changed between reads", html)

    def test_a_page_of_only_the_participants_entries_has_no_divider(self):
        out = os.path.join(self.tmp.name, "solo")
        reader.run([{"orcid": self.GREG, "name": "Gregory Caldwell Beier",
                     "url": "https://example.org/jp", "status": "approved"}],
                   os.path.join(self.tmp.name, "solo.db"), out,
                   fetcher=lambda url: (200, "text/html", ("<pre>%s</pre>" % self.entry(
                       "Gregory Caldwell Beier+" + self.GREG, "own entry.")).encode(), None),
                   archive=lambda url: (None, None), now="2026-12-04T21:00:00Z")
        self.assertNotIn("also found on this page", self.read(os.path.join(out, "index.html")))


if __name__ == "__main__":
    unittest.main()
