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

Licence: to be settled (Greg's ruling says AGPL v3; the author's stated
preference is GPL-3.0-or-later).
"""
import argparse
import datetime as dt
import difflib
import hashlib
import html
import json
import os
import re
import sqlite3
import sys
import unicodedata
import urllib.parse
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser

READER_VERSION = "0.1.03"
USER_AGENT = "JudgmentProtocolReader/0.1 (+https://judgmentprotocol.org)"
MAX_BYTES = 2_000_000
TIMEOUT = 20

REQUIRED = ("struck", "transmitted", "identity", "nucleus")
FACETS = ("input", "method", "scaling", "transmit", "output")
METADATA = ("engagement", "substrate")
OPTIONAL = ("links", "data", "seq")
KNOWN = REQUIRED + FACETS + METADATA + OPTIONAL
REASONS = ("inapplicable", "unknown", "withheld", "default")
ENGAGEMENT = ("glance", "hours", "days", "weeks", "months")
SUBSTRATE = ("person", "human", "model", "hybrid")  # human = person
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

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag == "pre":
            self.pre += 1
            self.out.append("\n")
        elif tag in BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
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


def to_text(body, content_type=None):
    text = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else body
    if looks_like_html(text, content_type):
        parser = _TextExtractor()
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
OLD_NOTE = ("old-style wrapper %s; the current markers are "
            "#JudgmentTensor and #JudgmentTensorEnd")


def extract(text):
    """Return (entries, page_warnings). Each entry: raw text, terminated, notes."""
    entries, warnings, cur = [], [], None

    def close(cur, end_offset, terminated, note=None):
        notes = []
        if cur.get("old"):
            notes.append(OLD_NOTE % cur["old"])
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


def normalize(raw):
    return raw.replace("\r\n", "\n").replace("\r", "\n").strip()


def entry_hash(raw):
    return hashlib.sha256(normalize(raw).encode("utf-8")).hexdigest()


NAME_OK = re.compile(r"^[A-Za-z][A-Za-z0-9 _\-]{0,39}$")


def parse_fields(raw):
    fields, free, stray = {}, [], []
    for line in normalize(raw).split("\n"):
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


def parse_ts(value):
    """Return (info, error). info: canon (fragment form), prec, when, note."""
    m = TS.match(value.strip())
    if not m:
        return None, "not a UTC time (YYYY-MM-DD HH:MM[:SS[.CC]] UTC)"
    y, mo, d, h, mi, s, frac = m.groups()
    try:
        when = dt.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
    except ValueError as exc:
        return None, "invalid date or time (%s)" % exc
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

    for name in REQUIRED:
        if not fields.get(name) or not fields[name][0]:
            hint = difflib.get_close_matches(name, free_names, n=1, cutoff=0.75)
            errors.append("required field '%s:' is missing or empty%s" % (
                name, " (did you mean '%s'?)" % hint[0] if hint else ""))
    for name, values in fields.items():
        if name != "links" and len(values) > 1:
            errors.append("'%s:' appears more than once" % name)

    facets = {}
    for name in FACETS:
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

    for name, allowed in (("engagement", ENGAGEMENT), ("substrate", SUBSTRATE)):
        if name not in fields:
            errors.append("'%s:' must be present as a line (one of %s, or a reason)" % (
                name, ", ".join(allowed)))
        elif not fields[name][0]:
            errors.append("'%s:' is empty; give a value or a reason (%s)" % (
                name, ", ".join(REASONS)))
        elif fields[name][0].lower() not in allowed + REASONS:
            errors.append("%s: '%s' is not one of %s, or a reason (%s)" % (
                name, fields[name][0], ", ".join(allowed), ", ".join(REASONS)))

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
"""


def connect(path):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


# fetch 

