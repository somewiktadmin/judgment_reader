import html
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import build_site  # noqa: E402
import reader  # noqa: E402


def words_of_page(page):
    """The words a visitor reads in <main>, without the site's own chrome."""
    body = page[page.index("<main"):]
    body = re.sub(r"<nav class=site>.*?</nav>", " ", body, flags=re.S)
    body = re.sub(r"<nav class=toc.*?</nav>", " ", body, flags=re.S)
    body = re.sub(r"<footer>.*?</footer>", " ", body, flags=re.S)
    body = re.sub(r"<a class=mark-top.*?</a>", " ", body, flags=re.S)
    body = re.sub(r"</?(a|strong|code)\b[^>]*>", "", body)   # inline marks do not split a word
    return html.unescape(re.sub(r"<[^>]+>", " ", body)).split()


def words_of_source(md):
    """The words of a source file, with only the marks the converter reads removed."""
    out = []
    for line in md.split("\n"):
        if line.strip().startswith("```") or re.match(r"^-{3,}\s*$", line):
            continue
        line = re.sub(r"^#{1,6} ", "", line)
        line = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\1", line)
        out.append(line.replace("**", "").replace("`", ""))
    return " ".join(out).split()


def drop_list_marks(words):
    return [w for w in words if not re.match(r"^(-|\d+\.)$", w)]


class Converter(unittest.TestCase):
    def test_a_single_asterisk_and_an_underscore_are_left_alone(self):
        out, _ = build_site.to_html("position*entry*date: 2025-08-15 and a_b_c")
        self.assertEqual(out, "<p>position*entry*date: 2025-08-15 and a_b_c</p>")

    def test_bold_code_and_links(self):
        out, _ = build_site.to_html("**Status.** see `a <b>` and https://example.org/x). "
                                    "[susarb.com](https://susarb.com)")
        self.assertIn("<strong>Status.</strong>", out)
        self.assertIn("<code>a &lt;b&gt;</code>", out)
        self.assertIn("<a href='https://example.org/x'>https://example.org/x</a>).", out)
        self.assertIn("<a href='https://susarb.com'>susarb.com</a>", out)

    def test_an_address_inside_code_is_not_linked(self):
        out, _ = build_site.to_html("`https://example.org/judgmentprotocol#2026-11-01T12:00Z`")
        self.assertNotIn("<a ", out)

    def test_html_in_the_text_is_shown_not_run(self):
        out, _ = build_site.to_html("a <script>x</script> & b\n\n```\n<pre> & \n```")
        self.assertIn("&lt;script&gt;x&lt;/script&gt; &amp; b", out)
        self.assertIn("<pre>&lt;pre&gt; &amp; </pre>", out)

    def test_numbered_steps_are_a_list_and_a_lone_numbered_line_is_not(self):
        out, _ = build_site.to_html("1. one\n2. two\n3. three")
        self.assertEqual(out, "<ol><li>one</li><li>two</li><li>three</li></ol>")
        out, _ = build_site.to_html("1. The Endpoint: publish  \nsecond line")
        self.assertEqual(out, "<p>1. The Endpoint: publish<br>second line</p>")

    def test_two_trailing_spaces_break_the_line(self):
        out, _ = build_site.to_html("date: 2025-11-10  \ntime: 14:00 UTC\nsame line")
        self.assertEqual(out, "<p>date: 2025-11-10<br>time: 14:00 UTC same line</p>")

    def test_a_marker_line_is_not_a_heading(self):
        out, heads = build_site.to_html("#beierprotocol\n\n### 8. Hashing")
        self.assertEqual(heads, [(3, "8. Hashing", "8-hashing")])
        self.assertIn("<p>#beierprotocol</p>", out)


