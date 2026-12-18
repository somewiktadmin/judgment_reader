> **This repository has moved.** The Judgment Protocol reader, registry and site are now kept at
> https://github.com/Susarb/judgment_reader, which holds the whole history of this one and everything since.
> This copy stopped at v0.5.10 (9 December 2026). Its daily run is switched off and it is no longer updated.

# Judgment Protocol reader, prototype v0.1

Python 3, standard library only. Fetches each approved participant's page, extracts the entries, validates them against the v2.0 field list, hashes them, stores them in SQLite, and writes a static registry page plus one JSON export with its hash beside it.

## Run

    python3 reader.py demo                      # builds demo_site/ from built-in sample pages
    python3 -m unittest discover -s tests       # offline tests
    python3 reader.py run --participants participants.json --db store.sqlite --out site
    python3 reader.py check https://example.org/judgmentprotocol entry.txt   # does my paste match?

Upload the contents of the output folder (index.html, export.json, export.json.sha256) to any static host; in the site it is `site/registry/`. Run daily from cron or a scheduled GitHub Actions workflow.

`participants.json` is the registry: a list of `{orcid, name, url, added, status, kind}`. Only `status: "approved"` rows are fetched, so hand approval is just editing that word. `kind` is `page` (end marker required) or `social` (end marker optional).

## The site

`python3 build_site.py --out site` writes the pages that are not the registry: home (`/`), the specification (`/spec/`, from `site_src/spec.md`), the November 2025 text under its dated note (`/archive/v1.2/`, from `site_src/archive_v1_2.md`) and the terminal (`/terminal/` and `/terminal/form/`). The reader then writes the registry into `site/registry/`. The scheduled workflow does both.

The two long pages are documents and are served as written; a test checks them word for word against their sources. Every page uses the registry page's stylesheet and makes no request to any other host. Links are relative, so the site works at any address. The header of every page is `site_src/logo.svg`, served as a file. The specification's Markdown source is served beside its page at `/spec/spec.md`. The characters of the section 8 hash rule, by code point, are in `tests/CONNEL_JP_Section_8_Code_Points_And_Vectors_V1_2_2026-12-09.md`.

The terminal is `/terminal/`: the entry is filled in on its own drawing, one centered popup for each part (`site_src/terminal/drawing.js`). One link there, "plain form", leads to `/terminal/form/`, the same fields and checks as an ordinary form for phones, keyboards and screen readers. Every entry struck on either is kept in the browser's own storage, sent nowhere, so that it can be published later; the page lists them under "your struck entries". Its rules are `site_src/terminal/rules.js`, a second writing of the reader's rules in JavaScript. `tests/vectors.json` is the one file of cases that both must pass: hashes, whole entries with their exact messages, and assembled entries. `python3 tests/make_vectors.py` rewrites it from the reader's answers, on purpose, when a rule changes; `node tests/test_rules.js` checks the JavaScript against it, and the Python tests run that too when node is installed.

On the day the site goes live: fill `[GO-LIVE DATE]` in `site_src/spec.md` (two places) and `[go-live date]` in `site_src/archive_v1_2.md` (two places), set `NOINDEX = False` in `reader.py`, and set the custom domain under the repository's Settings, Pages.

## Rules built in

