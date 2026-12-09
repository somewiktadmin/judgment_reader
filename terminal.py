#!/usr/bin/env python3
"""Judgment Terminal v0, the smallest terminal.

Helps one person write one conformant entry under the Judgment Protocol v2.0
and publish it on their own site. Runs on the user's machine. Stores nothing
anywhere else.

It does NOT validate or hash with its own rules: it imports the reader's
`validate` and `entry_hash`, so the terminal and the reader can never disagree.
A wrong entry cannot be produced, because the reader refuses it before Strike.

Copyright (C) 2026 Susarb LLC
License: GNU AGPL v3, same repository as the reader, sharing its code.
"""

import argparse
import datetime as dt
import json
import os
import subprocess
import sys

import reader  # the single source of truth for the rules and the hash

TERMINAL_VERSION = "v0"

# Field order as published. The reader does not care about order; this is for
# a human reading the entry. Timestamps and identity first, then the judgment,
# then the facets, then the optional lines.
FACETS = ("input", "method", "scaling", "transmit", "output")
OPTIONAL_SINGLE = ("engagement", "substrate", "data")
PROMPT_HELP = {
    "nucleus": "the judgment itself, in one line (a price where there is one)",
    "identity": "Name+ORCID, or  key (institution: X), or  anonymous (institution: X)",
    "input": "what you took in: the evidence read before judging",
    "method": "how you reasoned from the input to the judgment",
    "scaling": "what follows at scale if the judgment is right",
    "transmit": "disposition: public / private / group: <name> / delayed-public: <date or duration>",
    "output": "the fuller statement of what you concluded",
    "engagement": "glance / hours / days / weeks / months   (optional)",
    "substrate": "person / model / hybrid   (optional)",
    "data": "a Zenodo DOI or URL for the detail   (optional)",
}


# ---- building an entry (no rules here; just text assembly) ------------------

def compose(fields, struck, transmitted, seq=1):
    """Return the entry's inner text (the part between the markers)."""
    lines = ["struck: " + struck, "transmitted: " + transmitted,
             "identity: " + fields.get("identity", ""),
             "nucleus: " + fields.get("nucleus", "")]
    for name in FACETS:
        lines.append("%s: %s" % (name, fields.get(name, "")))
    for name in ("engagement", "substrate"):
        if fields.get(name):
            lines.append("%s: %s" % (name, fields[name]))
    for ln in fields.get("links", []):
        lines.append("links: " + ln)
    if fields.get("data"):
        lines.append("data: " + fields["data"])
    for ln in fields.get("free", []):   # free lines, each "name: value"
        lines.append(ln)
    if seq and seq > 1:
        lines.append("seq: %d" % seq)
    return "\n".join(lines)


def wrap(inner):
    return "#JudgmentTensor\n" + inner + "\n#JudgmentTensorEnd"