class Site(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.paths = build_site.build(cls.tmp.name)
        cls.pages = {}
        for path in cls.paths:
            with open(os.path.join(cls.tmp.name, path), encoding="utf-8") as f:
                cls.pages[path] = f.read()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_four_addresses(self):
        self.assertEqual(self.paths, ["archive/v1.2/index.html", "index.html", "spec/index.html",
                                      "terminal/form/index.html", "terminal/index.html"])
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "favicon.svg")))

    def test_the_favicon_is_the_red_mark_trimmed_with_lines_twice_as_heavy(self):
        with open(os.path.join(self.tmp.name, "favicon.svg"), encoding="utf-8") as f:
            icon = f.read()
        whole = reader.mark(reader.MARK_RED)
        self.assertIn('viewBox="145.1 145.1 909.7 909.7"', icon)   # 796 units of mark in 909.7: 14 of 16
        self.assertNotIn("<rect", icon)                             # a clear ground, no red square
        # the shapes are the file's: put the border and the line weights back and it is the file
        back = icon.replace('viewBox="145.1 145.1 909.7 909.7"', 'viewBox="0 0 1200 1200"')
        back = re.sub(r'stroke-width="([\d.]+)"',
                      lambda m: 'stroke-width="%g"' % (float(m.group(1)) / 2), back)
        self.assertEqual(back, whole)
        self.assertEqual(sorted(set(re.findall(r'stroke-width="([\d.]+)"', icon))), ["27", "36", "76"])
        self.assertNotIn("stroke-width=\"76\"", whole)   # the mark on the pages is not thickened

    def test_no_page_asks_another_host_for_anything(self):
        for path, page in self.pages.items():
            self.assertNotIn("<script src", page, path)
            if not path.startswith("terminal"):   # only the terminal needs a script
                self.assertNotIn("<script", page, path)
            self.assertNotIn("<link rel=stylesheet", page, path)
            # one picture, the logo, and it is the site's own file
            self.assertEqual(re.findall(r"<img src='([^']*)'", page), ["../" * path.count("/") + "logo.svg" if path.count("/") else "./logo.svg"], path)
            self.assertEqual(page.count("<img"), 1, path)
            self.assertNotIn("@import", page, path)
            self.assertFalse(re.search(r"url\(\s*['\"]?https?:", page), path)
            self.assertNotIn("fonts.googleapis", page, path)

    def test_every_page_asks_not_to_be_indexed_until_go_live(self):
        self.assertTrue(reader.NOINDEX)
        for path, page in self.pages.items():
            self.assertIn("<meta name=robots content='noindex, nofollow'>", page, path)

    def test_house_rules(self):
        for path, page in self.pages.items():
            self.assertNotIn("\u2014", page, path)
            self.assertIn("copyright 2026 susarb llc, gnu agpl v3", page, path)
        for path in ("index.html",):   # chrome is lowercase
            text = " ".join(words_of_page(self.pages[path]))
            self.assertEqual(text, text.lower(), path)

    def test_links_are_relative_so_the_site_works_at_any_address(self):
        self.assertIn("<a href='./spec/'>specification</a>", self.pages["index.html"])
        self.assertIn("<a href='../registry/'>registry</a>", self.pages["spec/index.html"])
        self.assertIn("<a href='../../terminal/'>write an entry</a>",
                      self.pages["archive/v1.2/index.html"])
        self.assertIn("<a class=mark-top href='../../'", self.pages["archive/v1.2/index.html"])

    def test_home_is_one_paragraph_three_links_and_one_line_of_status(self):
        page = self.pages["index.html"]
        self.assertEqual(page.count("<p class=lede>"), 1)
        self.assertEqual(len(re.findall(r"<a href=", page[page.index("<p class=three>"):
                                                             page.index("<p class=status-line>")])), 3)
        self.assertIn("nothing is uploaded here.", page)

    def test_the_specification_is_served_as_written(self):
        source = build_site.read_source("spec.md")
        self.assertEqual(drop_list_marks(words_of_page(self.pages["spec/index.html"])),
                         drop_list_marks(words_of_source(source)))
        self.assertIn("### 8. Hashing", source)
        self.assertIn("<a href='#8-hashing'>Hashing</a>", self.pages["spec/index.html"])

    def test_the_archive_is_the_november_2025_text_whole_under_its_note(self):
        source = build_site.read_source("archive_v1_2.md")
        page = self.pages["archive/v1.2/index.html"]
        self.assertEqual(drop_list_marks(words_of_page(page)), drop_list_marks(words_of_source(source)))
        self.assertLess(page.index("Archived [go-live date]."),
                        page.index("The Beier Protocol: Specification v1.2"))
        self.assertIn("position*entry*date", page)
        self.assertIn("https://judgmentprotocol.org/spec", page)
        self.assertNotIn("judgementprotocol.org", page)