def fetch(url):
    """Return (http_status, content_type, body, error)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return None, None, None, "only http and https URLs are fetched"
    try:
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url("%s://%s/robots.txt" % (parts.scheme, parts.netloc))
        rp.read()
        if not rp.can_fetch(USER_AGENT, url):
            return None, None, None, "disallowed by robots.txt"
    except Exception:
        pass  # no readable robots.txt: proceed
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
                    (p["orcid"], p["url"], h, v["key"], normalize(e["raw"]),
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

def norm_url(u):
    s = urllib.parse.urlsplit(u)
    return urllib.parse.urlunsplit((s.scheme.lower(), s.netloc.lower(), s.path,
                                    s.query, s.fragment))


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

    by_key = {}
    for e in entries:
        e["changed_versions"] = 0
        if e["entry_key"]:
            by_key.setdefault((e["orcid"], e["entry_key"]), []).append(e)
    for group in by_key.values():
        for e in group:
            e["changed_versions"] = len(group) if len(group) > 1 else 0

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
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(render(model, digest))
    return model, digest


PAGE_CSS = """
:root{--paper:#edf1ec;--sheet:#f8faf6;--ink:#10262e;--soft:#51666c;--line:#c5d0c8;
--green:#1c6a53;--madder:#9c2b3a;--brass:#8a6a1c;--wash:#e2e9e2}
@media(prefers-color-scheme:dark){:root{--paper:#0e2027;--sheet:#14303a;--ink:#e6eee6;
--soft:#9db1b0;--line:#2c4a52;--green:#6fcfa9;--madder:#f08a96;--brass:#d9b65c;--wash:#1a3a45}}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);
font:17px/1.6 "Source Serif 4",Georgia,serif;border-top:10px solid var(--ink)}
main{max-width:60rem;margin:0 auto;padding:2.5rem 1.25rem 4rem}
a{color:inherit;text-decoration-color:var(--brass);text-underline-offset:.18em}
a:hover{text-decoration-thickness:2px}
a:focus-visible,summary:focus-visible{outline:3px solid var(--brass);outline-offset:3px}
code{font:.82em ui-monospace,"Cascadia Mono",Menlo,monospace;word-break:break-all}
h1,h2,.when{font-family:"Big Shoulders Display","Arial Narrow",Impact,sans-serif;line-height:.95}
h1{font-size:clamp(3rem,10vw,6rem);font-weight:800;margin:0;letter-spacing:-.01em}
.lede{max-width:38rem;margin:1rem 0 .6rem;font-size:1.15rem}
.run{color:var(--soft);font-size:.9rem;margin:0}
section{margin-top:3.5rem}
h2{font-size:clamp(2rem,6vw,3rem);font-weight:800;margin:0}
.who{color:var(--soft);font-size:.95rem;margin:.5rem 0 0}
.who span{display:inline-block;margin-right:1.4rem}
.none{margin-top:1.2rem;padding:1rem 1.2rem;background:var(--wash);border-radius:4px}
.entry{display:grid;grid-template-columns:10.5rem minmax(0,1fr);gap:0 1.75rem;
margin-top:1.4rem;padding-top:1.4rem;border-top:2px solid var(--ink)}
.when{font-weight:800;font-size:2.2rem;white-space:nowrap}
.when small{display:block;font-size:1.35rem;font-weight:600;color:var(--soft);margin-top:.2rem}
.when.missing{color:var(--madder);font-size:1.7rem;line-height:1.05;white-space:normal}
.nucleus{font-size:1.45rem;line-height:1.3;margin:0;font-weight:600;overflow-wrap:anywhere}
.by{margin:.35rem 0 0;color:var(--soft)}
.status{display:inline-block;margin-top:.9rem;padding:.1rem .7rem;border:2px solid;
border-radius:999px;font-weight:600;font-size:.9rem}
.status.ok{color:var(--green)}.status.bad{color:var(--madder)}
ul{margin:.6rem 0 0;padding-left:1.15rem}
.fix{color:var(--madder)}.notes{color:var(--soft);font-size:.92rem}
dl{display:grid;grid-template-columns:7rem 1fr;gap:.2rem 1rem;margin:1.1rem 0 0;
padding:.9rem 1rem;background:var(--sheet);border-left:4px solid var(--brass)}
dt{color:var(--soft)}dd{margin:0;overflow-wrap:anywhere}
.rel{margin:.8rem 0 0;font-size:.95rem}
.mark{margin:1rem 0 0;color:var(--soft);font-size:.9rem}
.mark code{color:var(--brass)}
details{margin-top:.7rem}summary{cursor:pointer;color:var(--soft);font-size:.92rem}
pre{white-space:pre-wrap;word-break:break-word;margin:.5rem 0 0;padding:.9rem 1rem;
background:var(--wash);border-radius:4px;font:.82rem/1.55 ui-monospace,Menlo,monospace}
footer{margin-top:4rem;padding-top:1rem;border-top:1px solid var(--line);
color:var(--soft);font-size:.88rem}
@media(max-width:640px){.entry{grid-template-columns:minmax(0,1fr)}.when{font-size:2rem;margin-bottom:.6rem}
.when small{display:inline;margin-left:.5rem}dl{grid-template-columns:1fr;gap:0}dd{margin-bottom:.5rem}}
"""

FONT_LINK = ("<link rel=preconnect href='https://fonts.googleapis.com'>"
             "<link rel=preconnect href='https://fonts.gstatic.com' crossorigin>"
             "<link rel=stylesheet href='https://fonts.googleapis.com/css2?"
             "family=Big+Shoulders+Display:wght@600;800&amp;"
             "family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&amp;display=swap'>")

SHOWN_FIELDS = ("output", "input", "method", "scaling", "transmit", "engagement", "substrate")


def render(model, export_hash):
    esc = html.escape
    by_hash = {e["hash"]: e for e in model["entries"]}

    def short(url):
        return re.sub(r"^https?://(www\.)?", "", url).rstrip("/")

    def plural(n, word):
        return "%d %s" % (n, word if n == 1 else word + "s")

    out = ["<!doctype html><html lang=en><meta charset=utf-8>"
           "<meta name=viewport content='width=device-width,initial-scale=1'>"
           "<title>Judgment Protocol registry</title>" + FONT_LINK +
           "<style>" + PAGE_CSS + "</style><main>"
           "<h1>Judgment Protocol registry</h1>"
           "<p class=lede>Judgments read from each participant's own page, exactly as "
           "published. No ranking, no scores: an entry that scores another is shown "
           "beside the entry it links to.</p>"
           "<p class=run>Last read %s, reader %s</p>"
           % (esc(model["generated_at"]), esc(model["reader_version"]))]

    for p in model["participants"]:
        mine = [x for x in model["entries"] if x["orcid"] == p["orcid"]]
        out.append("<section><h2>%s</h2><p class=who>"
                   "<span>ORCID <a href='https://orcid.org/%s'>%s</a></span>"
                   "<span><a href='%s'>%s</a></span><span>added %s</span><span>%s</span></p>" % (
                       esc(p["name"] or p["orcid"]), esc(p["orcid"]), esc(p["orcid"]),
                       esc(p["url"]), esc(short(p["url"])), esc(p["added"] or "?"),
                       esc(p["status"])))
        if p["archive_url"]:
            out.append("<p class=who>Earliest Archive capture of the page: "
                       "<a href='%s'>%s</a></p>" % (esc(p["archive_url"]),
                                                    esc(p["archive_earliest"])))
        result = p["last_result"] or ""
        if not p["last_fetch"]:
            out.append("<p class=none>This page has not been read yet.</p>")
        elif result != "ok":
            out.append("<p class=none>The page could not be read at %s: %s. Entries already "
                       "stored are kept and shown below.</p>" % (esc(p["last_fetch"]), esc(result)))
        elif not mine:
            out.append("<p class=none>The page was read at %s and has no entries on it yet. "
                       "An entry starts at <code>#JudgmentTensor</code> and ends at "
                       "<code>#JudgmentTensorEnd</code>.</p>" % esc(p["last_fetch"]))

        for e in mine:
            v = e["parsed"]
            fields = v.get("fields", {})
            ident = v["identity"]["display"] if v.get("identity") else "identity not readable"
            nucleus = (fields.get("nucleus") or ["(no nucleus given)"])[0]
            if e["struck"]:
                day, _, clock = e["struck"].rstrip("Z").partition("T")
                when = "<div class=when>%s<small>%s UTC</small></div>" % (esc(day), esc(clock))
            else:
                when = "<div class='when missing'>no strike time</div>"
            if e["conforming"]:
                status = "<span class='status ok'>Conforming</span>"
            else:
                status = "<span class='status bad'>%s to fix</span>" % plural(
                    len(e["errors"]), "thing")
            out.append("<article class=entry>%s<div><p class=nucleus>%s</p>"
                       "<p class=by>%s</p>%s" % (when, esc(nucleus), esc(ident), status))
            if e["changed_versions"]:
                out.append("<ul class=fix><li>The text of this entry changed between reads; "
                           "%d versions are kept, first seen %s.</li></ul>" % (
                               e["changed_versions"], esc(e["first_seen"])))
            if e["errors"]:
                out.append("<ul class=fix>%s</ul>" % "".join(
                    "<li>%s</li>" % esc(x) for x in e["errors"]))
            shown = [(n, fields[n][0]) for n in SHOWN_FIELDS if fields.get(n) and fields[n][0]]
            if shown:
                out.append("<dl>%s</dl>" % "".join(
                    "<dt>%s</dt><dd>%s</dd>" % (esc(n), esc(val)) for n, val in shown))
            for ln in v.get("links", []):
                out.append("<p class=rel>%s <a href='%s'>%s</a></p>" % (
                    esc(ln["relation"]), esc(ln["url"]), esc(short(ln["url"]))))
            for lb in e["linked_by"]:
                src = by_hash[lb["hash"]]
                sv = src["parsed"]
                method = (sv["fields"].get("method") or ["(none)"])[0]
                out.append("<p class=rel>%s by %s (<code>%s</code>), method: %s</p>" % (
                    esc(lb["relation"]),
                    esc(sv["identity"]["display"] if sv.get("identity") else "?"),
                    src["hash"][:12], esc(method)))
            if e["notes"]:
                out.append("<ul class=notes>%s</ul>" % "".join(
                    "<li>%s</li>" % esc(x) for x in e["notes"]))
            address = ("<br>Address <code>%s#%s</code>" % (esc(e["page_url"]), esc(e["fragment"]))
                       if e["fragment"] else "")
            out.append("<p class=mark>SHA-256 <code>%s</code>%s</p>"
                       "<details><summary>Entry text as published</summary><pre>%s</pre>"
                       "</details></div></article>" % (e["hash"], address, esc(e["text"])))
        if p["entry_set_hash"] and mine:
            out.append("<p class=mark>Hash of this page's entry set <code>%s</code></p>"
                       % esc(p["entry_set_hash"]))
        out.append("</section>")

    out.append("<footer>Full store: <a href=export.json>export.json</a>, SHA-256 "
               "<code>%s</code><br>Reader source: "
               "<a href='https://github.com/somewiktadmin/judgment_reader'>"
               "github.com/somewiktadmin/judgment_reader</a>, GNU AGPL v3</footer>"
               "</main></html>" % export_hash)
    return "\n".join(out)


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
    args = ap.parse_args(argv)
    if args.cmd == "run":
        with open(args.participants, encoding="utf-8") as f:
            participants = json.load(f)
        model, digest = run(participants, args.db, args.out,
                            archive=(lambda u: (None, None)) if args.no_archive else earliest_capture,
                            orcid_lookup=None if args.no_orcid_lookup else orcid_name)
        print("participants: %d, entries: %d, export sha256: %s" % (
            len(model["participants"]), len(model["entries"]), digest))
    else:
        import demo
        demo.build()
    return 0


if __name__ == "__main__":
    sys.exit(main())
