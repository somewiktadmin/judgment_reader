#!/usr/bin/env python3
"""Write tests/vectors.json: the one file of cases that the reader (Python) and
the terminal page's rules (JavaScript) must both pass.

Run it only when a rule changes, on purpose:  python3 tests/make_vectors.py
The expected answers are whatever reader.py gives at that moment, so read the
diff of vectors.json before committing it.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import reader  # noqa: E402

PLAN = ("struck: 2026-12-02 22:00 UTC\ntransmitted: 2026-12-02 22:01 UTC\n"
        "identity: Jane Smith+0000-0002-1825-0097\nnucleus: 100 IBM at $180, a buy.\n"
        "input: two quarters of public filings\n"
        "method: reading of the filings against the company's stated margins\n"
        "scaling: inapplicable\ntransmit: public\noutput: Margins rose in both quarters.")
PLAIN = ("struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\n"
         "identity: anonymous (institution: test vectors)\n"
         "nucleus: a \"safe\" 2x4, 5' 7\" long - it's fine...\ninput: one board\n"
         "method: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.")


def hash_cases():
    p = PLAIN
    cases = [("the site plan's vector", PLAN), ("plain", p),
             ("CRLF line endings", p.replace("\n", "\r\n")),
             ("CR line endings", p.replace("\n", "\r")),
             ("non-breaking space for a space", p.replace("one board", "one\u00a0board")),
             ("vertical tab and form feed beside a space", p.replace("a tape", "a \x0b\x0ctape")),
             ("curly double quotes", p.replace('"safe"', "\u201csafe\u201d")),
             ("low-9 then curly double quotes", p.replace('"safe"', "\u201esafe\u201c")),
             ("prime and double prime", p.replace("5' 7\"", "5\u2032 7\u2033")),
             ("curly apostrophe", p.replace("it's", "it\u2019s")),
             ("left single quote", p.replace("it's", "it\u2018s")),
             ("backtick", p.replace("it's", "it`s")),
             ("okina", p.replace("it's", "it\u02bbs")),
             ("single low-9 quote", p.replace("it's", "it\u201as")),
             ("ellipsis character", p.replace("...", "\u2026")),
             ("em dash", p.replace(" - ", " \u2014 ")),
             ("en dash", p.replace(" - ", " \u2013 ")),
             ("minus sign", p.replace(" - ", " \u2212 ")),
             ("two hyphens", p.replace(" - ", " -- ")),
             ("multiplication sign", p.replace("2x4", "2\u00d74")),
             ("spaces, a tab, a double space and blank lines",
              "\n  " + p.replace("one board", "one  \tboard").replace("\n", " \t\n\n") + "\n\n"),
             ("everything a WordPress paragraph block did at once",
              'struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \u201csafe\u201d 2\xd74, 5\u2032 7\u2033 long \u2014 it\u2019s fine\u2026\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.'),
             ("apostrophe removed", p.replace("it's", "its")),
             ("one full stop removed", p.replace("fine...", "fine..")),
             ("dollar sign removed", PLAN.replace("$180", "180")),
             ("two-em dash, not in the list", p.replace(" - ", " \u2e3a ")),
             ("fullwidth hyphen, not in the list", p.replace(" - ", " \uff0d ")),
             ("guillemets, not in the list", p.replace('"safe"', "\u00absafe\u00bb")),
             ("trailing U+0085, not whitespace", p + "\u0085"),
             ("trailing U+FEFF, not whitespace", p + "\ufeff"),
             ("narrow no-break space, not in the list", p.replace("one board", "one\u202fboard")),
             ("accent added", p.replace("fine", "fin\u00e9")),
             ("typed (tm)", p.replace("Long enough.", "Long enough (tm).")),
             ("trade mark sign", p.replace("Long enough.", "Long enough \u2122.")),
             ("empty", ""), ("one letter", "a"),
             ("a long line", "nucleus: " + "x" * 300)]
    return [{"case": c, "text": t, "sha256": reader.entry_hash(t)} for c, t in cases]


def entry(**change):
    lines = dict(struck="2026-12-07 20:00 UTC", transmitted="2026-12-07 20:01 UTC",
                 identity="Jane Smith+0000-0002-1825-0097", nucleus="100 IBM at $180, a buy.",
                 input="two quarters of public filings", method="reading of the filings",
                 scaling="inapplicable", transmit="public", output="Margins rose.")
    extra = change.pop("extra", [])
    drop = change.pop("drop", [])
    lines.update(change)
    return "\n".join(["%s: %s" % (k, v) for k, v in lines.items() if k not in drop] + extra)


def validate_cases():
    cases = [
        ("conforming, the plan's vector", PLAN, True),
        ("conforming, every optional line", entry(extra=[
            "engagement: days", "substrate: person",
            "links: references https://example.org/judgmentprotocol#2026-11-01T12:00Z",
            "links: refutes https://example.org/judgmentprotocol#2026-11-02T12:00Z-2",
            "data: https://doi.org/10.5281/zenodo.0000000", "seq: 2"]), True),
        ("field names and fixed values in capitals", entry(transmit="Public").replace(
            "nucleus:", "NUCLEUS:").replace("scaling: inapplicable", "Scaling: Inapplicable"), True),
        ("a free line is allowed", entry(extra=["confidence: high", "note: a free line"]), True),
        ("stray text is noted, not an error", entry(extra=["just some words with no field name"]), True),
        ("no end marker on a page", entry(), False),
        ("no end marker on a social post", entry(), True),
        ("nucleus missing", entry(drop=["nucleus"]), True),
        ("nucleus empty", entry(nucleus=""), True),
        ("a required field misspelled", entry(drop=["nucleus"], extra=["nucleas: 100 IBM"]), True),
        ("a facet misspelled", entry(drop=["method"], extra=["methd: reading"]), True),
        ("a facet missing", entry(drop=["scaling"]), True),
        ("a facet empty", entry(output=""), True),
        ("a field twice", entry(extra=["nucleus: a second one"]), True),
        ("transmit: default", entry(transmit="default"), True),
        ("transmit: private", entry(transmit="private"), True),
        ("transmit: group", entry(transmit="group: the desk"), True),
        ("transmit: group with no name", entry(transmit="group:"), True),
        ("transmit: delayed-public", entry(transmit="delayed-public: 90 days"), True),
        ("transmit: withheld", entry(transmit="withheld"), True),
        ("transmit: an old value", entry(transmit="public at strike"), True),
        ("second precision", entry(struck="2026-12-07 20:00:15 UTC", transmitted="2026-12-07 20:00:15 UTC"), True),
        ("centisecond precision", entry(struck="2026-12-07 20:00:15.25 UTC",
                                        transmitted="2026-12-07 20:00:15.30 UTC"), True),
        ("finer than a centisecond", entry(struck="2026-12-07 20:00:15.259 UTC"), True),
        ("one decimal digit", entry(struck="2026-12-07 20:00:15.2 UTC"), True),
        ("Z and T accepted", entry(struck="2026-12-07T20:00Z", transmitted="2026-12-07t20:01 utc"), True),
        ("not a time", entry(struck="yesterday"), True),
        ("no time zone", entry(struck="2026-12-07 20:00"), True),
        ("month 13", entry(struck="2026-13-07 20:00 UTC"), True),
        ("30 February", entry(struck="2026-02-30 20:00 UTC"), True),
        ("29 February in a leap year", entry(struck="2024-02-29 20:00 UTC", transmitted="2024-02-29 20:01 UTC"), True),
        ("29 February in 1900", entry(struck="1900-02-29 20:00 UTC"), True),
        ("hour 24", entry(struck="2026-12-07 24:00 UTC"), True),
        ("second 60", entry(struck="2026-12-07 20:00:60 UTC"), True),
        ("transmitted earlier than struck", entry(transmitted="2026-12-07 19:59 UTC"), True),
        ("same minute at different precisions",
         entry(struck="2026-12-07 20:00:45 UTC", transmitted="2026-12-07 20:00 UTC"), True),
        ("an earlier minute at different precisions",
         entry(struck="2026-12-07 20:01 UTC", transmitted="2026-12-07 20:00:59 UTC"), True),
        ("identity: anonymous", entry(identity="anonymous (institution: Acme Bank (EU))"), True),
        ("identity: anonymous with no institution", entry(identity="anonymous"), True),
        ("identity: a key", entry(identity="k3y-77 (institution: Acme)"), True),
        ("identity: a key with no institution", entry(identity="k3y-77"), True),
        ("identity: a bad checksum", entry(identity="Jane Smith+0000-0000-0000-0000"), True),
        ("identity: an X check digit", entry(identity="Stephen Hawking+0000-0002-9079-593X"), True),
        ("identity: a bare ORCID", entry(identity="0000-0002-1825-0097"), True),
        ("identity: name and ORCID another way", entry(identity="Jane Smith, ORCID 0000-0002-1825-0097"), True),
        ("identity: an orcid.org address", entry(identity="Jane Smith https://orcid.org/0000-0002-1825-0097"), True),
        ("identity: two ORCIDs", entry(identity="0000-0002-1825-0097 and 0000-0002-9079-593X"), True),
        ("links: an unknown relation", entry(extra=["links: likes https://example.org/x"]), True),
        ("links: no address", entry(extra=["links: endorses"]), True),
        ("data: not a DOI", entry(extra=["data: see my website"]), True),
        ("data: a bare DOI", entry(extra=["data: 10.5281/zenodo.21198473"]), True),
        ("seq: zero", entry(extra=["seq: 0"]), True),
        ("seq: a word", entry(extra=["seq: two"]), True),
        ("engagement: not on the list", entry(extra=["engagement: years"]), True),
        ("substrate: human", entry(extra=["substrate: human"]), True),
        ("fields run together on one line", entry().replace("\n", " "), True),
        ("a trailing U+0085 on a value", entry(output="Margins rose.\u0085"), True),
        ("a trailing U+FEFF on a value", entry(seq_="x").replace("seq_: x", "seq: 2\ufeff"), True),
        ("a non-breaking space inside a field name", entry().replace("nucleus:", "nucleus\u00a0:"), True),
        ("a colon in a value", entry(nucleus="ratio 3:1, a buy: yes"), True),
        ("a line that is only a colon", entry(extra=[": nothing"]), True),
        ("empty", "", True),
    ]
    out = []
    for name, text, _ in cases:
        kind, terminated = "page", True
        if name == "no end marker on a page":
            terminated = False
        if name == "no end marker on a social post":
            kind, terminated = "social", False
        v = reader.validate(text, kind, terminated)
        out.append({"case": name, "text": text, "kind": kind, "terminated": terminated,
                    "conforming": v["conforming"], "errors": v["errors"], "notes": v["notes"],
                    "fragment": v["fragment"], "key": v["key"]})
    return out


def compose_cases():
    import terminal
    cases = [
        ("the least", dict(identity="anonymous (institution: X)", nucleus="n", input="i", method="m",
                           scaling="inapplicable", transmit="public", output="o"), 1),
        ("every optional line, seq 3", dict(
            identity="Jane Smith+0000-0002-1825-0097", nucleus="100 IBM at $180, a buy.",
            input="two quarters of public filings", method="reading", scaling="inapplicable",
            transmit="group: the desk", output="Margins rose.", engagement="days", substrate="person",
            links=["references https://example.org/judgmentprotocol#2026-11-01T12:00Z",
                   "refutes https://example.org/judgmentprotocol#2026-11-02T12:00Z-2"],
            data="10.5281/zenodo.21198473"), 3),
        ("fields left out", dict(identity="k3y (institution: X)", nucleus="n"), 1),
        ("two free lines for a handle, seq 2", dict(
            identity="Jane Smith+0000-0002-1825-0097", nucleus="n", input="i", method="m",
            scaling="inapplicable", transmit="public", output="o", data="10.5281/zenodo.21198473",
            free=["x: @janesmith", "linkedin: jane-smith"]), 2),
    ]
    out = []
    for name, fields, seq in cases:
        inner = terminal.compose(fields, "2026-12-07 20:00 UTC", "2026-12-07 20:01 UTC", seq)
        out.append({"case": name, "fields": fields, "struck": "2026-12-07 20:00 UTC",
                    "transmitted": "2026-12-07 20:01 UTC", "seq": seq, "inner": inner,
                    "wrapped": terminal.wrap(inner), "sha256": reader.entry_hash(inner)})
    return out


def build():
    return {"about": "Shared cases for reader.py and site_src/terminal/rules.js. "
                     "Written by tests/make_vectors.py from the reader's own answers.",
            "hash_rule": reader.HASH_RULE, "hash": hash_cases(), "validate": validate_cases(),
            "compose": compose_cases()}


if __name__ == "__main__":
    path = os.path.join(os.path.dirname(__file__), "vectors.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(build(), f, ensure_ascii=True, indent=1)
        f.write("\n")
    data = build()
    print("%s: %d hash cases, %d entry cases, %d compose cases" % (
        path, len(data["hash"]), len(data["validate"]), len(data["compose"])))
