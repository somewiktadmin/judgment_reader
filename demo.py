"""Sample pages and a demo run for the Judgment Protocol reader."""
import os
import reader

GREG_PAGE = """<html><body><h1>Judgment records</h1>
<p>#beierTensor</p>
<p>struck: 2026-11-20 18:30 UTC</p>
<p>transmitted: 2026-11-20 18:31 UTC</p>
<p>identity: Gregory Caldwell Beier+0009-0008-3263-2447</p>
<p>nucleus: Commitment to the frozen Price Libertarian carrier, SHA-256 0000000000000000000000000000000000000000000000000000000000000000 (sample value)</p>
<p>input: the frozen carrier</p>
<p>method: commit-and-reveal routine V1.0</p>
<p>scaling: inapplicable</p>
<p>transmit: default</p>
<p>output: withheld</p>
<p>engagement: weeks</p>
<p>substrate: person</p>
<p>data: https://doi.org/10.5281/zenodo.0000000</p>
<p>#BeierTensorEnd</p></body></html>"""

JANE_PAGE_V1 = """#beierTensor
struck: 2026-11-21 02:15:30 UTC
transmitted: 2026-11-21 02:16 UTC
identity: Jane Smith+0000-0002-1825-0097
nucleus: EXAMPLE Corp shares down about 20 percent, from 50 to 40, within six months.
input: two quarters of public filings
method: reading of the filings against the company's stated margins
scaling: inapplicable
transmit: default
output: Margins fell in both quarters.
engagement: days
substrate: person
links: references https://susarb.com/beierprotocol#2026-11-20T18:30Z
#BeierTensorEnd

#judgementTensor
struck: 2026-11-22 03:00 UTC
transmitted: 2026-11-22 03:00 UTC
identity: Jane Smith+0000-0002-1825-0097
nucleus: Scores the 20 November record as well formed.
input: the record and its commitment
method: checked that the stated hash matches the frozen file
scaling: unknown
transmit: default
output: inapplicable
engagement: hours
substrate: person
links: endorses https://susarb.com/beierprotocol#2026-11-20T18:30Z
#judgementTensorEnd

#beierTensor
struck: 2026-11-22 04:00 UTC
identity: anonymous
nucleus: A record with problems, kept and shown anyway.
#BeierTensorEnd
"""

JANE_PAGE_V2 = JANE_PAGE_V1.replace("down about 20 percent, from 50 to 40",
                                    "down about 25 percent, from 50 to 37")

PARTICIPANTS = [
    {"orcid": "0009-0008-3263-2447", "name": "Gregory Caldwell Beier",
     "url": "https://susarb.com/beierprotocol", "added": "2026-11-24",
     "status": "approved", "kind": "page"},
    {"orcid": "0000-0002-1825-0097", "name": "Jane Smith (sample)",
     "url": "https://example.org/judgmentprotocol", "added": "2026-11-25",
     "status": "approved", "kind": "page"},
    {"orcid": "0000-0001-2345-6789", "name": "Awaiting approval (sample)",
     "url": "https://example.net/beierprotocol", "added": "2026-11-26",
     "status": "pending", "kind": "page"},
]


def fake_fetcher(jane_page):
    pages = {"https://susarb.com/beierprotocol": ("text/html", GREG_PAGE),
             "https://example.org/judgmentprotocol": ("text/plain", jane_page)}

    def fetch(url):
        ctype, text = pages[url]
        return 200, ctype, text.encode("utf-8"), None
    return fetch


def build(out="demo_site"):
    os.makedirs(out, exist_ok=True)
    db = os.path.join(out, "demo.sqlite")
    if os.path.exists(db):
        os.remove(db)
    no_archive = lambda url: (None, None)
    reader.run(PARTICIPANTS, db, out, fetcher=fake_fetcher(JANE_PAGE_V1),
               archive=no_archive, now="2026-11-26 06:00:00 UTC")
    model, digest = reader.run(PARTICIPANTS, db, out, fetcher=fake_fetcher(JANE_PAGE_V2),
                               archive=no_archive, now="2026-11-27 06:00:00 UTC")
    print("demo site written to %s/index.html; export sha256 %s" % (out, digest))
    return model


if __name__ == "__main__":
    build()
