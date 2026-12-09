# Section 8 by code point, with test vectors

From Connel, 7 December 2026; V1.1 of 8 December 2026 added three vectors (empty, one letter, a long line); V1.2 of 9 December 2026 gives one reader version throughout and changes nothing else. Taken from `normalize()` in `reader.py`, judgment_reader v0.5.03 (github.com/somewiktadmin/judgment_reader). The rule is the one blessed on 4 December and written as section 8 of the specification page, Final V1.6. Nothing here changes the rule. It names every character the rule touches, so that a second implementation, the JavaScript terminal and the Internet-Draft cannot disagree with the reader.

The hash is SHA-256 over the UTF-8 bytes of the text between the markers, markers excluded, after the five steps below, in this order. Any character not named below passes through unchanged.

## Step 1. Line endings

U+000D U+000A (CR LF) becomes U+000A. Then any remaining U+000D becomes U+000A.

## Step 2. Three characters become U+0020 SPACE

| Code point | Name |
|---|---|
| U+00A0 | NO-BREAK SPACE |
| U+000B | LINE TABULATION (vertical tab) |
| U+000C | FORM FEED |

## Step 3. Quote-like characters

These become U+0022 QUOTATION MARK (`"`), which itself is left as it is:

| Code point | Name |
|---|---|
| U+201C | LEFT DOUBLE QUOTATION MARK |
| U+201D | RIGHT DOUBLE QUOTATION MARK |
| U+201E | DOUBLE LOW-9 QUOTATION MARK |
| U+2033 | DOUBLE PRIME |

These become U+0027 APOSTROPHE (`'`), which itself is left as it is:

| Code point | Name |
|---|---|
| U+0060 | GRAVE ACCENT |
| U+02BB | MODIFIER LETTER TURNED COMMA |
| U+2018 | LEFT SINGLE QUOTATION MARK |
| U+2019 | RIGHT SINGLE QUOTATION MARK |
| U+201A | SINGLE LOW-9 QUOTATION MARK |
| U+2032 | PRIME |

No other quotation character is changed. In particular U+201B, U+201F, the guillemets U+00AB and U+00BB, U+2039 and U+203A, and U+2034 TRIPLE PRIME pass through unchanged.

## Step 4. Ellipsis, dashes, multiplication sign

- U+2026 HORIZONTAL ELLIPSIS becomes three U+002E FULL STOP.
- Each of these becomes U+002D HYPHEN-MINUS:

| Code point | Name |
|---|---|
| U+2010 | HYPHEN |
| U+2011 | NON-BREAKING HYPHEN |
| U+2012 | FIGURE DASH |
| U+2013 | EN DASH |
| U+2014 | EM DASH |
| U+2015 | HORIZONTAL BAR |
| U+2212 | MINUS SIGN |

- Then every run of two or more U+002D becomes one U+002D.
- U+00D7 MULTIPLICATION SIGN becomes U+0078 LATIN SMALL LETTER X.

No other dash is changed. Unicode has 19 more characters of the dash class (for example U+2E3A TWO-EM DASH, U+FE58 SMALL EM DASH, U+FF0D FULLWIDTH HYPHEN-MINUS, U+301C WAVE DASH); they and U+00AD SOFT HYPHEN pass through unchanged. Runs of full stops are not collapsed; only hyphens are.

## Step 5. Layout

Split the text at U+000A. For each line: remove leading and trailing U+0020 and U+0009; replace every run of U+0020 and U+0009 inside the line with one U+0020. Drop every line that is now empty. Join the lines with U+000A. There is no trailing newline.

Whitespace means U+0020 and U+0009 and nothing else. U+0085, U+2028, U+FEFF, U+202F and the other Unicode spaces are not whitespace for this rule and pass through unchanged. A language's built-in `trim()` or `\s` must not be used, because they disagree about these between languages.

## The cost, stated

Two entries that differ only in a character named in steps 2 to 4, or only in layout, have the same hash. That is the price of an entry surviving a paste into a host that curls quotes or joins hyphens. Two entries that differ in any other character have different hashes.

