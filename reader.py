#!/usr/bin/env python3
"""Judgment Protocol reader, prototype v0.1.

For each approved participant: fetch their registered page, extract every entry
between the markers, validate it against the v2.0 field list (non-conforming
entries are kept and shown, never dropped), hash it, store it in SQLite (changed
entries keep both versions), and write a static registry page plus one JSON
export with its own hash beside it.

No ranking, no reputation number, no badge. Scores appear only as what they
are: entries that link to other entries, shown beside the entry they link to.

Python standard library only.

Copyright (C) 2026 Susarb LLC
License: GNU AGPL v3 (see LICENSE).
"""
import argparse
import datetime as dt
import difflib
import hashlib
import html
import json
import math
import os
import re
import sqlite3
import sys
import textwrap
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser

READER_VERSION = "0.5.09"
USER_AGENT = "JudgmentProtocolReader/0.1 (+https://judgmentprotocol.org)"
MAX_BYTES = 2_000_000
TIMEOUT = 20

REQUIRED = ("struck", "transmitted", "identity", "nucleus")
FACETS = ("input", "method", "scaling", "transmit", "output")
OPTIONAL = ("links", "data", "seq", "engagement", "substrate")
KNOWN = REQUIRED + FACETS + OPTIONAL
REASONS = ("inapplicable", "unknown", "withheld", "default")
ENGAGEMENT = ("glance", "hours", "days", "weeks", "months")
SUBSTRATE = ("person", "human", "model", "hybrid")  # human = person
TRANSMIT = ("public", "private", "group: <name>", "delayed-public: <date or duration>")
RELATIONS = ("builds-on", "endorses", "refutes", "references")
PREC_RANK = {"minute": 0, "second": 1, "centisecond": 2}


# text 

BLOCK = {"p", "div", "br", "li", "ul", "ol", "pre", "h1", "h2", "h3", "h4",
         "h5", "h6", "tr", "table", "section", "article", "header", "footer",
         "blockquote", "hr", "td", "th", "dd", "dt", "dl"}