class TerminalDraft(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        build_site.build(cls.tmp.name)
        cls.pages = {}
        for folder, _, files in os.walk(cls.tmp.name):
            for name in files:
                if name.endswith(".html"):
                    with open(os.path.join(folder, name), encoding="utf-8") as f:
                        cls.pages[os.path.relpath(os.path.join(folder, name), cls.tmp.name)] = f.read()
        cls.draft = cls.pages[os.path.join("terminal", "form", "index.html")]   # the plain form
        cls.draft2 = cls.pages[os.path.join("terminal", "index.html")]          # the drawing

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_drawing_is_the_terminal_and_one_link_leads_to_the_plain_form(self):
        self.assertEqual(self.draft2.count("<a href='form/'>plain form</a>"), 1)
        self.assertNotIn("plain form</a>", self.draft)
        self.assertIn("<a href='../../terminal/'>write an entry</a>", self.draft)
        self.assertIn("<img src='../../logo.svg'", self.draft)
        for path, page in self.pages.items():
            self.assertNotIn("terminal-draft", page, path)
            self.assertNotIn("python terminal.py", page, path)

    def test_the_terminal_is_indexed_with_the_rest_of_the_site_at_go_live(self):
        was = reader.NOINDEX
        try:
            reader.NOINDEX = False   # as on the day the site goes live
            for page in (build_site.terminal(), build_site.terminal_form(), build_site.home()):
                self.assertNotIn("noindex", page)
        finally:
            reader.NOINDEX = was

    def test_the_page_carries_the_rules_it_is_tested_with(self):
        self.assertIn(build_site.read_source(os.path.join("terminal", "rules.js")), self.draft)
        self.assertEqual(self.draft.count("<script>"), 1)
        self.assertNotIn("fetch(", self.draft)
        self.assertNotIn("XMLHttpRequest", self.draft)
        self.assertNotIn("\u2014", build_site.read_source(os.path.join("terminal", "form.html")))

    def test_the_preview_marks_every_line_until_it_is_published(self):
        self.assertIn("<pre id=preview-text class=unpublished></pre>", self.draft)
        self.assertIn('var UNPUBLISHED = "unpublished: ";', self.draft)
        # what the page shows before publishing, pasted by mistake, is never a good entry
        inner = "struck: 2026-12-08 03:36 UTC\ntransmitted: (not yet published)\n" \
                "identity: anonymous (institution: X)\nnucleus: n\ninput: i\nmethod: m\n" \
                "scaling: inapplicable\ntransmit: public\noutput: o"
        shown = "\n".join("unpublished: " + line for line in
                          ("#JudgmentTensor\n" + inner + "\n#JudgmentTensorEnd").split("\n"))
        for found in reader.extract(shown)[0]:
            self.assertFalse(reader.validate(found["raw"], "page", found["terminated"])["conforming"])

    def test_copy_and_hash_are_shown_greyed_with_the_reason_until_published(self):
        why = "the entry must be struck and published first"
        for page in (self.draft, self.draft2):
            self.assertIn('<button type=button id=copy-waiting disabled aria-describedby=why-waiting>', page)
            self.assertIn('<span title="%s"><button' % why, page)          # the tooltip
            self.assertIn('<span class=tip id=why-waiting>%s.</span>' % why, page)   # and in words
            self.assertIn('<p class="mark waiting" title="%s">sha-256' % why, page)

    def test_the_second_layout_is_the_same_fields_on_the_record_drawing(self):
        page = self.draft2
        for name in ("nucleus", "identity", "input", "method", "output", "scaling", "transmit"):
            self.assertEqual(page.count("data-part=%s" % name), 1, name)
            self.assertIn("<label for=f-%s>" % name, page)
        # the drawing is the registry's: identity upper left, then clockwise
        at = [page.index("data-part=%s" % n) for n in reader.FACET_RING]
        self.assertEqual(at, sorted(at))
        self.assertIn("text-anchor=end x=-120 y=-196>Identity", page)
        for script in ("rules.js", "page.js", "drawing.js"):
            self.assertIn(build_site.read_source(os.path.join("terminal", script)), page)
        self.assertNotIn("drawing.js"[:0] + "function popup(", self.draft)   # the first layout has no popups
        self.assertIn('var STOPS = ["nucleus", "identity", "input", "method", "scaling", "output"];', page)

    def test_orcid_is_linked_where_it_is_named(self):
        self.assertIn('from <a href="https://orcid.org">orcid.org</a>', self.draft)
        self.assertIn('a.href = "https://orcid.org/" + v.identity.orcid', self.draft)

    def test_the_form_has_the_seven_fields_in_the_ruled_order(self):
        at = [self.draft.index("<label for=f-%s>" % n) for n in
              ("nucleus", "identity", "input", "method", "scaling", "output", "transmit")]
        self.assertEqual(at, sorted(at))
        for name in ("links", "data", "substrate", "x", "linkedin"):
            self.assertGreater(self.draft.index("<label for=f-%s>" % name),
                               self.draft.index("<details id=optional>"))

    def test_the_terminal_follows_the_work_package(self):
        for page in (self.draft, self.draft2):
            shown = page[:page.index("<script>")]
            self.assertNotIn("striker", shown)
            for gone in ("f-engagement", "f-precision", "delayed-public"):
                self.assertNotIn(gone, page.replace('"delayed-public: <date or duration>"', "")
                                 .replace("delayed-public):", ""), gone)
            for said in (
                    "otherwise the decision, in one line.",
                    "what you looked at: the data, sources and observations you took in before judging.",
                    "your reasoning, or the algorithm, stated plainly.",
                    "a claim, a probability, a date.",
                    "in speed and in size, and what it interacts with as it does.",
                    "who may read it, and when: public, private, a named group, or public after a date.",
                    "these are the metadata coordinates of the deposited specification (2026bc)",
                    "strike sets the time and locks the fields; publish sets the release time and the hash.",
                    "<button type=button id=example class=ghost>load an example</button>",
                    "a faculty page, a personal site, or a public GitHub Gist",
                    "the registry takes the page's address at any depth"):
                self.assertIn(said, page, said)
            public = shown[shown.index("<ol class=next id=next-public>"):shown.index("<ol class=next id=next-closed hidden>")]
            self.assertEqual(public.count("<li>"), 2)   # the two instructions, in order
            closed = shown[shown.index("<ol class=next id=next-closed hidden>"):]
            closed = closed[:closed.index("</ol>")]
            self.assertIn("keep it where its readers can reach it", closed)
            self.assertIn("its strike time is unproved", closed)
            self.assertNotIn("web.archive.org", closed)
            self.assertLess(shown.index("[yourdomain]/judgmentprotocol"), shown.index("web.archive.org/save"))

    def test_struck_entries_are_kept_in_the_browser_and_sent_nowhere(self):
        for page in (self.draft, self.draft2):
            self.assertIn("<h2>your struck entries</h2>", page)
            self.assertIn("kept only in this browser and sent nowhere. clearing the browser's data loses them.", page)
            self.assertIn('b.textContent = "copy your struck entry";', page)
            self.assertIn('b.textContent = "publish";', page)   # beside an entry struck and not published
            self.assertNotIn("take up", page)
            # storage is only ever touched inside try
            for use in re.finditer(r"window\.localStorage", page):
                before = page[:use.start()].split("\n")[-2:]   # this line or the one above opens the try
                self.assertIn("try {", "\n".join(before), before)
            self.assertEqual(page.count("window.localStorage"), 2)
            for sender in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "<form action"):
                self.assertNotIn(sender, page, sender)

    def test_the_terminal_footer_says_the_rules_are_shared_by_the_vectors(self):
        said = ("this page checks an entry by the same rules as the reader. both are tested against "
                "one file of cases, <a href='https://github.com/somewiktadmin/judgment_reader/blob/main/"
                "tests/vectors.json'>tests/vectors.json</a>.")
        for path, page in self.pages.items():
            foot = page[page.index("<footer>"):]
            self.assertEqual(said in foot, path.startswith("terminal"), path)
        self.assertTrue(os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "vectors.json")))

    def test_scaling_is_labelled_as_ruled(self):
        self.assertEqual(reader.GLOSS["scaling"], "the risk and reward of technology as it scales up")
        self.assertEqual(" ".join(reader.GLOSS_LINES["scaling"]), reader.GLOSS["scaling"])
        self.assertIn("data-gloss='the risk and reward|of technology|as it scales up'", self.draft2)
        self.assertIn("id=v-scaling-2>", self.draft2)

    def test_every_page_has_the_logo_as_a_file_and_the_spec_has_its_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = build_site.build(tmp)
            for path in paths:
                depth = path.count("/")
                with open(os.path.join(tmp, path), encoding="utf-8") as f:
                    page = f.read()
                self.assertIn("<img src='%slogo.svg' alt='judgment protocol, home'" % ("../" * depth or "./"),
                              page, path)
            self.assertTrue(os.path.getsize(os.path.join(tmp, "logo.svg")) > 1000)
            with open(os.path.join(tmp, "spec", "spec.md"), encoding="utf-8") as f:
                self.assertEqual(f.read(), build_site.read_source("spec.md"))
        self.assertIn("<a href='spec.md'>markdown source</a>", self.pages["spec/index.html"])
        self.assertNotIn("<metadata", build_site.read_source("logo.svg"))


class RegistryInTheSite(unittest.TestCase):
    def test_registry_page_links_home_and_to_the_specification(self):
        import demo
        with tempfile.TemporaryDirectory() as tmp:
            demo.build(os.path.join(tmp, "registry"))
            with open(os.path.join(tmp, "registry", "index.html"), encoding="utf-8") as f:
                page = f.read()
        self.assertIn("<a class=mark-top href='../'", page)
        self.assertIn("<a href='../spec/'>specification</a>", page)
        self.assertIn("<a href='../terminal/'>write an entry</a>", page)


if __name__ == "__main__":
    unittest.main()
