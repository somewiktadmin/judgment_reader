# The Judgment Protocol: Specification v2.0

Published [GO-LIVE DATE] December 2026. Formerly the Beier Protocol. Created by Gregory Caldwell Beier, ORCID 0009-0008-3263-2447. The specification is licensed CC BY 4.0. Entries are CC0.

**Status.** This specification is at version 2.0, with one reader and registry implementation, at github.com/somewiktadmin/judgment_reader. A standard is what it becomes when a second party implements it. The record format follows the deposited specification 2026bc (https://doi.org/10.5281/zenodo.21198473). Where this page and 2026bc differ, this page is wrong and will be corrected.

**What it is.** A publishing convention for judgments, in plain UTF-8 text. Anyone publishes a judgment record on their own site, or in any public medium, in the format below. This page calls a judgment record an entry. The internet is the platform. judgmentprotocol.org holds this specification, a registry of participants, and a reader that fetches what registered participants have published, hashes it, and shows it. Nothing is uploaded to judgmentprotocol.org. There are no accounts and no moderation. The deposited papers are at susarb.com/papers and in full text at library.susarb.com.

**No official scorer.** The protocol has none. Anyone may score any entry by publishing an entry that links to it and states its method.

**Entries are not edited.** Once published and archived, an entry is not changed. A correction is a new entry that links to the old one.

### 1. Where entries go

Publish entries at [yourdomain]/judgmentprotocol, or in any public medium. A page at [yourdomain]/beierprotocol works equally well. The registry takes the URL of your page, which can be at any depth on your site. The reader fetches only registered URLs. At launch the registry lists pages by ORCID; a page under a pseudonymous key or an institution cannot yet be registered, though entries under those identities are valid on any registered page. An entry on a registered page whose `identity:` is not the page's registrant is kept and shown with a note saying so; the registry does not attribute it to the registrant. Known limits: some hosts refuse readers by name (ProBoards, at the time of writing), so entries there cannot be read; a new WordPress.com site blocks readers until it is made public, and its home page can serve stale text, so register the post's own address.

### 2. Markers

- An entry starts at `#JudgmentTensor` and ends at `#JudgmentTensorEnd`. Markers are case-insensitive.
- The deposited specification 2026bc names this record the Beier Tensor; entries published under the earlier markers remain valid. The earlier markers are `#beierTensor` and `#BeierTensorEnd`; the v1.2 wrapper `#beierprotocol`, `#judgmentprotocol` or `#judgementprotocol`, standing alone on a line before and after the entry; and the spellings `#judgementTensor` and `#judgementTensorEnd`. A reader accepts all of them without comment.
- On a page, the end marker is required.
- On a social post, the end marker may be left out where the end of the post ends the entry.
- One entry per post. Do not thread entries.

### 3. Fields

One `name: value` per line, one line per field. Field names are case-insensitive, and so are the fixed values this page lists for `transmit:`, `engagement:`, `substrate:`, the four reasons and the four link relations; `Public` and `public` are the same value. Everything else in a value is kept as written.

**Required:** `struck:`, `transmitted:`, `identity:`, `nucleus:`.

**Present as a line, and may be empty with a reason:** `input:`, `method:`, `scaling:`, `transmit:`, `output:`. An empty field gives its reason: `inapplicable`, `unknown`, `withheld` or `default`.

**Optional:** `links:`, `data:`, `engagement:`, `substrate:`, `seq:`.

**Free lines:** any other `name: value` line is allowed and is not part of the specification. The optional fields of v1.2 (fund, lead, team, role, department, title, note, disclaimer, confidence, stakes, timeline, intent) are free lines.

What each field holds:

- `struck:` the moment the judgment was committed, to the precision the writer chooses (section 4).
- `transmitted:` the moment it was made readable. It may be later than `struck:`, and is never earlier.
- `identity:` see section 5.
- `nucleus:` the judgment itself: the price, where the judgment is a transaction or a quote; otherwise the judgment event in one line.
- `output:` the fuller statement of what the striker concluded.
- `input:` what the striker took in, the evidence read before judging.
- `method:` how the striker reasoned from the input to the judgment.
- `scaling:` the risk and reward of scaling. For a technology, its risk and reward as it scales up, in speed and in size, and what it interacts with as it does; for a judgment with no technology in it, what follows at scale if the judgment is right. `inapplicable` where nothing scales.
- `transmit:` the disposition of the entry, one of `public`, `private`, `group: <name>`, `delayed-public: <date or duration>`. Empty with the reason `default` means `public`; `default` is the only reason this field admits, and any other value does not conform. The time of transmission is `transmitted:` and nowhere else. The disposition records the striker's intent. A reader shows every entry it finds on a registered page, with the disposition beside it; it hides nothing and delays nothing, because what is on the page is what the striker published.
- `links:` zero or more lines, each one of `builds-on`, `endorses`, `refutes` or `references`, followed by the URL of an earlier entry. A score of an earlier entry is an entry that links to it and states its method in `method:`.
- `data:` a Zenodo DOI or URL for the detailed material.
- `engagement:` one of `glance`, `hours`, `days`, `weeks`, `months`.
- `substrate:` the judgment substrate, meaning what produced the judgment: one of `person`, `model`, `hybrid`.
- `seq:` a whole number, 1 or more, default 1. It separates entries with the same identity and the same `struck:` time, as written, on one page.

### 4. Timestamps

All times are UTC. The writer chooses the precision, and nothing is padded or filled in:

- minute: `2026-11-20 18:30 UTC`
- second: `2026-11-20 18:30:15 UTC`
- centisecond: `2026-11-20 18:30:15.25 UTC` (exactly two decimal digits)

A stamp means the moment lies somewhere within the interval it names, so `18:30` means some time in that minute. Writers who publish many entries in quick succession, such as large institutions, will want the finer forms. Others need nothing finer than the minute. Precision finer than a centisecond is truncated, not rounded.

`transmitted:` is never earlier than `struck:`. When the two are written at different precisions, they are compared at the coarser one.

### 5. Identity

`identity:` takes one of three forms:

- `Name+ORCID`, for example `Jane Smith+0000-0002-1825-0097` (the ORCID shown is ORCID's own sample record).
- A persistent pseudonymous key followed by an institution: `key (institution: X)`.
- `anonymous (institution: X)`.

An institution given with a pseudonymous key or `anonymous` is a claim and is not verified.

### 6. Linking to an entry

An entry is addressed by the URL of its page, then `#`, then its `struck:` time as written, in the form `YYYY-MM-DDTHH:MMZ`, `YYYY-MM-DDTHH:MM:SSZ` or `YYYY-MM-DDTHH:MM:SS.CCZ`. For `seq:` 2 or more, add `-` and the number. For example: `https://example.org/judgmentprotocol#2026-11-01T12:00Z` and `https://example.org/judgmentprotocol#2026-11-01T12:00Z-2`.

### 7. Proving strike time

Within 24 hours of publishing, save the page at https://web.archive.org/save. The Archive's earliest capture of the page is the public record of when the entry existed. The Archive records to the second, so nothing finer than a second can be checked against it.

**Withholding the content.** A striker who must not publish the content at strike time publishes a commitment instead. The withheld entry is written in full at strike, including a free line `salt:` holding at least thirty-two random letters and digits, so that its hash cannot be found by guessing its contents; its `transmit:` is `delayed-public` with the release date; its `struck:` is the strike time; its `seq:` is the next after the commitment's; and its `links: builds-on` line already names the commitment's address, which is the page URL and the strike time and so is known at strike. Only `transmitted:` is left out, since the release time is not known. The commitment hash is the SHA-256 of that entry prepared as in section 8 without a `transmitted:` line. The commitment entry then carries that hash as its `nucleus:`, a free line `release:` with the date, `transmit: public`, the same `struck:` time, the other facets `withheld`, and it is published and archived at once like any other entry. When the content is released, the entry is published exactly as written at strike with one line added, `transmitted:` set to the release time. Anyone can remove that line, hash the rest, and compare with the commitment's nucleus. The hash a reader shows beside the released entry includes `transmitted:` and so differs from the commitment by design; the comparison is made on the entry without that line. The strike time of the withheld judgment is proved by the archive capture of the commitment.

### 8. Hashing

An entry is hashed with SHA-256 over the text between the markers, markers excluded, after the text has been prepared so that only a change in the entry's substance changes its hash. The preparation, in this order:

1. Line endings become LF.
2. The non-breaking space, the vertical tab and the form feed become a space.
3. Quote-like characters become their plain ASCII form: straight and curly double quotes, the double prime and the double low-9 quote become `"`; straight and curly single quotes, the apostrophe, the backtick, the single prime, the okina and the single low-9 quote become `'`.
4. The ellipsis character becomes three periods. Every dash becomes a hyphen, and a run of hyphens becomes one. The multiplication sign becomes `x`.
5. Each line is trimmed of leading and trailing spaces and tabs; runs of spaces and tabs inside a line become one space; empty lines are dropped; the lines are joined with LF and no trailing newline.

Everything else passes through untouched. `! ? , . ; : [ ] ~ / \ | { } * & ^ % $ # @ ( ) + = < >` carry numbers and meaning (`1.5` is not `15`, and `$180` is not `180`); letters and accents are never changed; the trade mark, copyright and registered signs are left as written. Whitespace here means the space and the tab and nothing else.

A field is one line, so nothing is lost. The entry may be published as plain text, inside a `<pre>` block, or as ordinary paragraphs with one field per paragraph, on a site that curls quotes or one that does not; the hash is the same. The registry's reader shows the hash beside each entry, and the text exactly as it read it. The rule is kept this small because a hash that has been deposited or archived is recomputed by other people and cannot be checked under a different rule.

### 9. Example

This example is illustrative.

```
#JudgmentTensor
struck: 2026-11-20 18:30 UTC
transmitted: 2026-11-20 18:31 UTC
identity: Jane Smith+0000-0002-1825-0097
nucleus: EXAMPLE Corp shares down about 20 percent, from 50 to 40, within six months.
input: two quarters of public filings
method: reading of the filings against the company's stated margins
scaling: inapplicable
transmit: default
output: Margins fell in both quarters and the filings give no sign of a reversal.
engagement: days
substrate: person
links: references https://example.org/judgmentprotocol#2026-11-01T12:00Z
data: https://doi.org/10.5281/zenodo.0000000
#JudgmentTensorEnd
```

### Licences

- This specification: CC BY 4.0.
- Entries: CC0.
- The reader, registry and terminal code: GNU AGPL v3.

Judgment Protocol specification first published 10 November 2025, as the Beier Protocol specification. Version 2.0, [GO-LIVE DATE] December 2026. The November 2025 text, v1.2, is kept whole at https://judgmentprotocol.org/archive/v1.2.
