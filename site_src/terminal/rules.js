// Judgment Protocol: the reader's rules, in JavaScript, for the terminal page.
//
// This file is a second writing of the rules in reader.py: tidy(), normalize(),
// entry_hash(), parse_fields(), parse_ts(), parse_identity() and validate().
// It must give the same answer as the reader for every case in
// tests/vectors.json, which both the Python tests and tests/test_rules.js read.
// When a rule changes, change reader.py first, regenerate the vectors, and make
// this file pass them.
//
// No library, no network. Copyright (C) 2026 Susarb LLC. License: GNU AGPL v3.
"use strict";

var JPRules = (function () {
  var REQUIRED = ["struck", "transmitted", "identity", "nucleus"];
  var FACETS = ["input", "method", "scaling", "transmit", "output"];
  var OPTIONAL = ["links", "data", "seq", "engagement", "substrate"];
  var KNOWN = REQUIRED.concat(FACETS, OPTIONAL);
  var REASONS = ["inapplicable", "unknown", "withheld", "default"];
  var ENGAGEMENT = ["glance", "hours", "days", "weeks", "months"];
  var SUBSTRATE = ["person", "human", "model", "hybrid"];
  var TRANSMIT = ["public", "private", "group: <name>", "delayed-public: <date or duration>"];
  var RELATIONS = ["builds-on", "endorses", "refutes", "references"];
  var PREC_RANK = { minute: 0, second: 1, centisecond: 2 };

  // What Python calls whitespace, as a character class. JavaScript's \s and
  // trim() differ from it (U+0085 and U+FEFF), so neither is used here.
  var WS = "\\t\\n\\x0b\\x0c\\r\\x1c-\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
  var STRIP = new RegExp("^[" + WS + "]+|[" + WS + "]+$", "g");
  function strip(s) { return s.replace(STRIP, ""); }
  function stripChars(s, chars) {
    var a = 0, b = s.length;
    while (a < b && chars.indexOf(s[a]) >= 0) a++;
    while (b > a && chars.indexOf(s[b - 1]) >= 0) b--;
    return s.slice(a, b);
  }

  // section 8

  function tidy(raw) {
    var text = raw.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    text = text.replace(/[\u00a0\x0b\x0c]/g, " ");
    var out = [];
    text.split("\n").forEach(function (line) {
      line = stripChars(line, " \t").replace(/[ \t]+/g, " ");
      if (line) out.push(line);
    });
    return out.join("\n");
  }

  function normalize(raw) {
    var text = raw.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    text = text.replace(/[\u2018\u2019\u201a`\u2032\u02bb]/g, "'")
               .replace(/[\u201c\u201d\u201e\u2033]/g, '"');
    text = text.replace(/\u2026/g, "...").replace(/\u00d7/g, "x");
    text = text.replace(/[\u2010\u2011\u2012\u2013\u2014\u2015\u2212]/g, "-").replace(/-{2,}/g, "-");
    return tidy(text);
  }

  function utf8(str) {
    if (typeof TextEncoder !== "undefined") return new TextEncoder().encode(str);
    var out = [], s = unescape(encodeURIComponent(str));
    for (var i = 0; i < s.length; i++) out.push(s.charCodeAt(i));
    return out;
  }

  // SHA-256, written out so the page needs nothing from the browser but arithmetic.
  var K = [];
  (function () {
    var n = 2, count = 0;
    while (count < 64) {
      var prime = true;
      for (var d = 2; d * d <= n; d++) if (n % d === 0) { prime = false; break; }
      if (prime) { K.push(((Math.pow(n, 1 / 3) % 1) * 4294967296) | 0); count++; }
      n++;
    }
  })();
  function sha256(bytes) {
    var h = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    var len = bytes.length, total = ((len + 9 + 63) >> 6) << 6, m = new Uint8Array(total), i, t;
    for (i = 0; i < len; i++) m[i] = bytes[i];
    m[len] = 0x80;
    var bits = len * 8;
    m[total - 4] = bits >>> 24; m[total - 3] = bits >>> 16; m[total - 2] = bits >>> 8; m[total - 1] = bits;
    m[total - 5] = Math.floor(len / 536870912);
    var w = new Int32Array(64);
    for (var off = 0; off < total; off += 64) {
      for (t = 0; t < 16; t++) {
        w[t] = (m[off + 4 * t] << 24) | (m[off + 4 * t + 1] << 16) | (m[off + 4 * t + 2] << 8) | m[off + 4 * t + 3];
      }
      for (t = 16; t < 64; t++) {
        var x = w[t - 15], y = w[t - 2];
        var s0 = ((x >>> 7) | (x << 25)) ^ ((x >>> 18) | (x << 14)) ^ (x >>> 3);
        var s1 = ((y >>> 17) | (y << 15)) ^ ((y >>> 19) | (y << 13)) ^ (y >>> 10);
        w[t] = (w[t - 16] + s0 + w[t - 7] + s1) | 0;
      }
      var a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
      for (t = 0; t < 64; t++) {
        var S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
        var ch = (e & f) ^ (~e & g);
        var t1 = (hh + S1 + ch + K[t] + w[t]) | 0;
        var S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
        var maj = (a & b) ^ (a & c) ^ (b & c);
        var t2 = (S0 + maj) | 0;
        hh = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      h[0] = (h[0] + a) | 0; h[1] = (h[1] + b) | 0; h[2] = (h[2] + c) | 0; h[3] = (h[3] + d) | 0;
      h[4] = (h[4] + e) | 0; h[5] = (h[5] + f) | 0; h[6] = (h[6] + g) | 0; h[7] = (h[7] + hh) | 0;
    }
    return h.map(function (v) { return ("00000000" + (v >>> 0).toString(16)).slice(-8); }).join("");
  }

  function entryHash(raw) { return sha256(utf8(normalize(raw))); }

  // fields

  var NAME_OK = /^[A-Za-z][A-Za-z0-9 _\-]{0,39}$/;
  var SPLIT_WS = new RegExp("[" + WS + "]+");

  function parseFields(raw) {
    var fields = {}, order = [], free = [], stray = [];
    tidy(raw).split("\n").forEach(function (line) {
      line = strip(line);
      if (!line) return;
      var at = line.indexOf(":");
      if (at >= 0) {
        var name = line.slice(0, at), value = line.slice(at + 1);
        if (NAME_OK.test(strip(name))) {
          var key = strip(name.toLowerCase()).split(SPLIT_WS).join(" ");
          if (KNOWN.indexOf(key) >= 0) {
            if (!fields.hasOwnProperty(key)) { fields[key] = []; order.push(key); }
            fields[key].push(strip(value));
          } else {
            free.push([strip(name), strip(value)]);
          }
          return;
        }
      }
      stray.push(line);
    });
    return { fields: fields, order: order, free: free, stray: stray };
  }

  // times

  var TS = new RegExp("^(\\d{4})-(\\d{2})-(\\d{2})[ T](\\d{2}):(\\d{2})(?::(\\d{2})(?:\\.(\\d+))?)?[" +
                      WS + "]*(?:UTC|Z)$", "i");

  function dateProblem(y, mo, d, h, mi, s) {
    if (y < 1) return "the year must be 0001 or later";
    if (mo < 1 || mo > 12) return "the month must be 01 to 12";
    var leap = y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0);
    var days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mo - 1];
    if (d < 1 || d > days) return "that month has no day " + ("0" + d).slice(-2);
    if (h > 23) return "the hour must be 00 to 23";
    if (mi > 59) return "the minute must be 00 to 59";
    if (s > 59) return "the second must be 00 to 59";
    return null;
  }

  function parseTs(value) {
    var m = TS.exec(strip(value));
    if (!m) return [null, "not a UTC time (YYYY-MM-DD HH:MM[:SS[.CC]] UTC)"];
    var y = m[1], mo = m[2], d = m[3], h = m[4], mi = m[5], s = m[6], frac = m[7];
    var problem = dateProblem(+y, +mo, +d, +h, +mi, +(s || 0));
    if (problem) return [null, "invalid date or time (" + problem + ")"];
    var when = [+y, +mo, +d, +h, +mi, +(s || 0), 0];
    var note = null, canon = y + "-" + mo + "-" + d + "T" + h + ":" + mi, prec;
    if (s === undefined) {
      prec = "minute";
    } else if (frac === undefined) {
      prec = "second"; canon += ":" + s;
    } else {
      if (frac.length === 1) return [null, "centiseconds need exactly two digits"];
      prec = "centisecond";
      var cs = frac.slice(0, 2);
      canon += ":" + s + "." + cs;
      when[6] = +cs;
      if (frac.length > 2) note = "digits finer than a centisecond were truncated";
    }
    return [{ canon: canon + "Z", prec: prec, when: when, note: note }, null];
  }

  function truncate(when, prec) {
    var w = when.slice();
    if (prec === "minute") { w[5] = 0; w[6] = 0; }
    else if (prec === "second") { w[6] = 0; }
    return w;
  }
  function earlier(a, b) {
    for (var i = 0; i < a.length; i++) { if (a[i] !== b[i]) return a[i] < b[i]; }
    return false;
  }

  // identity

  var ORCID = "\\d{4}-\\d{4}-\\d{4}-\\d{3}[\\dXx]";

  function orcidOk(orcid) {
    var digits = orcid.replace(/-/g, "").toUpperCase(), total = 0;
    for (var i = 0; i < digits.length - 1; i++) total = (total + (+digits[i])) * 2;
    var result = (12 - total % 11) % 11;
    return digits[digits.length - 1] === (result === 10 ? "X" : String(result));
  }

  function orcidIdentity(name, orcid, notes, display) {
    if (!name) notes.push("identity is a bare ORCID and no name could be found for it");
    var ident = { form: "orcid", name: name, orcid: orcid, key: "orcid:" + orcid,
                  display: display || (name ? name + "+" + orcid : orcid) };
    if (notes.length) ident.notes = notes;
    return ident;
  }

  function parseIdentity(value) {
    var v = strip(value), m;
    m = new RegExp("^anonymous[" + WS + "]*\\([" + WS + "]*institution[" + WS + "]*:[" + WS +
                   "]*(.+?)[" + WS + "]*\\)$", "i").exec(v);
    if (m) {
      return [{ form: "anonymous", institution: m[1], key: "anonymous:" + m[1].toLowerCase(), display: v }, null];
    }
    m = new RegExp("^(.+?)[" + WS + "]*\\+[" + WS + "]*(" + ORCID + ")$").exec(v);
    if (m) {
      var o = m[2].toUpperCase();
      if (!orcidOk(o)) return [null, "ORCID " + o + " fails its checksum"];
      return [orcidIdentity(m[1], o, [], v), null];
    }
    m = new RegExp("^(.+?)[" + WS + "]*\\([" + WS + "]*institution[" + WS + "]*:[" + WS + "]*(.+)[" +
                   WS + "]*\\)$", "i").exec(v);
    if (m) {
      return [{ form: "pseudonym", institution: strip(m[2]),
                key: "key:" + strip(m[1]).toLowerCase() + "@" + strip(m[2]).toLowerCase(), display: v }, null];
    }
    var found = [], re = new RegExp(ORCID, "g"), hit;
    while ((hit = re.exec(v)) !== null) {
      var before = v[hit.index - 1], after = v[hit.index + hit[0].length];
      if (!(before !== undefined && /[\d-]/.test(before)) && !(after !== undefined && /[\d-]/.test(after))) {
        found.push(hit[0]);
      }
    }
    if (found.length === 1) {
      var orcid = found[0].toUpperCase();
      if (!orcidOk(orcid)) return [null, "ORCID " + orcid + " fails its checksum"];
      var rest = v.split(found[0]).join(" ");
      rest = rest.replace(/https?:\/\/orcid\.org\/?|\borcid\b/gi, " ");
      var name = strip(stripChars(rest, " \t+,;:|/()[]<>-").replace(new RegExp("[" + WS + "]+", "g"), " "));
      var notes = [];
      if (name) notes.push("identity read as " + name + "+" + orcid + "; the standard form is Name+ORCID");
      return [orcidIdentity(name || null, orcid, notes, null), null];
    }
    if (v.toLowerCase().indexOf("anonymous") === 0) {
      return [null, "anonymous needs an institution: anonymous (institution: X)"];
    }
    return [null, "identity not recognised; use Name+ORCID, key (institution: X), or anonymous (institution: X)"];
  }

  // "did you mean": Python's difflib.get_close_matches(word, names, n=1, cutoff=0.75)

  function matched(a, b, alo, ahi, blo, bhi, b2j) {
    var besti = alo, bestj = blo, bestsize = 0, j2len = {};
    for (var i = alo; i < ahi; i++) {
      var newj = {}, list = b2j[a[i]] || [];
      for (var n = 0; n < list.length; n++) {
        var j = list[n];
        if (j < blo) continue;
        if (j >= bhi) break;
        var k = newj[j] = (j2len[j - 1] || 0) + 1;
        if (k > bestsize) { besti = i - k + 1; bestj = j - k + 1; bestsize = k; }
      }
      j2len = newj;
    }
    if (!bestsize) return 0;
    return bestsize + matched(a, b, alo, besti, blo, bestj, b2j) +
           matched(a, b, besti + bestsize, ahi, bestj + bestsize, bhi, b2j);
  }
  function ratio(a, b) {
    if (!a.length && !b.length) return 1;
    var b2j = {};
    for (var j = 0; j < b.length; j++) (b2j[b[j]] = b2j[b[j]] || []).push(j);
    return 2 * matched(a, b, 0, a.length, 0, b.length, b2j) / (a.length + b.length);
  }
  function closeMatch(word, names) {
    var best = null, bestScore = -1;
    names.forEach(function (x) {
      var r = ratio(x, word);
      if (r >= 0.75 && (r > bestScore || (r === bestScore && x > best))) { best = x; bestScore = r; }
    });
    return best;
  }

  // the entry

  function fieldAt(name, value) {
    // where "name:" starts in value, not counting a longer word that ends in it; -1 if absent
    var re = new RegExp("(^|[^A-Za-z])" + name + ":([" + WS + "]|$)", "i"), m = re.exec(value);
    return m ? m.index + m[1].length : -1;
  }

  function validate(raw, kind, terminated) {
    kind = kind || "page";
    if (terminated === undefined) terminated = true;
    var p = parseFields(raw), fields = p.fields, order = p.order, free = p.free, stray = p.stray;
    var errors = [], notes = [];
    var freeNames = free.map(function (f) { return f[0].toLowerCase(); });
    function has(name) { return fields.hasOwnProperty(name); }
    function filled(name) { return has(name) && fields[name].length && fields[name][0]; }

    if (!terminated) {
      (kind === "page" ? errors : notes).push("end marker missing" + (kind === "page" ? " (required on a page)" : ""));
    }

    var swallowed = [];
    var pairs = order.map(function (n) { return [n, fields[n]]; })
                     .concat(free.map(function (f) { return [f[0], [f[1]]]; }));
    for (var i = 0; i < pairs.length; i++) {
      var name = pairs[i][0], values = pairs[i][1];
      var inside = REQUIRED.concat(FACETS).filter(function (n) {
        return n !== name.toLowerCase() && !has(n) && fieldAt(n, values[0]) >= 0;
      });
      if (inside.length >= 2) {
        swallowed = inside;
        errors.push("the fields are run together on one line: " +
                    inside.map(function (n) { return "'" + n + ":'"; }).join(", ") +
                    " all follow '" + name.toLowerCase() + ":' with no line break between them. put each field " +
                    "on its own line. on a web page, wrap the entry in <pre> and </pre>, or end each line with <br>");
        if (has(name)) {
          var cut = Math.min.apply(null, inside.map(function (n) { return fieldAt(n, values[0]); }));
          fields[name][0] = strip(values[0].slice(0, cut));
        }
        break;
      }
    }

    REQUIRED.forEach(function (name) {
      if (swallowed.indexOf(name) >= 0) return;
      if (!filled(name)) {
        var hint = closeMatch(name, freeNames);
        errors.push("required field '" + name + ":' is missing or empty" + (hint ? " (did you mean '" + hint + "'?)" : ""));
      }
    });
    order.forEach(function (name) {
      if (name !== "links" && fields[name].length > 1) errors.push("'" + name + ":' appears more than once");
    });

    var facets = {};
    FACETS.forEach(function (name) {
      if (swallowed.indexOf(name) >= 0) return;
      if (!has(name)) {
        var hint = closeMatch(name, freeNames);
        errors.push("facet '" + name + ":' must be present as a line" + (hint ? " (did you mean '" + hint + "'?)" : ""));
      } else if (!fields[name][0]) {
        errors.push("facet '" + name + ":' is empty; give a reason (" + REASONS.join(", ") + ")");
      } else {
        var value = fields[name][0];
        facets[name] = { value: value, typed_null: REASONS.indexOf(value.toLowerCase()) >= 0 };
      }
    });
    if (facets.transmit) {
      var low = facets.transmit.value.toLowerCase();
      if (["inapplicable", "unknown", "withheld"].indexOf(low) >= 0) {
        errors.push("transmit: '" + facets.transmit.value + "' is not allowed here; default is the only reason " +
                    "this field admits, and it means public");
      } else if (!(["public", "private", "default"].indexOf(low) >= 0 ||
                   new RegExp("^(group|delayed-public):[" + WS + "]*[^" + WS + "]").test(low))) {
        errors.push("transmit: '" + facets.transmit.value + "' is not one of " + TRANSMIT.join(", "));
      }
    }

    var stamps = {};
    ["struck", "transmitted"].forEach(function (name) {
      if (filled(name)) {
        var r = parseTs(fields[name][0]);
        if (r[1]) {
          errors.push(name + ": " + r[1]);
        } else {
          stamps[name] = r[0];
          if (r[0].note) notes.push(name + ": " + r[0].note);
        }
      }
    });
    if (stamps.struck && stamps.transmitted) {
      var s = stamps.struck, t = stamps.transmitted;
      var coarse = PREC_RANK[s.prec] <= PREC_RANK[t.prec] ? s.prec : t.prec;
      if (earlier(truncate(t.when, coarse), truncate(s.when, coarse))) errors.push("transmitted is earlier than struck");
    }

    var identity = null;
    if (filled("identity")) {
      var ir = parseIdentity(fields.identity[0]);
      identity = ir[0];
      if (ir[1]) {
        errors.push("identity: " + ir[1]);
      } else if (identity.form === "orcid") {
        (identity.notes || []).forEach(function (n) { notes.push(n); });
        notes.push("ORCID checked for format and checksum only; existence and control are not verified");
      } else {
        notes.push("institution is a claim and is not verified");
      }
    }

    [["engagement", ENGAGEMENT], ["substrate", SUBSTRATE]].forEach(function (pair) {
      var name = pair[0], allowed = pair[1].concat(REASONS);
      if (has(name) && fields[name][0] && allowed.indexOf(fields[name][0].toLowerCase()) < 0) {
        notes.push(name + ": '" + fields[name][0] + "' is not one of " + pair[1].join(", "));
      }
    });

    var seq = 1;
    if (has("seq") && fields.seq.length) {
      if (/^\d+$/.test(fields.seq[0]) && parseInt(fields.seq[0], 10) >= 1) seq = parseInt(fields.seq[0], 10);
      else errors.push("seq: must be a whole number, 1 or more");
    }

    var links = [];
    (fields.links || []).forEach(function (value) {
      var m = new RegExp("^(" + RELATIONS.join("|") + ")[" + WS + "]+(https?://[^" + WS + "]+)$", "i").exec(value);
      if (m) links.push({ relation: m[1].toLowerCase(), url: m[2] });
      else errors.push("links: '" + value + "' must be one of " + RELATIONS.join(", ") + ", then a URL");
    });
    if (has("data") && fields.data.length) {
      if (!new RegExp("^(https?://[^" + WS + "]+|(doi:)?10\\.\\d{4,9}/[^" + WS + "]+)$", "i").test(fields.data[0])) {
        errors.push("data: expected a Zenodo DOI or URL");
      }
    }

    stray.forEach(function (line) {
      notes.push("stray text (no field name): " + Array.from(line).slice(0, 60).join(""));
    });

    var key = null, fragment = null;
    if (identity && stamps.struck) {
      key = identity.key + "|" + stamps.struck.canon + "|" + seq;
      fragment = stamps.struck.canon + (seq > 1 ? "-" + seq : "");
    }

    return { conforming: !errors.length, errors: errors, notes: notes, fields: fields, free: free,
             facets: facets, identity: identity, links: links, seq: seq,
             struck: stamps.struck ? stamps.struck.canon : null,
             transmitted: stamps.transmitted ? stamps.transmitted.canon : null,
             key: key, fragment: fragment };
  }

  // the terminal: putting an entry together (terminal.py: compose, wrap, stamp_now)

  function compose(f, struck, transmitted, seq) {
    var lines = ["struck: " + struck, "transmitted: " + transmitted,
                 "identity: " + (f.identity || ""), "nucleus: " + (f.nucleus || "")];
    FACETS.forEach(function (name) { lines.push(name + ": " + (f[name] || "")); });
    ["engagement", "substrate"].forEach(function (name) { if (f[name]) lines.push(name + ": " + f[name]); });
    (f.links || []).forEach(function (ln) { lines.push("links: " + ln); });
    if (f.data) lines.push("data: " + f.data);
    (f.free || []).forEach(function (ln) { lines.push(ln); });   // free lines, each "name: value"
    if (seq && seq > 1) lines.push("seq: " + seq);
    return lines.join("\n");
  }

  function wrap(inner) { return "#JudgmentTensor\n" + inner + "\n#JudgmentTensorEnd"; }

  function stamp(date, precision) {
    function two(n) { return ("0" + n).slice(-2); }
    var out = date.getUTCFullYear() + "-" + two(date.getUTCMonth() + 1) + "-" + two(date.getUTCDate()) +
              " " + two(date.getUTCHours()) + ":" + two(date.getUTCMinutes());
    if (precision === "second" || precision === "centisecond") out += ":" + two(date.getUTCSeconds());
    if (precision === "centisecond") out += "." + two(Math.floor(date.getUTCMilliseconds() / 10));
    return out + " UTC";
  }

  return { compose: compose, wrap: wrap, stamp: stamp, REQUIRED: REQUIRED, FACETS: FACETS, REASONS: REASONS, ENGAGEMENT: ENGAGEMENT,
           RELATIONS: RELATIONS, tidy: tidy, normalize: normalize, sha256: sha256, utf8: utf8,
           entryHash: entryHash, parseFields: parseFields, parseTs: parseTs,
           parseIdentity: parseIdentity, validate: validate, closeMatch: closeMatch };
})();

if (typeof module !== "undefined" && module.exports) module.exports = JPRules;
