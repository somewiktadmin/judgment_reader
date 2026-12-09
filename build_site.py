#!/usr/bin/env python3
"""Judgment Protocol site: the static pages.

Writes the pages that are not the registry into one folder:

    /                 home: one paragraph, three links, one line of status
    /spec/            the specification, served as written (site_src/spec.md)
    /archive/v1.2/    the November 2025 text, whole, under its dated note
                      (site_src/archive_v1_2.md)
    /terminal/        how to write an entry, until the terminal is a page

The reader then writes the registry into <out>/registry/. Every page uses the
registry page's own stylesheet, so the site has one look, and makes no request
to any other host: no web fonts, no analytics, no scripts.

The two long pages are documents. Their words are never changed here: the
converter below knows only the few marks those two files use, and leaves
everything else, a single asterisk included, exactly as written.

Python standard library only.

Copyright (C) 2026 Susarb LLC
License: GNU AGPL v3 (see LICENSE).
"""
import shutil
import argparse
import html
import math
import os
import re

import reader  # the stylesheet, the mark and the do-not-index switch live there

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "site_src")
REPO = "https://github.com/somewiktadmin/judgment_reader"

EXTRA_CSS = """
.prose>*{max-width:44rem}
.prose h1{font-size:clamp(1.9rem,5vw,2.6rem)}
.prose h2{margin:2.8rem 0 .6rem}
.prose h3{font-weight:600;font-size:1.15rem;margin:2.2rem 0 .5rem}
.prose h4{font-weight:600;font-size:1rem;margin:1.6rem 0 .4rem}
.prose p{margin:.85rem 0}
.prose ul,.prose ol{margin:.85rem 0;padding-left:1.4rem}
.prose li{margin:.3rem 0}
.prose pre{font:.8rem/1.55 "SFMono-Regular",ui-monospace,Menlo,monospace;margin:1rem 0}
.prose hr.break{border:0;border-top:1px solid var(--line);margin:2.6rem 0}
.toc{margin:1.6rem 0 0;padding:.9rem 1.1rem;background:var(--panel);border-radius:6px;font-size:.92rem}
.toc ol{margin:0;padding-left:1.3rem;columns:2;column-gap:2rem}
.note{margin:1.6rem 0 0;padding:.4rem 1.1rem;background:var(--panel);border-left:3px solid var(--accent);
border-radius:0 6px 6px 0}
.three{display:flex;flex-wrap:wrap;gap:.4rem 1.6rem;font-size:1.15rem;font-weight:600;margin:1.6rem 0 0}
.status-line{color:var(--soft);font-size:.9rem;margin:1.4rem 0 0;max-width:34rem}
.toc .src{margin:.7rem 0 0}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
@media(max-width:560px){.toc ol{columns:1}}
"""


# markdown, as little of it as the two documents need

def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def inline(text):
    """Escape the text, then turn `code`, **bold**, [text](url) and a bare
    https address into their HTML. Nothing else is touched."""
    held = []

    def hold(markup):
        held.append(markup)
        return "\x00%d\x00" % (len(held) - 1)

    text = re.sub(r"`([^`]+)`", lambda m: hold("<code>%s</code>" % html.escape(m.group(1))), text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
                  lambda m: hold("<a href='%s'>%s</a>" % (html.escape(m.group(2), quote=True),
                                                         html.escape(m.group(1)))), text)

    def bare(m):
        url = m.group(0)
        tail = ""
        while url and url[-1] in ".,;:)":
            url, tail = url[:-1], url[-1] + tail
        return hold("<a href='%s'>%s</a>" % (html.escape(url, quote=True), html.escape(url))) + tail

    text = re.sub(r"https?://[^\s<>]+", bare, text)
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    return re.sub("\x00(\\d+)\x00", lambda m: held[int(m.group(1))], text)