## Test vectors

Each `text` is the text between the markers, written as a JSON string so that every invisible character is explicit. Hash each as above. All 37 hashes in this document were computed with reader v0.5.03.

**Vector 1, the site plan's vector.** No trailing newline.

```json
{
 "text": "struck: 2026-12-02 22:00 UTC\ntransmitted: 2026-12-02 22:01 UTC\nidentity: Jane Smith+0000-0002-1825-0097\nnucleus: 100 IBM at $180, a buy.\ninput: two quarters of public filings\nmethod: reading of the filings against the company's stated margins\nscaling: inapplicable\ntransmit: public\noutput: Margins rose in both quarters.",
 "sha256": "d9aba5bd693475da98215a0a8be760b1958375c8e7b88ed912a2dfbaef76442f"
}
```

**Vector 2, plain.** Every case after it is this text with one thing changed.

```json
{
 "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.",
 "sha256": "d31aad6adbfd46cc091c00c1ecc7fbccfc92dea7b1b9dcbe1049501b4c5bc961"
}
```

**20 cases that must give the same hash as vector 2** (`d31aad6adbfd46cc091c00c1ecc7fbccfc92dea7b1b9dcbe1049501b4c5bc961`):

```json
[
 {
  "case": "CRLF line endings",
  "text": "struck: 2026-12-07 20:00 UTC\r\ntransmitted: 2026-12-07 20:01 UTC\r\nidentity: anonymous (institution: test vectors)\r\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine...\r\ninput: one board\r\nmethod: a tape measure\r\nscaling: inapplicable\r\ntransmit: public\r\noutput: Long enough."
 },
 {
  "case": "CR line endings",
  "text": "struck: 2026-12-07 20:00 UTC\rtransmitted: 2026-12-07 20:01 UTC\ridentity: anonymous (institution: test vectors)\rnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine...\rinput: one board\rmethod: a tape measure\rscaling: inapplicable\rtransmit: public\routput: Long enough."
 },
 {
  "case": "non-breaking space for a space",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine...\ninput: one\u00a0board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "vertical tab and form feed beside a space",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine...\ninput: one board\nmethod: a \u000b\ftape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "curly double quotes",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \u201csafe\u201d 2x4, 5' 7\" long - it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "low-9 then curly double quotes",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \u201esafe\u201c 2x4, 5' 7\" long - it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "prime and double prime",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5\u2032 7\u2033 long - it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "curly apostrophe",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it\u2019s fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "U+2018 for the apostrophe",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it\u2018s fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "U+0060 for the apostrophe",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it`s fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "U+02BB for the apostrophe",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it\u02bbs fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "U+201A for the apostrophe",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it\u201as fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "ellipsis character",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine\u2026\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "em dash",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long \u2014 it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "en dash",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long \u2013 it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "minus sign",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long \u2212 it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "two hyphens",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long -- it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "multiplication sign",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2\u00d74, 5' 7\" long - it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 },
 {
  "case": "leading and trailing spaces, a tab, a double space, blank lines",
  "text": "\n  struck: 2026-12-07 20:00 UTC \t\n\ntransmitted: 2026-12-07 20:01 UTC \t\n\nidentity: anonymous (institution: test vectors) \t\n\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine... \t\n\ninput: one  \tboard \t\n\nmethod: a tape measure \t\n\nscaling: inapplicable \t\n\ntransmit: public \t\n\noutput: Long enough.\n\n"
 },
 {
  "case": "everything WordPress's paragraph block did at once",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \u201csafe\u201d 2\u00d74, 5\u2032 7\u2033 long \u2014 it\u2019s fine\u2026\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough."
 }
]
```

**12 cases that must give a different hash**, each with its own:

```json
[
 {
  "case": "apostrophe removed",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - its fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.",
  "sha256": "9b89dba3588f07f372408ac43d9c94cbdbbe20c4525fc1a85b970a3b1a881f9b"
 },
 {
  "case": "full stop removed from 'fine...'",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine..\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.",
  "sha256": "b0e942c2561681b3fe3d3b42d0f33db6dff6cd3e88d41741789d44bd9dc71911"
 },
 {
  "case": "dollar sign removed (vector 1 text)",
  "text": "struck: 2026-12-02 22:00 UTC\ntransmitted: 2026-12-02 22:01 UTC\nidentity: Jane Smith+0000-0002-1825-0097\nnucleus: 100 IBM at 180, a buy.\ninput: two quarters of public filings\nmethod: reading of the filings against the company's stated margins\nscaling: inapplicable\ntransmit: public\noutput: Margins rose in both quarters.",
  "sha256": "2f9b4188673db157aeed0e4e23f68356aa52214c6d99a3145beb972359dd702b"
 },
 {
  "case": "two-em dash U+2E3A, not in the list",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long \u2e3a it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.",
  "sha256": "8c2e8dbc43ce0fcdf811e619bb7ca19743e33c53ac3b393486ae637f7592a014"
 },
 {
  "case": "fullwidth hyphen U+FF0D, not in the list",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long \uff0d it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.",
  "sha256": "9414b06e051dbbb75dc6b4c6f0c0e6940b82decad9810162ca9a86275fc28ea8"
 },
 {
  "case": "guillemets, not in the list",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \u00absafe\u00bb 2x4, 5' 7\" long - it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.",
  "sha256": "6b063a7efe08b4b37ff7f8dedec01b49bc40a81d0065a3b71bbb9819b3bf0567"
 },
 {
  "case": "trailing U+0085, not whitespace",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.\u0085",
  "sha256": "049ecc69b3830fe78c0584615b0cf8f1e73476e7a453d080711028df75844592"
 },
 {
  "case": "trailing U+FEFF, not whitespace",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.\ufeff",
  "sha256": "a0dc1af6f4c0496ce343f20e833c6c85d74c55f756f725837d0d3a998fb3ce98"
 },
 {
  "case": "narrow no-break space U+202F, not in the list",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine...\ninput: one\u202fboard\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.",
  "sha256": "090fdadc9169dcb899792732d8afae896d93ac2992d194a7da71744b94556e69"
 },
 {
  "case": "accent added",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fin\u00e9...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough.",
  "sha256": "568544cd48cc87380ec7a5d7075c4db46dd2c143766b324464239c9031c650f4"
 },
 {
  "case": "typed (tm)",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough (tm).",
  "sha256": "6719fbffabee857683e45c2133ecaf61db8be558a02c042a5aaa3fb327f83301"
 },
 {
  "case": "trade mark sign U+2122",
  "text": "struck: 2026-12-07 20:00 UTC\ntransmitted: 2026-12-07 20:01 UTC\nidentity: anonymous (institution: test vectors)\nnucleus: a \"safe\" 2x4, 5' 7\" long - it's fine...\ninput: one board\nmethod: a tape measure\nscaling: inapplicable\ntransmit: public\noutput: Long enough \u2122.",
  "sha256": "0ba91c00d7476ae4e6756ebd339c05671429ea11d7dcd095df5859dcf6f04033"
 }
]
```

**3 edge cases**, added in V1.1, each with its own hash. With these the document holds 37 vectors, the same 37 as the `hash` list of `tests/vectors.json`.

```json
[
 {
  "case": "empty",
  "text": "",
  "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
 },
 {
  "case": "one letter",
  "text": "a",
  "sha256": "ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb"
 },
 {
  "case": "a long line",
  "text": "nucleus: xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
  "sha256": "11daf19a9a0ee960d837246342bd7e1ffdf597df213af61fb231ec01e7bf6dae"
 }
]
```

## Notes for the Internet-Draft

- The reader is v0.5.03, GNU AGPL v3, copyright Susarb LLC.
- `transmit:` takes `public`, `private`, `group: <name>` or `delayed-public: <date or duration>`; left empty, the only reason it admits is `default`, which means public.
- `agent:` and `pin:` are not known to the reader or to Final V1.6. The reader keeps each as a free line and neither rejects nor interprets it.
- Every earlier marker the page names is accepted without comment.
