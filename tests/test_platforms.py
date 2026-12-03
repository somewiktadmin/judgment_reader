"""The same entry as different hosts lay it out. Each layout below copies the
markup a platform wraps a post in (made-up pages, no one's real content).

Every layout is found, conforms, and gives the test vector's hash under the
section 8 rule, except the one where a straight quote was turned curly: that
changes the hash, by ruling.
"""
import html
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import reader

LINES = ["struck: 2026-12-02 22:00 UTC", "transmitted: 2026-12-02 22:01 UTC",
         "identity: Jane Smith+0000-0002-1825-0097", "nucleus: 100 IBM at $180, a buy.",
         "input: two quarters of public filings",
         "method: reading of the filings against the company's stated margins",
         "scaling: inapplicable", "transmit: public", "output: Margins rose in both quarters."]
VECTOR = "d9aba5bd693475da98215a0a8be760b1958375c8e7b88ed912a2dfbaef76442f"
E = ["#JudgmentTensor"] + LINES + ["#JudgmentTensorEnd"]
CURLY = [l.replace("'", "’") for l in E]
esc = html.escape


def joined(sep, lines=E):
    return sep.join(esc(l) for l in lines)


LAYOUTS = {
    "neocities pre": "<html><body><h1>my judgments</h1><pre>\n%s\n</pre></body></html>" % esc("\n".join(E)),
    "neocities p per line": "<html><body>%s</body></html>" % "".join("<p>%s</p>\n" % esc(l) for l in E),
    "carrd one block": "<body><div class='text-component'><span class='p'>%s</span></div></body>" % joined("<br />"),
    "carrd span.p per line": "<body><div class='text-component'>%s</div></body>" % "".join(
        "<span class='p'>%s</span>" % esc(l) for l in E),
    "wordpress paragraph, curly quote": "<body><div class='entry-content'><p>%s</p></div></body>" % joined("<br />\n", CURLY),
    "wordpress preformatted": "<body><div class='entry-content'><pre class='wp-block-preformatted'>%s</pre></div></body>" % esc("\n".join(E)),
    "blogger div per line": "<body><div class='post-body entry-content'>%s</div></body>" % "".join(
        "<div>%s</div>" % esc(l) for l in E),
    "blogger br and nbsp": "<body><div class='post-body entry-content'>%s</div></body>" % "<br />".join(
        esc(l).replace(": ", ":&nbsp;", 1) for l in E),
    "smf post": "<body><div class='post'><div class='inner' id='msg_12'>%s</div></div></body>" % joined("<br>"),
    "forumotion post": "<body><div class='postbody'><div class='content clearfix'><div>%s</div></div></div></body>" % joined("<br />"),
    "proboards post": "<body><table><tr><td class='content'><div class='message'>%s</div></td></tr></table></body>" % joined("<br>"),
    "forumer post": "<body><div class='post-content'>%s</div></body>" % joined("<br/>"),
    "forum double spaced": "<body><div class='message'>%s</div></body>" % joined("<br><br>"),
    "marker as hashtag link": "<body><div class='message'><a href='/tag/JudgmentTensor'>#JudgmentTensor</a><br>%s<br>"
                              "<a href='/tag/JudgmentTensorEnd'>#JudgmentTensorEnd</a></div></body>" % joined("<br>", LINES),
}
CURLED = "wordpress paragraph, curly quote"


class Platforms(unittest.TestCase):
    def read(self, name):
        found, _ = reader.extract(reader.to_text(LAYOUTS[name].encode("utf-8"), "text/html"))
        self.assertEqual(len(found), 1, "%s: entry not found" % name)
        return found[0]

    def test_every_layout_is_found_and_conforms(self):
        for name in LAYOUTS:
            e = self.read(name)
            v = reader.validate(e["raw"], "page", e["terminated"], e["notes"])
            self.assertTrue(v["conforming"], "%s: %s" % (name, v["errors"]))
            self.assertEqual(v["struck"], "2026-12-02T22:00Z", name)

    def test_every_layout_gives_the_vector_hash(self):
        for name in sorted(set(LAYOUTS) - {CURLED}):
            self.assertEqual(reader.entry_hash(self.read(name)["raw"]), VECTOR, name)

    def test_blogger_keeps_a_vertical_tab_as_a_reference(self):
        # seen live on blogspot.com, 2 December 2026: a pasted vertical tab is
        # served as &#11; and must come through as the character itself
        page = "<body><div class='BLOG_html_snippet'><pre>a: paced it off...&#11; then&#xB;&#9;&#65;</pre></div></body>"
        self.assertIn("off...\x0b then\x0b\tA", reader.to_text(page.encode("utf-8"), "text/html"))

    def test_entry_pasted_into_html_with_no_line_breaks(self):
        # seen live on neocities.org, 3 December 2026: the entry pasted bare
        # into the page, so HTML runs every field onto one line
        page = "<body><h1>hi</h1>\n%s\n<p>more</p></body>" % esc("\n".join(E))
        found, _ = reader.extract(reader.to_text(page.encode("utf-8"), "text/html"))
        self.assertEqual(len(found), 1)
        v = reader.validate(found[0]["raw"], "page", found[0]["terminated"], found[0]["notes"])
        self.assertFalse(v["conforming"])
        self.assertEqual(len(v["errors"]), 1, v["errors"])
        self.assertIn("run together on one line", v["errors"][0])
        self.assertIn("<pre>", v["errors"][0])

    def test_curly_quote_changes_the_hash(self):
        self.assertNotEqual(reader.entry_hash(self.read(CURLED)["raw"]), VECTOR)


if __name__ == "__main__":
    unittest.main()