def stamp_now(precision="minute"):
    now = dt.datetime.now(dt.timezone.utc)
    if precision == "centisecond":
        return now.strftime("%Y-%m-%d %H:%M:%S.") + "%02d UTC" % (now.microsecond // 10000)
    if precision == "second":
        return now.strftime("%Y-%m-%d %H:%M:%S UTC")
    return now.strftime("%Y-%m-%d %H:%M UTC")


def check(inner):
    """Validate the inner text with the reader. Returns the reader's verdict."""
    return reader.validate(inner, kind="page", terminated=True)


# ---- the local record (the user's own, never sent anywhere) ----------------

def load_record(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def next_seq(record, identity, struck):
    """seq separates entries with the same identity and the same struck time.

    Count one per strike (the published=False line); the later published=True
    line for the same strike is not a separate entry.
    """
    n = sum(1 for e in record if e.get("identity") == identity
            and e.get("struck") == struck and e.get("published") is False)
    return n + 1


def append_record(path, entry):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


# ---- output: clipboard or a file -------------------------------------------

def to_clipboard(text):
    for cmd in (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"],
                ["xsel", "--clipboard", "--input"], ["clip.exe"], ["clip"]):
        try:
            p = subprocess.run(cmd, input=text.encode("utf-8"),
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if p.returncode == 0:
                return cmd[0]
        except (FileNotFoundError, OSError):
            continue
    return None


# ---- interactive flow ------------------------------------------------------

def ask(name, required=False):
    hint = PROMPT_HELP.get(name, "")
    while True:
        val = input("  %s:%s " % (name, (" (%s)" % hint) if hint else "")).strip()
        if val or not required:
            return val
        print("    %s is required." % name)


def gather_interactive():
    print("\nJudgment Terminal %s. Write one entry.\n"
          "Required: nucleus, identity, and the five facets (leave a facet blank\n"
          "to give it a reason: inapplicable / unknown / withheld / default).\n"
          % TERMINAL_VERSION)
    fields = {}
    fields["nucleus"] = ask("nucleus", required=True)
    fields["identity"] = ask("identity", required=True)
    for name in FACETS:
        val = ask(name)
        if not val:
            val = ask("%s reason (inapplicable/unknown/withheld/default)" % name,
                      required=True)
        fields[name] = val
    for name in OPTIONAL_SINGLE:
        val = ask(name)
        if val:
            fields[name] = val
    links = []
    print("  links: zero or more 'builds-on|endorses|refutes|references <url>'. "
          "Blank line to stop.")
    while True:
        ln = input("    links: ").strip()
        if not ln:
            break
        links.append(ln)
    if links:
        fields["links"] = links
    return fields


def clean_links(fields):
    """Take tracking tags off the addresses in links: lines. The #fragment stays:
    in a link it is the address of the entry pointed at."""
    out = []
    for ln in fields.get("links", []):
        relation, _, target = ln.strip().partition(" ")
        cleaned, removed = reader.clean_url(target, keep_fragment=True)
        if removed:
            print("Link address used: %s\n  (left off: %s)" % (cleaned, ", ".join(removed)))
        out.append((relation + " " + cleaned).strip())
    if out:
        fields["links"] = out
    return fields


# ---- the run ---------------------------------------------------------------

def produce(fields, record_path, page_url, precision, out_file,
            use_clipboard, assume_yes, now_fn=stamp_now):
    """Strike, then publish: returns (inner, wrapped, hash, verdict) or None."""
    # 1. A wrong entry cannot be produced: field-check before Strike, using
    #    provisional timestamps so only field problems surface.
    prov = compose(fields, now_fn(precision), now_fn(precision), seq=1)
    v = check(prov)
    field_errs = [e for e in v["errors"]
                  if not e.startswith(("struck", "transmitted"))
                  and "transmitted is earlier" not in e]
    if field_errs:
        print("\nThis entry would be rejected. Fix before striking:")
        for e in field_errs:
            print("  - " + e)
        return None

    # 2. Strike: lock struck at this moment; record it as struck.
    if not assume_yes and input("\nStrike now? [y/N] ").strip().lower() != "y":
        print("Not struck.")
        return None
    struck = now_fn(precision)
    record = load_record(record_path)
    seq = next_seq(record, fields["identity"], struck)
    append_record(record_path, {"struck": struck, "identity": fields["identity"],
                                "seq": seq, "published": False})
    print("Struck %s%s." % (struck, "  (seq %d)" % seq if seq > 1 else ""))

    # 3. Publish: transmitted now (never earlier than struck), final check.
    if not assume_yes and input("Publish now? [y/N] ").strip().lower() != "y":
        print("Struck but not published. It is in your record; re-run to publish a "
              "new entry (struck cannot be edited).")
        return None
    transmitted = now_fn(precision)
    if transmitted < struck:          # same-precision string compare is safe here
        transmitted = struck
    inner = compose(fields, struck, transmitted, seq)
    v = check(inner)
    if not v["conforming"]:
        print("\nThe reader rejected the final entry (unexpected):")
        for e in v["errors"]:
            print("  - " + e)
        return None
    wrapped = wrap(inner)
    digest = reader.entry_hash(inner)

    # 4. Hand it over.
    print("\n" + "-" * 60)
    print(wrapped)
    print("-" * 60)
    print("sha-256: " + digest)
    if v["notes"]:
        print("notes:")
        for n in v["notes"]:
            print("  - " + n)

    delivered = None
    if out_file:
        with open(out_file, "w", encoding="utf-8") as f:
            f.write(wrapped + "\n")
        delivered = "written to " + out_file
    elif use_clipboard:
        tool = to_clipboard(wrapped)
        delivered = "copied to clipboard" if tool else None
    if delivered:
        print("\n" + delivered + ".")
    else:
        print("\n(No clipboard tool found and no --out given; copy the block above.)")

    where = page_url or "[theirdomain]/judgmentprotocol"
    print("Paste it at %s, or into a post." % where)
    if page_url:
        print("Then save the page so its strike time is on the public record:")
        print("  https://web.archive.org/save/" + page_url)
    print("Do that within 24 hours of publishing.")

    # update the record with the published result
    append_record(record_path, {"struck": struck, "identity": fields["identity"],
                                "seq": seq, "published": True, "hash": digest,
                                "fragment": v.get("fragment")})
    return inner, wrapped, digest, v


def parse_field_args(pairs):
    fields = {}
    for p in pairs or []:
        if "=" not in p:
            raise SystemExit("--field expects name=value, got %r" % p)
        k, _, val = p.partition("=")
        k = k.strip()
        if k == "links":
            fields.setdefault("links", []).append(val)
        else:
            fields[k] = val
    return fields


def main(argv=None):
    ap = argparse.ArgumentParser(description="Judgment Terminal v0")
    ap.add_argument("--record", default=os.path.expanduser("~/.judgment-terminal/struck.jsonl"),
                    help="your local record of struck entries (never sent anywhere)")
    ap.add_argument("--page-url", help="the page you will publish to (for the address and the archive link)")
    ap.add_argument("--precision", choices=("minute", "second", "centisecond"),
                    default="minute", help="timestamp precision (default minute)")
    ap.add_argument("--out", help="write the entry to this file instead of the clipboard")
    ap.add_argument("--no-clipboard", action="store_true")
    ap.add_argument("--field", action="append",
                    help="name=value, for non-interactive use (repeat; links may repeat)")
    ap.add_argument("--yes", action="store_true",
                    help="strike and publish without prompting (non-interactive)")
    args = ap.parse_args(argv)

    if args.page_url:
        args.page_url, removed = reader.clean_url(args.page_url)
        if removed:
            print("Page address used: %s\n  (left off: %s)" % (args.page_url, ", ".join(removed)))
        advice = reader.url_advice(args.page_url)
        if advice:
            print("That page address will not work: " + advice + ".")
            return 1

    fields = parse_field_args(args.field) if args.field else gather_interactive()
    fields = clean_links(fields)
    result = produce(fields, args.record, args.page_url, args.precision,
                     args.out, not args.no_clipboard, args.yes)
    return 0 if result else 1


if __name__ == "__main__":
    sys.exit(main())