class _TextExtractor(HTMLParser):
    """HTML to text, with a line break at every block boundary."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0
        self.pre = 0
        self.spans = []   # for each open <span>: is it a paragraph (Carrd's span.p)?

    def handle_starttag(self, tag, attrs):
        if tag == "span":
            # Carrd writes each paragraph as <span class="p">, so it breaks the line.
            para = "p" in (dict(attrs).get("class") or "").split()
            self.spans.append(para)
            if para:
                self.out.append("\n")
        elif tag in ("script", "style"):
            self.skip += 1
        elif tag == "pre":
            self.pre += 1
            self.out.append("\n")
        elif tag in BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag == "span":
            if self.spans and self.spans.pop():
                self.out.append("\n")
        elif tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif tag == "pre":
            self.pre = max(0, self.pre - 1)
            self.out.append("\n")
        elif tag in BLOCK:
            self.out.append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag in BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self.skip:
            return
        self.out.append(data if self.pre else re.sub(r"\s+", " ", data))


def looks_like_html(body_text, content_type):
    if content_type and "html" in content_type.lower():
        return True
    if content_type and content_type.lower().startswith("text/plain"):
        return False
    head = body_text[:2000].lower()
    return "<html" in head or "<body" in head or "<p>" in head or "<div" in head


CONTROL_REF = re.compile(r"&#(?:[xX]([0-9a-fA-F]{1,2})|([0-9]{1,2}));")


def _control_char(m):
    n = int(m.group(1), 16) if m.group(1) else int(m.group(2))
    return chr(n) if n in (11, 12) or 14 <= n <= 31 or 1 <= n <= 8 else m.group(0)


def to_text(body, content_type=None):
    text = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else body
    if looks_like_html(text, content_type):
        parser = _TextExtractor()
        # Python's HTML parser throws away a numeric reference to a control
        # character such as &#11; (vertical tab), where a browser keeps the
        # character. Blogger writes a pasted vertical tab exactly that way, so
        # put the character in before parsing and lose nothing the page has.
        text = CONTROL_REF.sub(_control_char, text)
        parser.feed(text)
        parser.close()
        text = "".join(parser.out)
    return text


# entries 

TOKEN = re.compile(r"#(beier|judgement|judgment)tensor(end)?(?![A-Za-z0-9_])", re.I)
# Old-style wrapper: the same tag opens and closes, and it only counts when it
# stands alone on its line, so a hashtag inside a sentence or footer is ignored.
OLD_TOKEN = re.compile(r"^[ \t]*(#(?:beier|judgement|judgment)protocol)[ \t]*$", re.I | re.M)
FIELD_LINE = re.compile(r"^[ \t]*[A-Za-z][A-Za-z0-9 _\-]{0,39}:", re.M)


def extract(text):
    """Return (entries, page_warnings). Each entry: raw text, terminated, notes."""
    entries, warnings, cur = [], [], None

    def close(cur, end_offset, terminated, note=None):
        notes = []   # every earlier marker and wrapper is accepted without comment
        if note:
            notes.append(note)
        entries.append({"raw": text[cur["start"]:end_offset],
                        "terminated": terminated, "notes": notes,
                        "family": cur["family"]})

    tokens = [(m.start(), m.end(), "tensor", m) for m in TOKEN.finditer(text)]
    tokens += [(m.start(1), m.end(1), "old", m) for m in OLD_TOKEN.finditer(text)]
    for start, end, style, m in sorted(tokens, key=lambda t: t[0]):
        if style == "old":
            if cur is None:
                cur = {"family": "old", "old": m.group(1), "start": end}
            elif cur.get("old"):
                close(cur, start, True)
                cur = None
            # inside a #...Tensor entry an old tag on its own line is just text
            continue
        family, is_end = m.group(1).lower(), bool(m.group(2))
        if not is_end:
            if cur is not None:
                close(cur, start, False,
                      "unterminated: another entry started before this one ended")
            cur = {"family": family, "start": end}
        elif cur is None:
            warnings.append("end marker with no open entry at offset %d" % start)
        else:
            # Both marker names are accepted in any pairing, without comment.
            close(cur, start, True)
            cur = None
    if cur is not None:
        if cur.get("old") and not FIELD_LINE.search(text[cur["start"]:]):
            warnings.append("lone %s with no fields after it; ignored" % cur["old"])
        else:
            close(cur, len(text), False, "unterminated: no end marker before end of page")
    return entries, warnings


HASH_RULE = "section-8-r5"   # stored with the entries; a change of rule empties the store


def tidy(raw):
    """The layout half of section 8, used to read and to show an entry: line
    endings to LF; non-breaking space, vertical tab and form feed to a space;
    each line trimmed of spaces and tabs; runs of spaces and tabs to one space;
    empty lines dropped; joined with LF, no trailing newline. No character of
    substance is touched, so this is the text as published."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\x0b", " ").replace("\x0c", " ")
    lines = (re.sub(r"[ \t]+", " ", line.strip(" \t")) for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


# Quote-like characters are mapped to their plain ASCII form before hashing,
# never deleted: hosts curl quotes, they do not remove them, and "can't" must
# not hash the same as "cant".
# Each goes to the ASCII character it stands in for (Greg, 4 December 2026).
HASH_QUOTES = {ord(c): "'" for c in "\u2018\u2019\u201a`\u2032\u02bb"}   # curly singles, single low-9, backtick, prime, okina
HASH_QUOTES.update({ord(c): '"' for c in "\u201c\u201d\u201e\u2033"})   # curly doubles, double low-9, double prime
HASH_DASH = re.compile("[\u2010\u2011\u2012\u2013\u2014\u2015\u2212]")


def normalize(raw):
    """Section 8, second ruling, as blessed by Greg on 4 December 2026 with
    step 3 changed from deleting to mapping: the text that is hashed. The
    substance of an entry has to change for its hash to change. In order:
      1. line endings to LF;
      2. non-breaking space, vertical tab and form feed to a space;
      3. every quote-like character to the ASCII character it stands in for:
         curly double quotes, the double low-9 quote and the double prime
         to ", and curly single quotes, the single low-9 quote, the backtick,
         the prime and the okina to '. Straight quotes and the
         apostrophe are already plain. Nothing is deleted, so "can't" is not
         "cant", "he'll" is not "hell" and "won't" is not "wont";
      4. the ellipsis character to three periods; each of seven dashes to a
         hyphen (U+2010 hyphen, U+2011 non-breaking hyphen, U+2012 figure
         dash, U+2013 en dash, U+2014 em dash, U+2015 horizontal bar, U+2212
         minus sign), and a run of hyphens to one; the multiplication sign
         to x. No other dash is touched;
      5. each line trimmed, runs of spaces and tabs to one space, empty lines
         dropped, joined with LF and no trailing newline.

    Everything else passes through untouched, by design. In particular these
    are financially relevant and are never changed, folded or removed:
        ! ? , . ; : [ ] ~ / \\ | { } * & ^ % $ # @ ( ) + = < >
    so 1.5 is not 15, -5% is not 5, 3/4 is not 34 and $180 is not 180. Only
    hyphens collapse; periods as typed are left alone, however many. The trade
    mark, copyright and registered signs, and their typed forms (tm), (c) and
    (r), are left alone too: "(c)" can carry meaning, as in "option (c)". The
    known cost is that an entry containing "(tm)" does not survive a WordPress
    paragraph block, which turns it into the sign. Accents and letters are
    never touched.

    The lists are explicit so that Python and JavaScript cannot disagree. This
    is for hashing only: what is read and shown is tidy(raw)."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = text.translate(HASH_QUOTES)
    text = text.replace("\u2026", "...").replace("\u00d7", "x")
    text = re.sub("-{2,}", "-", HASH_DASH.sub("-", text))
    return tidy(text)


def entry_hash(raw):
    return hashlib.sha256(normalize(raw).encode("utf-8")).hexdigest()


NAME_OK = re.compile(r"^[A-Za-z][A-Za-z0-9 _\-]{0,39}$")


def parse_fields(raw):
    fields, free, stray = {}, [], []
    for line in tidy(raw).split("\n"):
        line = line.strip()
        if not line:
            continue
        if ":" in line:
            name, value = line.split(":", 1)
            if NAME_OK.match(name.strip()):
                key = " ".join(name.lower().split())
                if key in KNOWN:
                    fields.setdefault(key, []).append(value.strip())
                else:
                    free.append([name.strip(), value.strip()])
                continue
        stray.append(line)
    return fields, free, stray


# field checks 

TS = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})"
                r"(?::(\d{2})(?:\.(\d+))?)?\s*(?:UTC|Z)$", re.I)


def date_problem(y, mo, d, h, mi, s):
    """Why these numbers are not a date and time, in the reader's own words, or
    None. Spelled out here so that the terminal page, which is JavaScript, gives
    the same message word for word."""
    if y < 1:
        return "the year must be 0001 or later"
    if not 1 <= mo <= 12:
        return "the month must be 01 to 12"
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    days = (31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[mo - 1]
    if not 1 <= d <= days:
        return "that month has no day %02d" % d
    if h > 23:
        return "the hour must be 00 to 23"
    if mi > 59:
        return "the minute must be 00 to 59"
    if s > 59:
        return "the second must be 00 to 59"
    return None


def parse_ts(value):
    """Return (info, error). info: canon (fragment form), prec, when, note."""
    m = TS.match(value.strip())
    if not m:
        return None, "not a UTC time (YYYY-MM-DD HH:MM[:SS[.CC]] UTC)"
    y, mo, d, h, mi, s, frac = m.groups()
    problem = date_problem(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
    if problem:
        return None, "invalid date or time (%s)" % problem
    when = dt.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
    note, canon = None, "%s-%s-%sT%s:%s" % (y, mo, d, h, mi)
    if s is None:
        prec = "minute"
    elif frac is None:
        prec, canon = "second", canon + ":" + s
    else:
        if len(frac) == 1:
            return None, "centiseconds need exactly two digits"
        prec, cs = "centisecond", frac[:2]
        canon = "%s:%s.%s" % (canon, s, cs)
        when = when.replace(microsecond=int(cs) * 10000)
        if len(frac) > 2:
            note = "digits finer than a centisecond were truncated"
    return {"canon": canon + "Z", "prec": prec, "when": when, "note": note}, None


def truncate(when, prec):
    if prec == "minute":
        return when.replace(second=0, microsecond=0)
    if prec == "second":
        return when.replace(microsecond=0)
    return when


def orcid_ok(orcid):
    digits = orcid.replace("-", "").upper()
    total = 0
    for ch in digits[:-1]:
        total = (total + int(ch)) * 2
    result = (12 - total % 11) % 11
    return digits[-1] == ("X" if result == 10 else str(result))


def name_tokens(name):
    return set(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", name).lower()))


def names_agree(a, b):
    """True when two spellings of a name plausibly mean the same person:
    same words in any order, or one a subset of the other (a dropped middle name)."""
    ta, tb = name_tokens(a), name_tokens(b)
    return bool(ta and tb) and (ta <= tb or tb <= ta)


def orcid_name(orcid):
    """Public name on the ORCID record, or None (private, not found, offline)."""
    try:
        req = urllib.request.Request("https://pub.orcid.org/v3.0/%s/person" % orcid,
                                     headers={"User-Agent": USER_AGENT,
                                              "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            name = (json.loads(resp.read().decode("utf-8")) or {}).get("name") or {}
    except Exception:
        return None

    def val(key):
        return ((name.get(key) or {}).get("value") or "").strip()

    return val("credit-name") or " ".join(x for x in (val("given-names"),
                                                      val("family-name")) if x) or None


def _orcid_identity(name, orcid, notes, display, lookup):
    official = lookup(orcid) if lookup else None
    if not name:
        if official:
            name = official
            notes.append("identity is a bare ORCID; the name %s comes from orcid.org" % name)
        else:
            notes.append("identity is a bare ORCID and no name could be found for it")
    elif official and not names_agree(name, official):
        notes.append("name mismatch: the entry says %s, orcid.org lists %s for this ORCID"
                     % (name, official))
    ident = {"form": "orcid", "name": name, "orcid": orcid, "key": "orcid:" + orcid,
             "display": display or ("%s+%s" % (name, orcid) if name else orcid)}
    if notes:
        ident["notes"] = notes
    return ident


ORCID_RE = r"\d{4}-\d{4}-\d{4}-\d{3}[\dXx]"


def parse_identity(value, participant=None, lookup=None):
    """Return (identity, error). identity may carry 'notes' for forgiven forms.

    participant is the registry row the page belongs to; it supplies the name
    when the entry gives its own bare ORCID. lookup, if given, is a function
    ORCID -> public name at orcid.org (or None); it fills a name that is still
    missing and lets a written name be compared with the ORCID record."""
    v = value.strip()
    m = re.match(r"^anonymous\s*\(\s*institution\s*:\s*(.+?)\s*\)$", v, re.I)
    if m:
        return {"form": "anonymous", "institution": m.group(1),
                "key": "anonymous:" + m.group(1).lower(), "display": v}, None
    m = re.match(r"^(.+?)\s*\+\s*(%s)$" % ORCID_RE, v)
    if m:
        orcid = m.group(2).upper()
        if not orcid_ok(orcid):
            return None, "ORCID %s fails its checksum" % orcid
        return _orcid_identity(m.group(1), orcid, [], v, lookup), None
    m = re.match(r"^(.+?)\s*\(\s*institution\s*:\s*(.+)\s*\)$", v, re.I)
    if m:
        return {"form": "pseudonym", "institution": m.group(2).strip(),
                "key": "key:%s@%s" % (m.group(1).strip().lower(),
                                      m.group(2).strip().lower()),
                "display": v}, None
    found = re.findall(r"(?<![\d-])%s(?![\d-])" % ORCID_RE, v)
    if len(found) == 1:
        # Forgiven forms: a bare ORCID, or a name and an ORCID written some
        # other way than Name+ORCID.
        orcid = found[0].upper()
        if not orcid_ok(orcid):
            return None, "ORCID %s fails its checksum" % orcid
        rest = v.replace(found[0], " ")
        rest = re.sub(r"(?i)https?://orcid\.org/?|\borcid\b", " ", rest)
        name = re.sub(r"\s+", " ", rest.strip(" \t+,;:|/()[]<>-")).strip()
        notes = []
        if name:
            notes.append("identity read as %s+%s; the standard form is Name+ORCID"
                         % (name, orcid))
        elif participant and str(participant.get("orcid", "")).upper() == orcid \
                and participant.get("name"):
            name = participant["name"]
            notes.append("identity is a bare ORCID; the name %s comes from the "
                         "registry row for this page" % name)
        return _orcid_identity(name or None, orcid, notes, None, lookup), None
    if v.lower().startswith("anonymous"):
        return None, "anonymous needs an institution: anonymous (institution: X)"
    return None, ("identity not recognised; use Name+ORCID, "
                  "key (institution: X), or anonymous (institution: X)")


def validate(raw, kind="page", terminated=True, notes_in=None, participant=None,
             orcid_lookup=None):
    fields, free, stray = parse_fields(raw)
    errors, notes = [], list(notes_in or [])
    free_names = [n.lower() for n, _ in free]

    if not terminated:
        (errors if kind == "page" else notes).append(
            "end marker missing" + (" (required on a page)" if kind == "page" else ""))

    # Run together: a page that drops the line breaks puts every field on one
    # line. Say that once, and how to fix it, instead of listing each field
    # as missing.
    swallowed = []
    for name, values in list(fields.items()) + [(n, [v]) for n, v in free]:
        inside = [n for n in REQUIRED + FACETS if n != name.lower() and n not in fields
                  and re.search(r"(?<![A-Za-z])%s:(\s|$)" % n, values[0], re.I)]
        if len(inside) >= 2:
            swallowed = inside
            errors.append(
                "the fields are run together on one line: %s all follow '%s:' with no line "
                "break between them. put each field on its own line. on a web page, wrap the "
                "entry in <pre> and </pre>, or end each line with <br>" % (
                    ", ".join("'%s:'" % n for n in inside), name.lower()))
            if name in fields:   # keep the swallowing field's own value, so it is judged fairly
                cut = min(re.search(r"(?<![A-Za-z])%s:(\s|$)" % n, values[0], re.I).start()
                          for n in inside)
                fields[name][0] = values[0][:cut].strip()
            break

    for name in REQUIRED:
        if name in swallowed:
            continue
        if not fields.get(name) or not fields[name][0]:
            hint = difflib.get_close_matches(name, free_names, n=1, cutoff=0.75)
            errors.append("required field '%s:' is missing or empty%s" % (
                name, " (did you mean '%s'?)" % hint[0] if hint else ""))
    for name, values in fields.items():
        if name != "links" and len(values) > 1:
            errors.append("'%s:' appears more than once" % name)

    facets = {}
    for name in FACETS:
        if name in swallowed:
            continue
        if name not in fields:
            hint = difflib.get_close_matches(name, free_names, n=1, cutoff=0.75)
            errors.append("facet '%s:' must be present as a line%s" % (
                name, " (did you mean '%s'?)" % hint[0] if hint else ""))
        elif not fields[name][0]:
            errors.append("facet '%s:' is empty; give a reason (%s)" % (
                name, ", ".join(REASONS)))
        else:
            value = fields[name][0]
            facets[name] = {"value": value,
                            "typed_null": value.lower() in REASONS}
    if "transmit" in facets:
        low = facets["transmit"]["value"].lower()
        if low in ("inapplicable", "unknown", "withheld"):
            errors.append("transmit: '%s' is not allowed here; default is the only reason "
                          "this field admits, and it means public" % facets["transmit"]["value"])
        elif not (low in ("public", "private", "default")
                  or re.match(r"^(group|delayed-public):\s*\S", low)):
            errors.append("transmit: '%s' is not one of %s" % (
                facets["transmit"]["value"], ", ".join(TRANSMIT)))

    stamps = {}
    for name in ("struck", "transmitted"):
        if fields.get(name) and fields[name][0]:
            info, err = parse_ts(fields[name][0])
            if err:
                errors.append("%s: %s" % (name, err))
            else:
                stamps[name] = info
                if info["note"]:
                    notes.append("%s: %s" % (name, info["note"]))
    if "struck" in stamps and "transmitted" in stamps:
        s, t = stamps["struck"], stamps["transmitted"]
        coarse = min(s["prec"], t["prec"], key=PREC_RANK.get)
        if truncate(t["when"], coarse) < truncate(s["when"], coarse):
            errors.append("transmitted is earlier than struck")

    identity = None
    if fields.get("identity") and fields["identity"][0]:
        identity, err = parse_identity(fields["identity"][0], participant, orcid_lookup)
        if err:
            errors.append("identity: " + err)
        elif identity["form"] == "orcid":
            notes.extend(identity.get("notes", []))
            notes.append("ORCID checked for format and checksum only; existence "
                         "and control are not verified")
        else:
            notes.append("institution is a claim and is not verified")

    # engagement: and substrate: are optional (2026bc metadata coordinates).
    # If present with an unrecognised value, note it; never required, never an error.
    for name, allowed in (("engagement", ENGAGEMENT), ("substrate", SUBSTRATE)):
        if name in fields and fields[name][0] and fields[name][0].lower() not in allowed + REASONS:
            notes.append("%s: '%s' is not one of %s" % (
                name, fields[name][0], ", ".join(allowed)))

    seq = 1
    if fields.get("seq"):
        if fields["seq"][0].isdigit() and int(fields["seq"][0]) >= 1:
            seq = int(fields["seq"][0])
        else:
            errors.append("seq: must be a whole number, 1 or more")

    links = []
    for value in fields.get("links", []):
        m = re.match(r"^(%s)\s+(https?://\S+)$" % "|".join(RELATIONS), value, re.I)
        if m:
            links.append({"relation": m.group(1).lower(), "url": m.group(2)})
        else:
            errors.append("links: '%s' must be one of %s, then a URL" % (
                value, ", ".join(RELATIONS)))
    if fields.get("data"):
        d = fields["data"][0]
        if not re.match(r"^(https?://\S+|(doi:)?10\.\d{4,9}/\S+)$", d, re.I):
            errors.append("data: expected a Zenodo DOI or URL")

    for line in stray:
        notes.append("stray text (no field name): " + line[:60])

    key = fragment = None
    if identity and "struck" in stamps:
        key = "%s|%s|%d" % (identity["key"], stamps["struck"]["canon"], seq)
        fragment = stamps["struck"]["canon"] + ("-%d" % seq if seq > 1 else "")

    return {"conforming": not errors, "errors": errors, "notes": notes,
            "fields": fields, "free": free, "facets": facets,
            "identity": identity, "links": links, "seq": seq,
            "struck": stamps["struck"]["canon"] if "struck" in stamps else None,
            "transmitted": stamps["transmitted"]["canon"] if "transmitted" in stamps else None,
            "key": key, "fragment": fragment}


# store 

SCHEMA = """
CREATE TABLE IF NOT EXISTS participants(
  orcid TEXT PRIMARY KEY, name TEXT, url TEXT, kind TEXT, added TEXT,
  status TEXT, last_fetch TEXT, last_result TEXT, entry_set_hash TEXT,
  archive_earliest TEXT, archive_url TEXT);
CREATE TABLE IF NOT EXISTS fetches(
  id INTEGER PRIMARY KEY AUTOINCREMENT, orcid TEXT, fetched_at TEXT,
  http_status INTEGER, content_sha256 TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS entries(
  id INTEGER PRIMARY KEY AUTOINCREMENT, orcid TEXT, page_url TEXT, hash TEXT,
  entry_key TEXT, text TEXT, conforming INTEGER, errors TEXT, notes TEXT,
  parsed TEXT, struck TEXT, fragment TEXT, first_seen TEXT, last_seen TEXT,
  UNIQUE(orcid, hash));
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""


def connect(path):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    # A new hash rule gives every stored entry a new hash, and each would be
    # reported as changed between reads. So the entries are dropped and read afresh.
    row = con.execute("SELECT value FROM meta WHERE key='hash_rule'").fetchone()
    if row is None or row["value"] != HASH_RULE:
        con.execute("DELETE FROM entries")
        con.execute("DELETE FROM fetches")
        con.execute("INSERT INTO meta(key,value) VALUES('hash_rule',?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (HASH_RULE,))
        con.commit()
    return con


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


# fetch 

# People paste whatever is in the address bar. These query tags are added by
# advertising and analytics tools to follow a visit from site to site; they are
# no part of the page's address, and the page is the same without them.
TRACKING_EXACT = {"_gl", "_ga", "_gac", "gclid", "gclsrc", "gbraid", "wbraid", "dclid", "fbclid",
                  "msclkid", "yclid", "twclid", "ttclid", "igshid", "mc_cid", "mc_eid", "mkt_tok",
                  "_hsenc", "_hsmi", "__hssc", "__hstc", "__hsfp", "hsctatracking", "li_fat_id",
                  "oly_enc_id", "oly_anon_id", "vero_id", "vero_conv", "s_cid", "_openstat",
                  "ref_src", "ref_url"}
TRACKING_PREFIX = ("utm_", "_gcl_", "pk_", "mtm_", "hsa_")


def clean_url(url, keep_fragment=False):
    """Return (address, what_was_removed). Strips surrounding space and the
    well-known tracking tags. A page address also loses its #fragment, which
    is never sent to the site and would collide with an entry's own
    #struck-time; a links: target keeps it, because there it names the entry."""
    url = (url or "").strip()
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return url, []
    removed, kept = [], []
    for pair in parts.query.split("&") if parts.query else []:
        name = urllib.parse.unquote_plus(pair.split("=", 1)[0]).lower()
        if name in TRACKING_EXACT or name.startswith(TRACKING_PREFIX):
            removed.append(pair.split("=", 1)[0])
        else:
            kept.append(pair)
    fragment = parts.fragment if keep_fragment else ""
    if parts.fragment and not keep_fragment:
        removed.append("#" + parts.fragment)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path,
                                    "&".join(kept), fragment)), removed


def url_advice(url):
    """A plain sentence when an address is one the reader cannot use, else None."""
    parts = urllib.parse.urlsplit(url)
    host, path = parts.netloc.lower(), parts.path
    if host in ("wordpress.com", "www.wordpress.com") and path.startswith(("/reader", "/read/")):
        return ("this is WordPress.com's Reader view, which the reader is not allowed to fetch. "
                "open the post on your own site and use that address; it has the date in it, "
                "like https://yoursite.wordpress.com/2026/12/03/title/")
    if host in ("wordpress.com", "www.wordpress.com") and path.startswith(("/post/", "/posts/", "/home/", "/view/")):
        return ("this is WordPress.com's editing side, which only you can see. use the address "
                "of the published post on your own site")
    if host.endswith(("blogger.com",)) and "/blog/" in path:
        return ("this is Blogger's editing side, which only you can see. use the address of "
                "the published post, on blogspot.com or your own domain")
    return None


def robots_allow(url, parts, opener=urllib.request.urlopen):
    """Ask the site's robots.txt under the reader's own name. The standard
    library's reader asks as "Python-urllib", which some hosts (Carrd is one)
    refuse outright, and a refusal counts as "keep out": every page on such a
    host was being reported as disallowed when its robots.txt allowed it."""
    rp = urllib.robotparser.RobotFileParser()
    try:
        req = urllib.request.Request("%s://%s/robots.txt" % (parts.scheme, parts.netloc),
                                     headers={"User-Agent": USER_AGENT})
        with opener(req, timeout=TIMEOUT) as resp:
            rp.parse(resp.read(MAX_BYTES).decode("utf-8", "replace").splitlines())
    except urllib.error.HTTPError as exc:
        return exc.code not in (401, 403)   # refused to us by name: stay out. 404 etc: no rules
    except Exception:
        return True                         # no readable robots.txt: proceed
    return rp.can_fetch(USER_AGENT, url)


def fetch(url):
    """Return (http_status, content_type, body, error)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return None, None, None, "only http and https URLs are fetched"
    if not robots_allow(url, parts):
        return None, None, None, "disallowed by robots.txt"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            body = resp.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                return resp.status, None, None, "page larger than %d bytes" % MAX_BYTES
            return resp.status, resp.headers.get("Content-Type"), body, None
    except Exception as exc:
        return None, None, None, "%s: %s" % (type(exc).__name__, exc)


def earliest_capture(url):
    """Earliest Wayback capture of the page: (ISO time, capture URL) or (None, None).

    v0.1 limit: this shows when the PAGE was first captured. It does not show
    that a given entry was on the page at that capture."""
    q = urllib.parse.urlencode({"url": url, "output": "json", "limit": "1",
                                "fl": "timestamp"})
    try:
        req = urllib.request.Request("https://web.archive.org/cdx/search/cdx?" + q,
                                     headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            rows = json.loads(resp.read().decode("utf-8"))
        if len(rows) >= 2:
            ts = rows[1][0]
            iso = "%s-%s-%s %s:%s:%s UTC" % (ts[0:4], ts[4:6], ts[6:8],
                                             ts[8:10], ts[10:12], ts[12:14])
            return iso, "https://web.archive.org/web/%s/%s" % (ts, url)
    except Exception:
        pass
    return None, None


# run 

def run(participants, db_path, out_dir, fetcher=fetch, archive=earliest_capture,
        now=None, orcid_lookup=None):
    """orcid_lookup: ORCID -> public name (see orcid_name), or None to skip lookups."""
    con = connect(db_path)
    lookup = None
    if orcid_lookup:
        seen_names = {}

        def lookup(orcid):  # one request per ORCID per run
            if orcid not in seen_names:
                seen_names[orcid] = orcid_lookup(orcid)
            return seen_names[orcid]
    stamp = now or now_utc()
    for p in participants:
        p["url"], _ = clean_url(p["url"])   # tracking tags and fragments never reach the registry
    for p in participants:
        con.execute(
            "INSERT INTO participants(orcid,name,url,kind,added,status) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(orcid) DO UPDATE SET name=excluded.name,"
            "url=excluded.url,kind=excluded.kind,added=excluded.added,status=excluded.status",
            (p["orcid"], p.get("name", ""), p["url"], p.get("kind", "page"),
             p.get("added", ""), p.get("status", "pending")))
    con.commit()

    for p in participants:
        if p.get("status", "pending") != "approved":
            continue
        status, ctype, body, err = fetcher(p["url"])
        sha = hashlib.sha256(body).hexdigest() if body else None
        con.execute("INSERT INTO fetches(orcid,fetched_at,http_status,content_sha256,error)"
                    " VALUES(?,?,?,?,?)", (p["orcid"], stamp, status, sha, err))
        if err or body is None or (status and status >= 400):
            con.execute("UPDATE participants SET last_fetch=?, last_result=? WHERE orcid=?",
                        (stamp, err or "HTTP %s" % status, p["orcid"]))
            con.commit()
            continue
        found, _warnings = extract(to_text(body, ctype))
        seen = []
        for e in found:
            h = entry_hash(e["raw"])
            seen.append(h)
            v = validate(e["raw"], p.get("kind", "page"), e["terminated"], e["notes"],
                         participant=p, orcid_lookup=lookup)
            row = con.execute("SELECT id FROM entries WHERE orcid=? AND hash=?",
                              (p["orcid"], h)).fetchone()
            if row:
                con.execute("UPDATE entries SET last_seen=? WHERE id=?", (stamp, row["id"]))
            else:
                con.execute(
                    "INSERT INTO entries(orcid,page_url,hash,entry_key,text,conforming,"
                    "errors,notes,parsed,struck,fragment,first_seen,last_seen)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (p["orcid"], p["url"], h, v["key"], tidy(e["raw"]),
                     int(v["conforming"]), json.dumps(v["errors"]), json.dumps(v["notes"]),
                     json.dumps(v, default=str), v["struck"], v["fragment"], stamp, stamp))
        esh = hashlib.sha256("\n".join(sorted(set(seen))).encode()).hexdigest()
        cap_time, cap_url = archive(p["url"])
        con.execute("UPDATE participants SET last_fetch=?, last_result=?, entry_set_hash=?,"
                    " archive_earliest=?, archive_url=? WHERE orcid=?",
                    (stamp, "ok", esh, cap_time, cap_url, p["orcid"]))
        con.commit()
    return publish(con, out_dir, stamp)


# publish 

# Wording of the first is Greg's, 5 December 2026; the second follows it.
IDENTITY_DIFFERS = "identity is not this page's registrant; shown here, not attributed to them."
IDENTITY_UNREAD = ("identity could not be read; shown here, not attributed to "
                   "this page's registrant.")


def norm_url(u):
    s = urllib.parse.urlsplit(u)
    return urllib.parse.urlunsplit((s.scheme.lower(), s.netloc.lower(), s.path,
                                    s.query, s.fragment))


def shared_address(others):
    return ("%s on this page %s the same address: the same strike time and seq. "
            "a link to this address reaches %s." % (
                "1 other entry" if others == 1 else "%d other entries" % others,
                "has" if others == 1 else "have", "both" if others == 1 else "all of them"))


def build_model(con, stamp):
    parts = [dict(r) for r in con.execute(
        "SELECT * FROM participants ORDER BY added, orcid")]
    entries = []
    for r in con.execute("SELECT * FROM entries ORDER BY orcid, struck, hash"):
        d = dict(r)
        d["errors"], d["notes"] = json.loads(d["errors"]), json.loads(d["notes"])
        d["parsed"] = json.loads(d["parsed"])
        d["conforming"] = bool(d["conforming"])
        entries.append(d)

    # Greg's ruling of 4 December 2026: a page that takes comments or replies
    # can carry an entry its owner did not write. An entry whose identity is
    # not the ORCID this page is listed under is kept and shown with a note,
    # and is not attributed to the page's participant. The reader flags; it
    # does not hide and it does not decide.
    for e in entries:
        ident = e["parsed"].get("identity")
        if not ident:
            e["identity_differs"] = True
            e["notes"] = e["notes"] + [IDENTITY_UNREAD]
        elif (ident.get("orcid") or "").upper() != (e["orcid"] or "").upper():
            e["identity_differs"] = True
            e["notes"] = e["notes"] + [IDENTITY_DIFFERS]
        else:
            e["identity_differs"] = False

    by_key = {}
    for e in entries:
        e["changed_versions"] = 0
        if e["entry_key"]:
            by_key.setdefault((e["orcid"], e["entry_key"]), []).append(e)
    for group in by_key.values():
        # versions are kept from different reads; entries all found in one read
        # are not versions of each other (see shares_address below)
        if len({e["last_seen"] for e in group}) > 1:
            for e in group:
                e["changed_versions"] = len(group)

    # An address is the page, the strike time as written and seq. Two entries
    # found on one page in the same read with the same strike time and seq have
    # one address between them: two devices striking in the same minute both
    # write seq 1, and so may two people on a page that takes comments. Both are
    # kept and shown; each says how many others share its address.
    at = {}
    for e in entries:
        e["shares_address"] = 0
        if e["fragment"]:
            at.setdefault((e["page_url"], e["fragment"], e["last_seen"]), []).append(e)
    for group in at.values():
        for e in group:
            e["shares_address"] = len(group) - 1

    seen_counts = {}
    for e in entries:
        k = (e["page_url"], e["entry_key"])
        seen_counts[k] = seen_counts.get(k, 0) + 1

    index = {}
    for e in entries:
        if e["fragment"]:
            index.setdefault(norm_url(e["page_url"] + "#" + e["fragment"]), []).append(e)
    links = []
    for e in entries:
        for ln in e["parsed"].get("links", []):
            target = index.get(norm_url(ln["url"]))
            links.append({"from_hash": e["hash"], "relation": ln["relation"],
                          "url": ln["url"],
                          "to_hashes": [t["hash"] for t in target] if target else []})
    for e in entries:
        e["linked_by"] = [{"hash": l["from_hash"], "relation": l["relation"]}
                          for l in links if e["hash"] in l["to_hashes"]]
    return {"reader_version": READER_VERSION, "generated_at": stamp,
            "participants": parts, "entries": entries, "links": links}


def publish(con, out_dir, stamp):
    import os
    os.makedirs(out_dir, exist_ok=True)
    model = build_model(con, stamp)
    data = json.dumps(model, indent=1, sort_keys=True, ensure_ascii=False).encode("utf-8")
    with open(os.path.join(out_dir, "export.json"), "wb") as f:
        f.write(data)
    digest = hashlib.sha256(data).hexdigest()
    with open(os.path.join(out_dir, "export.json.sha256"), "w") as f:
        f.write("%s  export.json\n" % digest)
    with open(os.path.join(out_dir, "symbol.svg"), "w", encoding="utf-8") as f:
        f.write(mark(MARK_RED))
    with open(os.path.join(out_dir, "favicon.svg"), "w", encoding="utf-8") as f:
        f.write(favicon())
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(render(model, digest))
    return model, digest


PAGE_CSS = """
:root{--bg:#ffffff;--fg:#1d1d1f;--soft:#6e6e73;--line:#e2e2e2;--panel:#f2f2f2;--accent:#1d1d1f;--link:#e3120b;
--edge:#d9d9d9;--core:#1d1d1f;--oncore:#ffffff;--tint:#d6d6d6}
@media(prefers-color-scheme:dark){:root{--bg:#121212;--fg:#ededed;--soft:#a0a0a0;
--line:#2e2e2e;--panel:#232323;--accent:#ededed;--link:#ff6a52;--edge:#3a3a3a;--core:#ededed;--oncore:#121212;
--tint:#474747}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font:16px/1.65 -apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;-webkit-font-smoothing:antialiased}
main{max-width:66rem;margin:0 auto;padding:3rem 1.25rem 5rem}
/* black, white and grey, with the mark's red where it earns its place: the mark and the links
   (Greg, 8 December 2026). the two reds are his stylesheet's own */
a{color:var(--link);text-decoration:none;text-underline-offset:2px}a:hover{text-decoration:underline}
a:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
code{font:.82em "SFMono-Regular",ui-monospace,Menlo,monospace;color:var(--soft);word-break:break-all}
h1{font-weight:700;font-size:clamp(2.1rem,6vw,3.1rem);letter-spacing:-.02em;margin:0;line-height:1.05}
.mark-top{display:block;width:17rem;max-width:100%;margin:0 0 1.1rem -.35rem}.mark-top img{display:block;width:100%;height:auto}
nav.site{display:flex;flex-wrap:wrap;gap:.35rem 1.4rem;font-size:.92rem;margin:0 0 2rem}
.rule{width:3rem;height:4px;background:var(--accent);border:0;margin:1.1rem 0 0}
.lede{max-width:34rem;color:var(--soft);margin:1.1rem 0 .4rem}
.run{color:var(--soft);font-size:.85rem;margin:0}
section{margin-top:3.25rem}
h2{font-weight:600;font-size:1.6rem;margin:0;letter-spacing:-.01em;overflow-wrap:anywhere}
.who{color:var(--soft);font-size:.9rem;margin:.45rem 0 0;display:flex;flex-wrap:wrap;gap:.3rem 1.3rem}
.none{margin:1.1rem 0 0;padding:.9rem 1.1rem;background:var(--panel);border-radius:6px;
color:var(--soft);font-size:.95rem}
.entry{margin-top:1.75rem;padding-top:1.75rem;border-top:1px solid var(--line)}
.head{display:flex;flex-wrap:wrap;align-items:center;gap:.4rem 1rem;margin:0 0 1.2rem}
.when{font-size:.82rem;font-weight:600;letter-spacing:.03em;color:var(--accent);margin:0}
.status{display:inline-block;padding:.12rem .7rem;border-radius:999px;
font-size:.78rem;font-weight:600;letter-spacing:.02em;border:1.5px solid}
.status.ok{color:var(--soft);border-color:var(--line)}
.status.bad{color:var(--accent);border-color:var(--accent)}
.tensor{display:grid;grid-template-columns:minmax(0,32rem) minmax(0,1fr);gap:1.5rem 2.25rem;align-items:center}
.gem{display:block;width:100%;max-width:34rem;margin:0 auto;overflow:visible}
.gem text{pointer-events:none}
.part{cursor:pointer;outline:0}
.hit{fill:transparent;stroke:none}
.rim{fill:none;stroke:var(--fg);stroke-width:4;stroke-linejoin:round;pointer-events:none}
.side{stroke:var(--fg);stroke-width:10.4;stroke-linecap:butt;opacity:0;pointer-events:none;transition:opacity .15s}
.facet[aria-pressed=true] .side{opacity:1}
.facet:focus-visible .side{opacity:.45}
.facet:hover .lab,.facet:focus-visible .lab,.facet[aria-pressed=true] .lab{text-decoration:underline}
.gem .lab{font-size:25px;font-weight:600;fill:var(--fg)}
.gem .pre{font-size:17px;fill:var(--soft)}
.gem .dot{font-size:.5em}
.disc{fill:var(--bg);stroke:var(--fg);stroke-width:1.8;transition:stroke-width .15s}
.core:hover .disc,.core:focus-visible .disc,.core[aria-pressed=true] .disc{stroke-width:4.7}
.gem .core .lab{font-size:15px}
.gem .core .pre{font-size:13px}
.gem .core .big{font-size:34px}
.gem .core .thing{font-size:17px;fill:var(--soft)}
@media(max-width:560px){.gem .lab{font-size:29px}.gem .pre{font-size:19px}
.gem .core .lab{font-size:16px}.gem .core .pre{font-size:14px}}
.panel{padding:1.1rem 1.25rem 1.2rem;background:var(--panel);border-left:3px solid var(--accent);
border-radius:0 6px 6px 0;margin-top:.9rem}
.js .panel{margin-top:0}
h3{margin:0;font-size:.82rem;font-weight:600;letter-spacing:.04em;color:var(--accent)}
.gloss{margin:.1rem 0 0;color:var(--soft);font-size:.85rem}
.val{margin:.6rem 0 0;font-size:1.15rem;line-height:1.4;font-weight:600;overflow-wrap:anywhere}
.val.empty{color:var(--soft);font-weight:400;font-style:italic}
ul{margin:.7rem 0 0;padding-left:1.15rem}
.fix{font-weight:600}.notes{color:var(--soft);font-size:.9rem}
dl{display:grid;grid-template-columns:7rem minmax(0,1fr);gap:.15rem 1rem;margin:.8rem 0 0}
dt{color:var(--soft);font-size:.9rem}dd{margin:0;overflow-wrap:anywhere}
.rel{margin:.7rem 0 0;font-size:.92rem;color:var(--soft)}
.hint{margin:.6rem 0 0;color:var(--soft);font-size:.8rem;text-align:center;display:none}
.js .hint{display:block}
.mark{margin:1.2rem 0 0;color:var(--soft);font-size:.82rem}
details{margin-top:.6rem}summary{cursor:pointer;color:var(--soft);font-size:.9rem}
pre{white-space:pre-wrap;word-break:break-word;margin:.5rem 0 0;padding:.85rem 1rem;
background:var(--panel);border-radius:6px;font:.8rem/1.55 ui-monospace,Menlo,monospace;color:var(--fg)}
footer{margin-top:4rem;padding-top:1.2rem;border-top:1px solid var(--line);color:var(--soft);font-size:.85rem}
@media(max-width:920px){.tensor{grid-template-columns:minmax(0,1fr)}}
@media(max-width:560px){dl{grid-template-columns:1fr;gap:0}dt{margin-top:.4rem}}
@media(prefers-reduced-motion:reduce){.side,.disc{transition:none}}
"""

# The entry is drawn as page 1 of the chart pack draws the record ("One price,
# one record"): a hexagon in outline, the nucleus in a circle at its center, and
# the six facets named outside its six sides, identity on the upper left and the
# rest clockwise. The hexagon stands on a point. Black and white only. Each of the seven is a button that opens
# its detail. Without JavaScript all seven details are simply listed.
FACET_RING = ("identity", "input", "method", "output", "scaling", "transmit")
# The hexagon stands on a point, to match the tensor symbol (Greg, 2 December
# 2026, chart pack V1.3; this replaces the flat-topped drawing). The anchor is
# identity on the upper-left slope; the other five follow clockwise from it.
RING_ANGLES = (240, 300, 0, 60, 120, 180)   # middle of each side, degrees, y down
# where each facet's name is written: text-anchor, x, y of the name's baseline
RING_TEXT = (("end", -120, -196), ("start", 120, -196), ("start", 206, -12),
             ("start", 120, 187), ("end", -120, 187), ("end", -206, -12))
GLOSS = {"nucleus": "the judgment itself",
         "identity": "who made the judgment",
         "input": "what they looked at",
         "method": "how they reasoned",
         "output": "what they concluded",
         "scaling": "the risk and reward of technology as it scales up",
         "transmit": "who may read the record"}
# glosses beside the two upright sides are written on two lines, as the chart does
GLOSS_LINES = {"method": ("how they", "reasoned"), "transmit": ("who may read", "the record"),
               "scaling": ("the risk and reward", "of technology", "as it scales up")}
# Which things-to-fix and notes belong to which facet; the rest go to the nucleus.
# The two times, struck and transmitted, belong to transmit.
OWNED = {"identity": r"(^|')identity\b|^ORCID\b|^institution\b|^name mismatch",
         "input": r"(^|')input\b", "method": r"(^|')method\b",
         "output": r"(^|')output\b", "scaling": r"(^|')scaling\b",
         "transmit": r"(^|')(transmit(ted)?|struck)\b"}

PAGE_JS = """
document.documentElement.classList.add('js');
document.querySelectorAll('.tensor').forEach(function(t){
  var hexes=t.querySelectorAll('.part'),panels=t.querySelectorAll('.panel');
  function show(id){
    hexes.forEach(function(h){h.setAttribute('aria-pressed',h.dataset.panel===id?'true':'false')});
    panels.forEach(function(p){p.hidden=p.id!==id});
  }
  hexes.forEach(function(h){
    h.addEventListener('click',function(){show(h.dataset.panel)});
    h.addEventListener('keydown',function(ev){
      if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();show(h.dataset.panel)}});
  });
  show(t.querySelector('.core').dataset.panel);
});
"""

# Page chrome is lowercased to match the susarb house style; record CONTENT
# (names, nucleus text, values, hashes) is left exactly as published.


# No site goes live until the first book is published. Until then the registry
# page asks search engines not to index it. Set to False at go-live.
NOINDEX = True

MARK_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mark")
MARK_RED = "Beier_GC_Judgment_Tensor_Mark_Red_V1_0_20261202.svg"
MARK_WHITE_ON_RED = "Beier_GC_Judgment_Tensor_Mark_White_On_Red_V1_0_20261202.svg"


def mark(name):
    """The Judgment Tensor mark, read from Greg's own vector files in mark/.
    Design bible V1.2: the mark comes from the files, unchanged, never redrawn."""
    with open(os.path.join(MARK_DIR, name), encoding="utf-8") as f:
        return f.read().strip()


# the header of every page: Greg's mark with the name beside it, served as a file
LOGO_IMG = "<img src='%slogo.svg' alt='judgment protocol, home' width=1857 height=284>"


def favicon():
    """The little picture a browser shows on the tab and beside a bookmark: the
    red mark on a clear ground (Greg, 8 December 2026). The shapes are the
    file's. Two things are fitted to the size it is shown at, which is 16 pixels:
    the empty border is trimmed, so the mark fills 14 of them and not 11, and
    every line is twice as heavy, so it does not fade to a smudge (Greg and
    Connel, 8 December). The mark on the pages themselves is the file, unchanged."""
    svg = re.sub(r'stroke-width="([\d.]+)"',
                 lambda m: 'stroke-width="%g"' % (float(m.group(1)) * 2), mark(MARK_RED))
    box = re.search(r'viewBox="0 0 1200 1200"', svg)
    if not box:   # a different file: use it as it is
        return svg
    size = 796 * 16 / 14.0    # the hexagon is 796 units tall, point to point, centered on 600
    edge = 600 - size / 2
    return svg.replace(box.group(0), 'viewBox="%.1f %.1f %.1f %.1f"' % (edge, edge, size, size), 1)


PRICE = re.compile(r"[$\u20ac\u00a3\u00a5]\s?\d+(?:,\d{3})*(?:\.\d+)?")


def nucleus_price(text):
    """Split a nucleus line into (thing, price) for the drawing, e.g.
    '100 IBM at $180, a buy.' -> ('100 IBM', '$180'). Returns ('', '') when the
    line has no price or does not open with a short quantity-and-thing; the
    drawing then shows the line itself. Display only: the record is untouched."""
    m = PRICE.search(text)
    if not m or len(m.group(0)) > 9:
        return "", ""
    thing = re.sub(r"(?i)[\s,:@]*\b(at|for|@)?\s*$", "", text[:m.start()]).strip()
    if len(thing) > 16:
        return "", ""
    return thing, m.group(0).replace(" ", "")


def render(model, export_hash):
    esc = html.escape
    by_hash = {e["hash"]: e for e in model["entries"]}

    def short(url):
        return re.sub(r"^https?://(www\.)?", "", url).rstrip("/")

    def plural(n, word):
        return "%d %s" % (n, word if n == 1 else word + "s")

    def lists(errors, notes):
        bits = ""
        if errors:
            bits += "<ul class=fix>%s</ul>" % "".join("<li>%s</li>" % esc(x) for x in errors)
        if notes:
            bits += "<ul class=notes>%s</ul>" % "".join("<li>%s</li>" % esc(x) for x in notes)
        return bits

    def clock(stamp):
        day, _, time = stamp.rstrip("Z").partition("T")
        return "%s · %s utc" % (esc(day), esc(time))

    out = ["<!doctype html><html lang=en><meta charset=utf-8>"
           "<meta name=viewport content='width=device-width,initial-scale=1'>"
           "<title>judgment protocol registry</title>"
           "<link rel=icon type='image/svg+xml' href=favicon.svg>" + (
               "<meta name=robots content='noindex, nofollow'>" if NOINDEX else "") +
           "<style>" + PAGE_CSS + "</style><main>"
           # the logo (a file, so that a high contrast setting leaves it alone) links to home, and the same three links are on every page of
           # the site; the registry sits one folder below the site's top
           "<a class=mark-top href='../'>" + (LOGO_IMG % "../") + "</a>"
           "<nav class=site><a href='../spec/'>specification</a>"
           "<a href='./'>registry</a><a href='../terminal/'>write an entry</a></nav>"
           "<h1>judgment protocol registry</h1><hr class=rule>"
           "<p class=lede>judgments read from each participant's own page, exactly as "
           "published. each one is drawn as its record: the nucleus in the middle, a facet "
           "on each of the six sides. no ranking, no scores. an entry that scores another is "
           "shown with the entry it links to.</p>"
           "<p class=run>last read %s, reader %s</p>"
           % (esc(model["generated_at"]), esc(model["reader_version"]))]

    for p in model["participants"]:
        found = [x for x in model["entries"] if x["orcid"] == p["orcid"]]
        # the participant's own entries first, then anything else found on the page
        mine = ([x for x in found if not x.get("identity_differs")]
                + [x for x in found if x.get("identity_differs")])
        others_at = len([x for x in found if not x.get("identity_differs")])
        # participant name keeps its case (it must match the ORCID record)
        out.append("<section><h2>%s</h2><p class=who>"
                   "<span>orcid <a href='https://orcid.org/%s'>%s</a></span>"
                   "<span><a href='%s'>%s</a></span><span>added %s</span><span>%s</span></p>" % (
                       esc(p["name"] or p["orcid"]), esc(p["orcid"]), esc(p["orcid"]),
                       esc(p["url"]), esc(short(p["url"])), esc(p["added"] or "?"),
                       esc((p["status"] or "").lower())))
        if p["archive_url"]:
            out.append("<p class=who><span>earliest archive capture: "
                       "<a href='%s'>%s</a></span></p>" % (esc(p["archive_url"]),
                                                           esc(p["archive_earliest"])))
        result = p["last_result"] or ""
        if not p["last_fetch"]:
            out.append("<p class=none>this page has not been read yet.</p>")
        elif result != "ok":
            out.append("<p class=none>the page could not be read at %s: %s. entries already "
                       "stored are kept and shown below.</p>" % (esc(p["last_fetch"]), esc(result)))
        elif not mine:
            out.append("<p class=none>the page was read at %s and has no entries on it yet. "
                       "an entry runs from <code>#JudgmentTensor</code> to "
                       "<code>#JudgmentTensorEnd</code>.</p>" % esc(p["last_fetch"]))

        for place, e in enumerate(mine):
            if place == others_at and e.get("identity_differs"):
                out.append("<p class=none>also found on this page, under another identity. "
                           "shown as found, not attributed to %s.</p>"
                           % esc(p["name"] or p["orcid"]))
            v = e["parsed"]
            fields = v.get("fields", {})
            eid = "e%d" % e["id"]

            def first(name):
                return (fields.get(name) or [None])[0]

            # sort things-to-fix and notes onto the facet they are about
            errors, notes = list(e["errors"]), list(e["notes"])
            owned = {}
            for name in FACET_RING:
                pat = re.compile(OWNED[name], re.I)
                owned[name] = ([x for x in errors if pat.search(x)],
                               [x for x in notes if pat.search(x)])
                errors = [x for x in errors if not pat.search(x)]
                notes = [x for x in notes if not pat.search(x)]
            owned["nucleus"] = (errors, notes)

            values = {name: first(name) for name in FACET_RING + ("nucleus",)}
            if v.get("identity"):
                values["identity"] = v["identity"].get("name") or v["identity"]["display"]

            when = ("struck " + clock(e["struck"]) if e["struck"]
                    else "no strike time, so not a record")
            if e.get("identity_differs"):   # listed under the identity it claims
                when += " · " + esc(v["identity"]["display"] if v.get("identity")
                                    else "identity not read")
            if e["conforming"]:
                status = "<span class='status ok'>conforming</span>"
            else:
                status = "<span class='status bad'>%s to fix</span>" % plural(
                    len(e["errors"]), "thing")
            out.append("<article class=entry id=%s><div class=head><p class=when>%s</p>%s</div>"
                       "<div class=tensor><div><svg class=gem viewBox='-420 -240 840 524' "
                       "role=group aria-label='nucleus and six facets'>" % (eid, when, status))

            def corner(d):
                return "%.1f,%.1f" % (200 * math.cos(math.radians(d)),
                                      200 * math.sin(math.radians(d)))

            def opener(name, cls):
                return ("<g class='part %s' role=button tabindex=0 aria-pressed=false "
                        "aria-label='%s' data-panel=%s-%s>" % (cls, name, eid, name))

            def dot(name):  # marks a part that has something to fix
                return "<tspan class=dot dy=-6> \u25cf</tspan>" if owned[name][0] else ""

            out.append("<polygon class=rim points='%s'/>" % " ".join(
                corner(d) for d in range(30, 390, 60)))
            for name, deg, (anchor, x, y) in zip(FACET_RING, RING_ANGLES, RING_TEXT):
                # the clickable box round the name reaches in to meet the hexagon
                left = x - 232 if anchor == "end" else x - 34
                top = y - 50 if y > 100 else y - 30
                tall = 76 if abs(y) < 100 else 96
                tall += 24 * max(0, len(GLOSS_LINES.get(name, ())) - 2)
                a, b = corner(deg - 30).split(","), corner(deg + 30).split(",")
                out.append(
                    "%s<polygon class=hit points='0,0 %s %s'/>"
                    "<rect class=hit x=%d y=%d width=266 height=%d />"
                    "<line class=side x1=%s y1=%s x2=%s y2=%s />"
                    "<text class=lab text-anchor=%s x=%d y=%d>%s%s</text>"
                    "%s</g>" % (
                        opener(name, "facet"), corner(deg - 30), corner(deg + 30),
                        left, top, tall,
                        a[0], a[1], b[0], b[1],
                        anchor, x, y, name.capitalize(), dot(name),
                        "".join("<text class=pre text-anchor=%s x=%d y=%d>%s</text>" % (
                            anchor, x, y + 34 + 24 * i, line)
                            for i, line in enumerate(GLOSS_LINES.get(name, (GLOSS[name],))))))
            wrapped = textwrap.wrap(values["nucleus"] or "not given", 16, max_lines=3,
                                    placeholder="\u2026", break_long_words=True)
            top = -2 - 9 * (len(wrapped) - 1)
            thing, price = nucleus_price(values["nucleus"] or "")
            if price:   # as the chart draws it: the thing above, the price large
                inner = ("<text class='pre thing' text-anchor=middle x=0 y=-26>%s</text>"
                         "<text class='lab big' text-anchor=middle x=0 y=14>%s</text>" % (
                             esc(thing), esc(price)))
            else:
                inner = "".join("<text class=lab text-anchor=middle x=0 y=%d>%s</text>" % (
                    top + 19 * i, esc(line)) for i, line in enumerate(wrapped))
            out.append(
                "%s<circle class=hit r=104 /><circle class=disc r=80 />%s"
                "<text class=pre text-anchor=middle x=0 y=58>the Nucleus%s</text></g>" % (
                    opener("nucleus", "core"),
                    inner,
                    dot("nucleus")))
            out.append("</svg><p class=hint>select the nucleus or any facet for its detail</p>"
                       "</div><div class=panels>")

            for name in ("nucleus",) + FACET_RING:
                value = values[name]
                body = ["<div class=panel id=%s-%s><h3>%s</h3><p class=gloss>%s</p>" % (
                    eid, name, name, GLOSS[name])]
                if name == "identity" and v.get("identity"):
                    value = v["identity"]["display"]
                if value:
                    body.append("<p class=val>%s</p>" % esc(value))
                else:
                    body.append("<p class='val empty'>not given</p>")
                rows = []
                if name == "identity" and v.get("identity"):
                    ident = v["identity"]
                    if ident.get("orcid"):
                        rows.append(("orcid", "<a href='https://orcid.org/%s'>%s</a>" % (
                            esc(ident["orcid"]), esc(ident["orcid"]))))
                    if ident.get("institution"):
                        rows.append(("institution", esc(ident["institution"])))
                if name == "transmit":
                    if v.get("transmitted"):
                        rows.append(("transmitted", clock(v["transmitted"])))
                if name == "nucleus":
                    if e["struck"]:
                        rows.append(("struck", clock(e["struck"])))
                    for extra in ("engagement", "substrate", "data"):
                        if first(extra):
                            rows.append((extra, esc(first(extra))))
                    if v.get("seq", 1) > 1:
                        rows.append(("seq", str(v["seq"])))
                if rows:
                    body.append("<dl>%s</dl>" % "".join(
                        "<dt>%s</dt><dd>%s</dd>" % r for r in rows))
                if name == "nucleus":
                    for ln in v.get("links", []):
                        body.append("<p class=rel>%s <a href='%s'>%s</a></p>" % (
                            esc(ln["relation"]), esc(ln["url"]), esc(short(ln["url"]))))
                    for lb in e["linked_by"]:
                        src = by_hash[lb["hash"]]
                        sv = src["parsed"]
                        method = (sv["fields"].get("method") or ["(none)"])[0]
                        body.append(
                            "<p class=rel>%s by %s (<a href='#e%d'><code>%s</code></a>), "
                            "method: %s</p>" % (
                                esc(lb["relation"]),
                                esc(sv["identity"]["display"] if sv.get("identity") else "?"),
                                src["id"], src["hash"][:12], esc(method)))
                    if e["changed_versions"]:
                        body.append("<ul class=fix><li>the text of this entry changed between "
                                    "reads; %d versions are kept, first seen %s.</li></ul>" % (
                                        e["changed_versions"], esc(e["first_seen"])))
                body.append(lists(*owned[name]) + "</div>")
                out.append("".join(body))

            address = (" · addressed as <code>%s#%s</code>" % (
                esc(e["page_url"]), esc(e["fragment"])) if e["fragment"] else "")
            if e["shares_address"]:
                address += "</p><p class=mark>" + shared_address(e["shares_address"])
            out.append("</div></div><p class=mark>sha-256 <code>%s</code>%s</p>"
                       "<details><summary>entry text as published</summary><pre>%s</pre>"
                       "</details></article>" % (e["hash"], address, esc(e["text"])))
        if p["entry_set_hash"] and mine:
            out.append("<p class=mark>entry-set hash <code>%s</code></p>"
                       % esc(p["entry_set_hash"]))
        out.append("</section>")

    out.append("<footer>full store: <a href=export.json>export.json</a> "
               "(sha-256 <code>%s</code>) · reader source: "
               "<a href='https://github.com/somewiktadmin/judgment_reader'>"
               "github.com/somewiktadmin/judgment_reader</a>, copyright 2026 susarb llc, gnu agpl v3</footer>"
               "</main>" % export_hash)
    out.append("<script>" + PAGE_JS + "</script></html>")
    return "\n".join(out)


# check a paste 

def _char(c):
    """A character named so that look-alikes can be told apart."""
    try:
        name = unicodedata.name(c)
    except ValueError:
        name = {"\n": "LINE FEED", "\t": "TAB", "\x0b": "VERTICAL TAB", "\x0c": "FORM FEED",
                "\r": "CARRIAGE RETURN", "\x85": "NEXT LINE"}.get(c, "CONTROL CHARACTER")
    return "U+%04X %s" % (ord(c), name)


def check_paste(url, entry_text, fetcher=fetch):
    """Compare an entry, as written, with what a page shows. Returns
    (matches, lines): matches is True, False, or None when nothing could be read."""
    mine = extract(entry_text)[0]
    want_raw = mine[0]["raw"] if mine else entry_text
    want, want_hash = normalize(want_raw), entry_hash(want_raw)
    lines = ["your entry   sha-256 %s" % want_hash]
    status, ctype, body, err = fetcher(url)
    if err or body is None or (status and status >= 400):
        return None, lines + ["the page could not be read: %s" % (err or "HTTP %s" % status)]
    found, _ = extract(to_text(body, ctype))
    if not found:
        return None, lines + ["the page was read and no entry was found on it"]
    for e in found:
        if entry_hash(e["raw"]) == want_hash:
            return True, lines + ["on the page  sha-256 %s" % want_hash, "the hashes match"]
    got = max((normalize(e["raw"]) for e in found),
              key=lambda t: difflib.SequenceMatcher(None, want, t, autojunk=False).ratio())
    lines.append("on the page  sha-256 %s" % hashlib.sha256(got.encode("utf-8")).hexdigest())
    lines.append("the hashes differ. every place the two texts still differ, after section 8:")
    ops = [op for op in difflib.SequenceMatcher(None, want, got, autojunk=False).get_opcodes()
           if op[0] != "equal"]
    for tag, a0, a1, b0, b1 in ops[:40]:
        line_no = want.count("\n", 0, a0) + 1
        field = want.split("\n")[line_no - 1].split(":")[0][:20]
        lines.append("  line %d (%s): yours %s  ->  page %s" % (
            line_no, field,
            " + ".join(_char(c) for c in want[a0:a1][:6]) or "(nothing)",
            " + ".join(_char(c) for c in got[b0:b1][:6]) or "(nothing)"))
    if len(ops) > 40:
        lines.append("  and %d more" % (len(ops) - 40))
    return False, lines


# cli 

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="fetch approved participants and publish")
    r.add_argument("--participants", required=True)
    r.add_argument("--db", default="store.sqlite")
    r.add_argument("--out", default="site")
    r.add_argument("--no-archive", action="store_true")
    r.add_argument("--no-orcid-lookup", action="store_true",
                   help="do not ask orcid.org for names")
    sub.add_parser("demo", help="build a sample site from built-in sample pages")
    c = sub.add_parser("check", help="compare an entry file with what a page shows")
    c.add_argument("url", help="the page address")
    c.add_argument("entry", help="a text file holding the entry, with or without its markers")
    args = ap.parse_args(argv)
    if args.cmd == "run":
        with open(args.participants, encoding="utf-8") as f:
            participants = json.load(f)
        model, digest = run(participants, args.db, args.out,
                            archive=(lambda u: (None, None)) if args.no_archive else earliest_capture,
                            orcid_lookup=None if args.no_orcid_lookup else orcid_name)
        print("participants: %d, entries: %d, export sha256: %s" % (
            len(model["participants"]), len(model["entries"]), digest))
    elif args.cmd == "check":
        url, removed = clean_url(args.url)
        if removed:
            print("address used: %s\n  (left off: %s)" % (url, ", ".join(removed)))
        if url_advice(url):
            print(url_advice(url))
            return 1
        with open(args.entry, encoding="utf-8", newline="") as f:
            matches, lines = check_paste(url, f.read())
        print("\n".join(lines))
        return 0 if matches else 1
    else:
        import demo
        demo.build()
    return 0


if __name__ == "__main__":
    sys.exit(main())
