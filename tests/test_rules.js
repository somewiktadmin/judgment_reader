// The terminal page's rules must give the reader's answers. Run: node tests/test_rules.js
"use strict";
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const R = require(path.join(__dirname, "..", "site_src", "terminal", "rules.js"));
const vectors = JSON.parse(fs.readFileSync(path.join(__dirname, "vectors.json"), "utf8"));

let failed = 0, run = 0;
function check(what, got, want) {
  run++;
  if (JSON.stringify(got) !== JSON.stringify(want)) {
    failed++;
    console.log("FAIL " + what + "\n  got:  " + JSON.stringify(got) + "\n  want: " + JSON.stringify(want));
  }
}

// the SHA-256 written out in rules.js against the one built into node
for (const s of ["", "a", "abc", "x".repeat(55), "x".repeat(56), "x".repeat(64), "x".repeat(1000),
                 "Hawai\u02bbi \u00e9 \u2122 \ud83d\ude00"]) {
  check("sha256 of " + JSON.stringify(s.slice(0, 12)),
        R.sha256(R.utf8(s)), crypto.createHash("sha256").update(s, "utf8").digest("hex"));
}

for (const v of vectors.hash) check("hash: " + v.case, R.entryHash(v.text), v.sha256);

for (const v of vectors.validate) {
  const got = R.validate(v.text, v.kind, v.terminated);
  check("conforming: " + v.case, got.conforming, v.conforming);
  check("errors: " + v.case, got.errors, v.errors);
  check("notes: " + v.case, got.notes, v.notes);
  check("fragment: " + v.case, got.fragment, v.fragment);
  check("key: " + v.case, got.key, v.key);
}

for (const v of vectors.compose) {
  const inner = R.compose(v.fields, v.struck, v.transmitted, v.seq);
  check("compose: " + v.case, inner, v.inner);
  check("wrap: " + v.case, R.wrap(inner), v.wrapped);
  check("compose hash: " + v.case, R.entryHash(inner), v.sha256);
}
check("stamp minute", R.stamp(new Date(Date.UTC(2026, 11, 7, 3, 4, 5, 678)), "minute"), "2026-12-07 03:04 UTC");
check("stamp second", R.stamp(new Date(Date.UTC(2026, 11, 7, 3, 4, 5, 678)), "second"), "2026-12-07 03:04:05 UTC");
check("stamp centisecond", R.stamp(new Date(Date.UTC(2026, 0, 2, 23, 59, 9, 49)), "centisecond"), "2026-01-02 23:59:09.04 UTC");
for (const p of ["minute", "second", "centisecond"]) {
  check("a stamp is a time the rules accept: " + p, R.parseTs(R.stamp(new Date(), p))[1], null);
}

console.log(run + " checks, " + failed + " failed");
process.exit(failed ? 1 : 0);