def to_html(md):
    """Return (html, headings) for the marks the two documents use: # headings,
    paragraphs, a line break where a line ends in two spaces, - lists,
    1. 2. 3. lists, ``` blocks and --- rules. headings is a list of
    (level, text, id)."""
    out, headings, seen = [], [], {}
    lines = md.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            out.append("<pre>%s</pre>" % html.escape("\n".join(code)))
            continue
        if not line.strip():
            i += 1
            continue
        m = re.match(r"^(#{1,6}) (.+?)\s*$", line)
        if m:
            level, text = len(m.group(1)), m.group(2)
            ident = slug(text) or "section"
            seen[ident] = seen.get(ident, 0) + 1
            if seen[ident] > 1:
                ident += "-%d" % seen[ident]
            headings.append((level, text, ident))
            out.append("<h%d id='%s'>%s</h%d>" % (level, ident, inline(text), level))
            i += 1
            continue
        if re.match(r"^-{3,}\s*$", line):
            out.append("<hr class=break>")
            i += 1
            continue
        block = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,6}) ", lines[i]) \
                and not lines[i].strip().startswith("```") and not re.match(r"^-{3,}\s*$", lines[i]):
            block.append(lines[i])
            i += 1
        if all(b.startswith("- ") for b in block):
            out.append("<ul>%s</ul>" % "".join("<li>%s</li>" % inline(b[2:].rstrip()) for b in block))
            continue
        numbers = [re.match(r"^(\d+)\. (.*)$", b) for b in block]
        if len(block) > 1 and all(numbers) and \
                [int(n.group(1)) for n in numbers] == list(range(1, len(block) + 1)):
            out.append("<ol>%s</ol>" % "".join("<li>%s</li>" % inline(n.group(2).rstrip())
                                               for n in numbers))
            continue
        parts = []
        for k, b in enumerate(block):
            last = k == len(block) - 1
            parts.append(inline(b.rstrip()) + ("" if last else ("<br>" if b.endswith("  ") else " ")))
        out.append("<p>%s</p>" % "".join(parts))
    return "\n".join(out), headings


# pages

def shell(title, body, depth, prose=False, css="", tail="", noindex=None):
    """One page. depth is how many folders below the site's top the page sits,
    so that every link is relative and the site works at any address."""
    up = "../" * depth or "./"
    nav = ("<nav class=site><a href='%sspec/'>specification</a>"
           "<a href='%sregistry/'>registry</a>"
           "<a href='%sterminal/'>write an entry</a></nav>" % (up, up, up))
    return ("<!doctype html><html lang=en><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>%s</title><link rel=icon type='image/svg+xml' href='%sfavicon.svg'>%s"
            "<style>%s%s</style><main%s>"
            "<a class=mark-top href='%s'>%s</a>%s"
            "%s"
            "<footer>judgment protocol. reader, registry and terminal source: "
            "<a href='%s'>github.com/somewiktadmin/judgment_reader</a>, "
            "copyright 2026 susarb llc, gnu agpl v3</footer></main></html>\n" % (
                html.escape(title), up,
                "<meta name=robots content='noindex, nofollow'>"
                if (reader.NOINDEX if noindex is None else noindex) else "",
                reader.PAGE_CSS, EXTRA_CSS + css, " class=prose" if prose else "",
                up, reader.LOGO_IMG % up, nav, body, REPO)).replace(
                    "</main></html>", "</main>%s</html>" % tail)


def home():
    return shell("judgment protocol", (
        "<h1 class=sr>judgment protocol</h1><hr class=rule>"
        "<p class=lede>a plain-text convention for publishing a judgment with your name, "
        "your reasoning and the time you made it. you publish on your own site. this site "
        "holds the specification, a list of who is publishing, and a reader that shows what "
        "they published.</p>"
        "<p class=three><a href='spec/'>specification</a><a href='registry/'>registry</a>"
        "<a href='terminal/'>write an entry</a></p>"
        "<p class=status-line>specification 2.0. one registry. no accounts. no official scorer. "
        "nothing is uploaded here.</p>"), 0)


def read_source(name):
    with open(os.path.join(SRC, name), encoding="utf-8") as f:
        return f.read()


def spec():
    body, headings = to_html(read_source("spec.md"))
    # a short list of its sections at the top, for jumping
    toc = ("<nav class=toc aria-label=sections><ol>%s</ol>"
           "<p class=src><a href='spec.md'>markdown source</a></p></nav>") % "".join(
        "<li><a href='#%s'>%s</a></li>" % (ident, inline(re.sub(r"^\d+\.\s*", "", text)))
        for level, text, ident in headings if level == 3 and re.match(r"^\d+\. ", text))
    body = body.replace("</h1>", "</h1><hr class=rule>" + toc, 1)
    return shell("the judgment protocol: specification v2.0", body, 1, prose=True)


def archive():
    note, _, text = read_source("archive_v1_2.md").partition("\n---\n")
    note_html, _ = to_html(note)
    text_html, _ = to_html(text)
    return shell("beier protocol specification v1.2, archived",
                 "<div class=note>%s</div>%s" % (note_html, text_html), 2, prose=True)


def terminal():
    return shell("write an entry", (
        "<h1>write an entry</h1><hr class=rule>"
        "<p class=lede>the terminal helps one person write one correct entry. it asks for each "
        "field, refuses an entry the reader would not accept, and gives you the text and its "
        "hash to paste on your own page. nothing is uploaded here.</p>"
        "<p>for now the terminal runs on your own computer.</p>"
        "<ol><li>install python 3, if you do not have it.</li>"
        "<li>download the reader's source from <a href='%s'>github.com/somewiktadmin/"
        "judgment_reader</a> and unzip it.</li>"
        "<li>in that folder, run <code>python terminal.py</code>.</li>"
        "<li>paste what it gives you on your own page, between the markers, and save the page "
        "at <a href='https://web.archive.org/save'>web.archive.org/save</a> within 24 hours.</li>"
        "</ol>"
        "<p>the format itself is in the <a href='../spec/'>specification</a>. an entry can also "
        "be written by hand.</p>") % REPO, 1, prose=True)


FORM_CSS = """
[hidden]{display:none!important}
form.terminal{display:flex;flex-direction:column;gap:1.15rem;margin:1.8rem 0 0}
.field{display:grid;grid-template-columns:7rem minmax(0,1fr);gap:.3rem .9rem;align-items:start}
.field>label{font-weight:600;font-size:.95rem;padding-top:.45rem}
.field>textarea,.field>input,.field>select,.field>.pair,.field>.tip,.field>.why{grid-column:2}
.prose .tip,.prose .why{color:var(--soft);font-size:.82rem;margin:0}
.prose .more{margin:0;display:flex;flex-wrap:wrap;gap:.7rem}
input[type=text],select,textarea{font:inherit;font-size:.95rem;color:var(--fg);background:var(--bg);
border:1px solid var(--edge);border-radius:6px;padding:.45rem .6rem;width:100%;min-width:0}
textarea{resize:vertical;line-height:1.45}
select{width:auto;max-width:100%}
.pair{display:flex;flex-wrap:wrap;gap:.6rem}.pair input{flex:1 1 12rem;width:auto}
input:disabled,select:disabled,textarea:disabled{background:var(--panel);color:var(--soft)}
input:focus-visible,select:focus-visible,textarea:focus-visible,button:focus-visible,pre:focus-visible{
outline:2px solid var(--accent);outline-offset:2px}
button{font:inherit;font-weight:600;font-size:.95rem;background:var(--fg);color:var(--bg);
border:1.5px solid var(--fg);border-radius:6px;padding:.5rem 1.3rem;cursor:pointer}
button.ghost{background:transparent;color:var(--fg)}
.prose .actions{display:flex;flex-wrap:wrap;gap:.7rem;align-items:center;margin:.3rem 0 0}
#optional{border-top:1px solid var(--line);padding-top:.9rem;margin-top:.2rem}
#optional .field{margin-top:1.1rem}
#problems .status{margin:0}
#problems ul{margin:.6rem 0 0;padding-left:1.2rem}
#state{margin:1.1rem 0 0;color:var(--soft);font-size:.95rem}
#result,#preview{margin-top:2.6rem;padding-top:.4rem;border-top:1px solid var(--line)}
.prose .band{margin:.9rem 0;padding:.45rem .9rem;border:1.5px solid var(--line);border-radius:6px;
color:var(--soft);font-size:.88rem;font-weight:600}
.struck .band{background:var(--fg);border-color:var(--fg);color:var(--bg)}
pre.unpublished{color:var(--soft)}
button:disabled{opacity:.35;cursor:not-allowed}
.waiting code{opacity:.6}
@media(max-width:560px){.field{grid-template-columns:1fr;gap:.2rem}
.field>label{padding-top:0}
.field>textarea,.field>input,.field>select,.field>.pair,.field>.tip,.field>.why{grid-column:1}}
"""


def terminal_draft():
    """The terminal as a page, in progress, at an address nothing links to.
    Its rules are site_src/terminal/rules.js, which must pass tests/vectors.json
    exactly as reader.py does. Always asks not to be indexed."""
    form = read_source(os.path.join("terminal", "form.html"))
    script = "<script>%s\n%s</script>" % (read_source(os.path.join("terminal", "rules.js")),
                                          read_source(os.path.join("terminal", "page.js")))
    assert "</script" not in script[8:-9].lower()
    return shell("write an entry (draft)", form, 1, prose=True, css=FORM_CSS, tail=script,
                 noindex=True)


DRAWN_CSS = """
form.terminal .gem{max-width:40rem;margin:.4rem 0 0}
.gem .filled .pre{fill:var(--fg)}
.gem .core .lab{font-size:15px}
dialog.pop{border:1px solid var(--edge);border-radius:12px;padding:1.5rem 1.6rem 1.4rem;
width:min(34rem,92vw);background:var(--bg);color:var(--fg)}
dialog.pop::backdrop{background:rgba(0,0,0,.45)}
.pop .field{display:block}
.pop .field>label{display:block;font-size:1.35rem;font-weight:600;padding:0;margin:0 0 .7rem}
.pop .field>*+*{margin-top:.5rem}
.pop textarea{min-height:5.5rem}
.pop .actions{margin-top:1.2rem}
.pop #optional{border:0;padding:0;margin:0}
.pop #optional>summary{font-size:1.35rem;font-weight:600;color:var(--fg);list-style:none;cursor:default;
pointer-events:none;margin:0 0 .4rem}
.pop #optional .field>label{font-size:.95rem;margin:1rem 0 .3rem}
"""


def drawing():
    """The registry's own drawing of a record, empty, for the second layout:
    the same geometry (reader.RING_ANGLES and RING_TEXT), with a place under
    each name for what was typed. drawing.js fills it in."""
    def corner(d):
        return "%.1f,%.1f" % (200 * math.cos(math.radians(d)), 200 * math.sin(math.radians(d)))

    out = ["<svg class=gem viewBox='-420 -240 840 524' role=group aria-label='nucleus and six facets'>",
           "<polygon class=rim points='%s'/>" % " ".join(corner(d) for d in range(30, 390, 60))]
    for name, deg, (anchor, x, y) in zip(reader.FACET_RING, reader.RING_ANGLES, reader.RING_TEXT):
        left = x - 232 if anchor == "end" else x - 34
        top = y - 50 if y > 100 else y - 30
        tall = 76 if abs(y) < 100 else 96
        tall += 24 * max(0, len(reader.GLOSS_LINES.get(name, ())) - 2)
        a, b = corner(deg - 30).split(","), corner(deg + 30).split(",")
        gloss = reader.GLOSS_LINES.get(name, (reader.GLOSS[name],))
        out.append(
            "<g class='part facet' role=button tabindex=0 aria-label='%s' data-part=%s data-gloss='%s'>"
            "<polygon class=hit points='0,0 %s %s'/><rect class=hit x=%d y=%d width=266 height=%d />"
            "<line class=side x1=%s y1=%s x2=%s y2=%s />"
            "<text class=lab text-anchor=%s x=%d y=%d>%s<tspan class=dot dy=-6 id=dot-%s></tspan></text>"
            "<text class=pre text-anchor=%s x=%d y=%d id=v-%s-0></text>"
            "<text class=pre text-anchor=%s x=%d y=%d id=v-%s-1></text>"
            "<text class=pre text-anchor=%s x=%d y=%d id=v-%s-2></text></g>" % (
                name, name, html.escape("|".join(gloss), quote=True),
                corner(deg - 30), corner(deg + 30), left, top, tall, a[0], a[1], b[0], b[1],
                anchor, x, y, name.capitalize(), name,
                anchor, x, y + 34, name, anchor, x, y + 58, name, anchor, x, y + 82, name))
    out.append(
        "<g class='part core' role=button tabindex=0 aria-label=nucleus data-part=nucleus>"
        "<circle class=hit r=104 /><circle class=disc r=80 />%s"
        "<text class=pre text-anchor=middle x=0 y=58>the Nucleus"
        "<tspan class=dot dy=-6 id=dot-nucleus></tspan></text></g></svg>" % "".join(
            "<text class=lab text-anchor=middle x=0 y=0 id=n-%d></text>" % i for i in range(3)))
    return "".join(out)


def terminal_draft_2():
    """The second layout under test: the same fields, rules, strike, publish and
    preview as terminal_draft(), filled in on the record's own drawing, one
    centered popup for each part."""
    form = read_source(os.path.join("terminal", "form.html"))
    was = ("one entry, written on your own machine. nothing you type leaves this page")
    assert form.count(was) == 1
    form = form.replace(was, "one entry, written on your own machine. select the nucleus or any facet "
                             "to fill it in. nothing you type leaves this page")
    opening = "<form id=terminal class=terminal novalidate autocomplete=off>"
    assert form.count(opening) == 1
    form = form.replace(opening, opening + drawing())
    more = "<p class=more>"
    assert form.count(more) == 1
    form = form.replace(more, more + "<button type=button id=open-more class=ghost>"
                                     "optional lines</button>")
    script = "<script>%s\n%s\n%s</script>" % tuple(
        read_source(os.path.join("terminal", name)) for name in ("rules.js", "page.js", "drawing.js"))
    assert "</script" not in script[8:-9].lower()
    return shell("write an entry (draft 2)", form, 1, prose=True, css=FORM_CSS + DRAWN_CSS,
                 tail=script, noindex=True)


def build(out_dir):
    pages = {"index.html": home(), "spec/index.html": spec(),
             "archive/v1.2/index.html": archive(), "terminal/index.html": terminal(),
             "terminal-draft/index.html": terminal_draft(),
             "terminal-draft-2/index.html": terminal_draft_2()}
    for path, page in pages.items():
        full = os.path.join(out_dir, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(page)
    with open(os.path.join(out_dir, "favicon.svg"), "w", encoding="utf-8") as f:
        f.write(reader.favicon())
    # the header logo, and the specification's Markdown source beside its page
    shutil.copyfile(os.path.join(SRC, "logo.svg"), os.path.join(out_dir, "logo.svg"))
    shutil.copyfile(os.path.join(SRC, "spec.md"), os.path.join(out_dir, "spec", "spec.md"))
    return sorted(pages)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write the static pages of the Judgment Protocol site")
    ap.add_argument("--out", default="site")
    args = ap.parse_args(argv)
    for path in build(args.out):
        print(os.path.join(args.out, path))


if __name__ == "__main__":
    main()