- Markers `#JudgmentTensor` / `#JudgmentTensorEnd` and the earlier `#beierTensor` / `#BeierTensorEnd` (also the `judgement` spelling), case-insensitive, matched as whole tokens. Both names are accepted in any pairing, with no note or warning.
- Old-style wrappers `#beierprotocol`, `#judgmentprotocol` and `#judgementprotocol` are also read: the same tag opens and closes the entry, and it must stand alone on its line. They are accepted without comment, like every earlier marker.
- Identity is read forgivingly: a bare ORCID takes its name from the registry row for the page, and a name and ORCID written another way (`Name ORCID`, `Name, ORCID ...`) is read as `Name+ORCID`. Each case adds a note. The ORCID checksum is still enforced.
- Names are checked against orcid.org (the public API, one request per ORCID per run): a missing name is filled in from the ORCID record, and a written name that disagrees with the record gets a `name mismatch` note. Neither is an error. `--no-orcid-lookup` switches this off.
- One `name: value` per line; names case-insensitive; unknown names kept as free lines.
- Required: `struck`, `transmitted`, `identity`, `nucleus`. Present as a line, with a typed reason if empty: `input`, `method`, `scaling`, `transmit`, `output`. Optional: `links`, `data`, `seq`, `engagement`, `substrate` (`human` is read as `person`).
- `transmit` is one of `public`, `private`, `group: <name>`, `delayed-public: <date or duration>`. `default` means public and is the only reason this field admits. Anything else is an error; the entry is still kept and shown. The fixed values are case-insensitive.
- Times: minute, second or centisecond precision as written, nothing padded; finer than a centisecond is truncated; `transmitted` is checked against `struck` at the coarser precision.
- Identity: `Name+ORCID` (format and checksum checked), `key (institution: X)`, `anonymous (institution: X)`.
- Hash: SHA-256 of the text between the markers, markers excluded, after section 8 as blessed by Greg on 4 December 2026. The substance of an entry has to change for its hash to change. In order: line endings to LF; non-breaking space (U+00A0), vertical tab and form feed to a space; every quote-like character to the ASCII character it stands in for (straight and curly double quotes, the double prime and the double low-9 quote to `"`; straight and curly single quotes, the apostrophe, the backtick, the single prime, the okina and the single low-9 quote to `'`; by code point, U+201C, U+201D, U+201E and U+2033 to `"`, and U+2018, U+2019, U+201A, U+0060, U+2032 and U+02BB to `'`), never deleted, so `can't` is not `cant`; the ellipsis character to three periods, each of seven dashes (U+2010 hyphen, U+2011 non-breaking hyphen, U+2012 figure dash, U+2013 en dash, U+2014 em dash, U+2015 horizontal bar, U+2212 minus sign) to a hyphen and a run of hyphens to one, the multiplication sign to `x`; then each line trimmed, runs of spaces and tabs to one space, empty lines dropped, joined with LF. Everything else passes through untouched, by design: `! ? , . ; : [ ] ~ / \ | { } * & ^ % $ # @ ( ) + = < >` are financially relevant, so `1.5` is not `15` and `$180` is not `180`. The trade mark, copyright and registered signs and their typed forms `(tm)`, `(c)`, `(r)` are left alone as well. No other quote, dash or space character is touched: the lists are exact, so that a second implementation cannot disagree. This is for the hash only: what the page shows is the text as published. A store written under an earlier hash rule is emptied on the next run.
- Whose entry: a page that takes comments or replies can carry an entry its owner did not write. An entry whose `identity:` is not the ORCID the page is listed under (another ORCID, an anonymous or pseudonymous identity, or one that cannot be read) is kept and shown after the participant's own entries, with Greg's note: "identity is not this page's registrant; shown here, not attributed to them." `export.json` carries this as `identity_differs`. The reader flags; it does not hide and it does not decide.
- Non-conforming entries are kept and shown with the reasons. A changed entry keeps both versions. A failed fetch keeps everything already stored.
- The registry page draws each entry as page 1 of the chart pack draws the record: a hexagon in outline, the nucleus in a circle at its center, and the six facets named outside the six sides (the hexagon stands on a point, like the tensor symbol; identity is the upper-left slope, and input, method, output, scaling and transmit follow clockwise). Black and white only. All seven are buttons that open their detail; things to fix and notes are shown on the part they belong to. Without JavaScript the seven details are listed in full.
- Output has no ranking and no scores. An entry that links to another is shown beside the target with its method line.

- The tensor symbol, the mark of the page and the series, heads the registry page and is its tab icon. It is Greg's own artwork, kept unchanged in `mark/` (six vector files); the reader copies the red one to `symbol.svg` and the white-on-red one to `favicon.svg`.

- Addresses are cleaned wherever one is given (a registered page, the terminal's page address, a `links:` target, `reader.py check`): the well-known tracking tags such as `utm_...`, `_gl` and `fbclid` are left off, and a page address loses its `#fragment`. An address the reader cannot use, such as a WordPress.com Reader link, gets a plain sentence saying which address to use.

## Known limits of v0.1

- Archive: the earliest capture of the page is recorded, which shows when the page was first captured, not that a given entry was on it then. To prove a strike time the reader should look for the earliest capture containing the entry's text. Not built.
- The Archive and live-fetch code has not run against the real network. It is written to the Archive's CDX interface and to `robots.txt`, but only the parsing, validation, storage and output are tested.
- ORCID existence and control are not checked online.
- A social post that flattens line breaks into one line is not reconstructed.
- No registration form. Rows are added by editing `participants.json`.

## License

Author: Connel H. E. MacKenzie. Copyright (C) 2026 Susarb LLC

The reader, registry and terminal code are licensed under the GNU Affero General Public License, version 3. See `LICENSE`.
