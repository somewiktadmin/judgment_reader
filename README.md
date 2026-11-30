# Judgment Protocol reader, prototype v0.1

Python 3, standard library only. Fetches each approved participant's page, extracts the entries, validates them against the v2.0 field list, hashes them, stores them in SQLite, and writes a static registry page plus one JSON export with its hash beside it.

## Run

    python3 reader.py demo                      # builds demo_site/ from built-in sample pages
    python3 -m unittest discover -s tests       # 32 offline tests
    python3 reader.py run --participants participants.json --db store.sqlite --out site

Upload the contents of `site/` (index.html, export.json, export.json.sha256) to any static host. Run daily from cron or a scheduled GitHub Actions workflow.

`participants.json` is the registry: a list of `{orcid, name, url, added, status, kind}`. Only `status: "approved"` rows are fetched, so hand approval is just editing that word. `kind` is `page` (end marker required) or `social` (end marker optional).

## Rules built in

- Markers `#beierTensor` / `#BeierTensorEnd` and `#judgementTensor` / `#JudgementTensorEnd` (also the `judgment` spelling), case-insensitive, matched as whole tokens.
- One `name: value` per line; names case-insensitive; unknown names kept as free lines.
- Required: `struck`, `transmitted`, `identity`, `nucleus`. Present as a line, with a typed reason if empty: `input`, `method`, `scaling`, `transmit`, `output`, and also `engagement` and `substrate` (`human` is read as `person`). Optional: `links`, `data`, `seq`.
- Times: minute, second or centisecond precision as written, nothing padded; finer than a centisecond is truncated; `transmitted` is checked against `struck` at the coarser precision.
- Identity: `Name+ORCID` (format and checksum checked), `key (institution: X)`, `anonymous (institution: X)`.
- Hash: SHA-256 of the text between the markers, markers excluded, LF line endings, edges trimmed.
- Non-conforming entries are kept and shown with the reasons. A changed entry keeps both versions. A failed fetch keeps everything already stored.
- Output has no ranking and no scores. An entry that links to another is shown beside the target with its method line.

## Known limits of v0.1

- Archive: the earliest capture of the page is recorded, which shows when the page was first captured, not that a given entry was on it then. To prove a strike time the reader should look for the earliest capture containing the entry's text. Not built.
- The Archive and live-fetch code has not run against the real network. It is written to the Archive's CDX interface and to `robots.txt`, but only the parsing, validation, storage and output are tested.
- ORCID existence and control are not checked online.
- A social post that flattens line breaks into one line is not reconstructed.
- No registration form. Rows are added by editing `participants.json`.
- Licence line in the source is a placeholder until the AGPL / GPL question is settled.
