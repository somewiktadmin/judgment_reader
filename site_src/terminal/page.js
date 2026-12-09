// Judgment Protocol: the terminal page. The rules are in rules.js (JPRules);
// this file only reads the form, shows what the rules say, and keeps the order
// of the steps: fill in, strike, publish. Nothing here sends anything anywhere.
// Copyright (C) 2026 Susarb LLC. License: GNU AGPL v3.
"use strict";

(function () {
  var R = JPRules;
  function $(id) { return document.getElementById(id); }
  var FACET_TEXT = ["input", "method", "scaling", "output"];
  var struck = null, seq = 1, current = null;   // current: the struck entry's local record

  // The local record: every entry struck on this page, kept in this browser's
  // own storage and nowhere else, so that an entry struck now can be published
  // later. Storage can be missing, full or forbidden, so every use is guarded;
  // without it the page still works, for as long as it stays open.
  var KEY = "judgment-protocol-struck-entries", records = [], kept = true;
  try {
    var held = JSON.parse(window.localStorage.getItem(KEY) || "[]");
    if (Array.isArray(held)) {
      records = held.filter(function (r) {
        return r && typeof r === "object" && typeof r.struck === "string" &&
               r.form && typeof r.form === "object" && typeof r.identity === "string";
      });
    }
  } catch (e) { kept = false; }
  function keep() {
    try { window.localStorage.setItem(KEY, JSON.stringify(records)); kept = true; }
    catch (e) { kept = false; }
  }

  // the short lists come from the rules, so the page cannot offer a value the reader refuses
  FACET_TEXT.forEach(function (name) {
    var sel = $("r-" + name);
    sel.appendChild(new Option("choose a reason", ""));
    R.REASONS.forEach(function (r) { sel.appendChild(new Option(r, r)); });
  });

  function oneLine(s) { return s.replace(/[\r\n]+/g, " ").replace(/^[ \t]+|[ \t]+$/g, ""); }

  function read() {
    var f = { nucleus: oneLine($("f-nucleus").value), identity: oneLine($("f-identity").value) };
    FACET_TEXT.forEach(function (name) {
      f[name] = oneLine($("f-" + name).value) || $("r-" + name).value;
    });
    var t = $("f-transmit").value, detail = oneLine($("f-transmit-detail").value);
    f.transmit = t === "group" ? t + ": " + detail : t;
    f.links = $("f-links").value.split(/[\r\n]+/).map(oneLine).filter(Boolean);
    f.data = oneLine($("f-data").value);
    f.substrate = $("f-substrate").value;
    f.free = ["x", "linkedin"].map(function (name) {   // free lines: a handle, not an identity
      var v = oneLine($("f-" + name).value);
      return v ? name + ": " + v : "";
    }).filter(Boolean);
    return f;
  }

  function controls() { return $("terminal").querySelectorAll("input[id], textarea[id], select[id]"); }
  function snapshot() {
    var out = {}, nodes = controls();
    for (var i = 0; i < nodes.length; i++) out[nodes[i].id] = nodes[i].value;
    return out;
  }
  function restore(values) {
    var nodes = controls();
    for (var i = 0; i < nodes.length; i++) {
      if (typeof values[nodes[i].id] === "string") nodes[i].value = values[nodes[i].id];
    }
  }
  function typed() {
    var nodes = $("terminal").querySelectorAll("input[type=text], textarea");
    for (var i = 0; i < nodes.length; i++) if (oneLine(nodes[i].value) !== "") return true;
    return false;
  }

  function show(box, heading, items, cls) {
    box.textContent = "";
    if (!items.length) return;
    var p = document.createElement("p");
    p.className = "status " + (cls || "bad");
    p.textContent = heading;
    var ul = document.createElement("ul");
    ul.className = cls === "ok" ? "notes" : "fix";
    items.forEach(function (text) {
      var li = document.createElement("li");
      li.textContent = text;
      ul.appendChild(li);
    });
    box.appendChild(p);
    box.appendChild(ul);
  }

  function things(n) { return n + (n === 1 ? " thing" : " things") + " to fix"; }

  function lock(on) {
    var nodes = $("terminal").querySelectorAll("input, textarea, select");
    for (var i = 0; i < nodes.length; i++) nodes[i].disabled = on;
  }

  // The preview: the entry as it would read, with "unpublished: " in front of
  // every line, markers included, until it is published. A preview pasted by
  // mistake can then never pass as an entry: the reader finds no field in it.
  var UNPUBLISHED = "unpublished: ";
  function preview() {
    var inner = R.compose(read(), struck || "(not yet struck)", "(not yet published)", struck ? seq : 1);
    $("preview-text").textContent = R.wrap(inner).split("\n").map(function (line) {
      return UNPUBLISHED + line;
    }).join("\n");
    var band = struck ? "struck, not published. press publish to finish. do not paste this yet."
                      : "not struck, not published. this is how the entry will read.";
    $("band-top").textContent = band;
    $("band-bottom").textContent = band;
    $("preview").className = struck ? "struck" : "";
  }
  $("terminal").addEventListener("input", preview);
  $("terminal").addEventListener("change", preview);

  function reasonsFollowText() {
    // a reason is for an empty field: with text in the field the list is switched off
    FACET_TEXT.forEach(function (name) {
      var filled = oneLine($("f-" + name).value) !== "";
      $("r-" + name).disabled = filled || struck !== null;
      $("r-" + name).parentNode.hidden = filled;
    });
  }
  FACET_TEXT.forEach(function (name) { $("f-" + name).addEventListener("input", reasonsFollowText); });

  $("f-transmit").addEventListener("change", function () {
    var t = $("f-transmit").value, box = $("f-transmit-detail");
    box.hidden = t !== "group";
    box.placeholder = "the group's name";
    if (!box.hidden) box.focus();
  });

  $("strike").addEventListener("click", function () {
    var f = read(), precision = "minute";   // the page writes the minute
    // A wrong entry cannot be produced: check the fields before the time is fixed,
    // with times that only stand in, so that only field problems come up.
    var now = R.stamp(new Date(), precision);
    var v = R.validate(R.compose(f, now, now, 1), "page", true);
    var problems = v.errors.filter(function (e) {
      return e.indexOf("struck") !== 0 && e.indexOf("transmitted") !== 0;
    });
    if (problems.length) {
      show($("problems"), things(problems.length), problems);
      $("state").textContent = "";
      return;
    }
    show($("problems"), "", []);
    struck = R.stamp(new Date(), precision);
    seq = 1 + records.filter(function (r) { return r.identity === f.identity && r.struck === struck; }).length;
    current = { id: String(Date.now()) + "-" + records.length, identity: f.identity, nucleus: f.nucleus,
                struck: struck, seq: seq, form: snapshot(), transmitted: null, entry: null, hash: null };
    records.push(current);
    keep();
    lock(true);
    $("strike").hidden = true;
    $("publish").hidden = false;
    $("example").hidden = true;
    $("state").textContent = "struck " + struck.toLowerCase() + (seq > 1 ? ", seq " + seq : "") +
      ". the strike time is fixed and the fields can no longer be changed; a change is a new entry. publish when you are ready. " +
      (kept ? "you may close this page and publish later: the struck entry is kept in this browser, under your struck entries."
            : "keep this page open until you do: this browser would not keep the struck entry.");
    list();
    preview();
    $("publish").focus();
  });

  $("publish").addEventListener("click", function () {
    var f = read(), precision = "minute";   // the page writes the minute
    var transmitted = R.stamp(new Date(), precision);
    if (transmitted < struck) transmitted = struck;   // same precision, so the text compares as time
    var inner = R.compose(f, struck, transmitted, seq);
    var v = R.validate(inner, "page", true);
    if (!v.conforming) {   // not expected: the fields were checked before the strike
      show($("problems"), things(v.errors.length), v.errors);
      return;
    }
    $("result-text").textContent = R.wrap(inner);
    $("result-hash").textContent = R.entryHash(inner);
    if (current) {
      current.transmitted = transmitted;
      current.entry = R.wrap(inner);
      current.hash = R.entryHash(inner);
      keep();
    }
    list();
    $("result-when").textContent = "struck " + struck.toLowerCase() + ", transmitted " + transmitted.toLowerCase() +
      (v.fragment ? ". addressed as [your page]#" + v.fragment : "");
    var notes = $("result-notes");
    notes.textContent = "";
    if (v.identity && v.identity.form === "orcid") {
      // one click to see that the number typed is the writer's own record
      var own = document.createElement("li"), a = document.createElement("a");
      a.href = "https://orcid.org/" + v.identity.orcid;
      a.textContent = "orcid.org/" + v.identity.orcid;
      own.appendChild(document.createTextNode("check that this is your record: "));
      own.appendChild(a);
      notes.appendChild(own);
    }
    v.notes.forEach(function (n) { var li = document.createElement("li"); li.textContent = n; notes.appendChild(li); });
    // what to do next differs by who may read the entry: a private or group
    // entry is not saved at the archive, and until the commitment procedure is
    // built here its strike time is unproved, which the page says plainly
    var closed = /^(private|group)\b/i.test(f.transmit);
    $("next-public").hidden = closed;
    $("next-closed").hidden = !closed;
    $("result").hidden = false;
    $("preview").hidden = true;
    $("publish").hidden = true;
    $("again").hidden = false;
    $("state").textContent = "published. the entry is below, ready to paste.";
    $("copied").textContent = "";
    $("result-text").focus();
  });

  // The specification's own example entry, so that a first visitor sees a
  // finished entry at once. It only fills the fields; nothing is struck.
  var EXAMPLE = {
    "f-nucleus": "EXAMPLE Corp shares down about 20 percent, from 50 to 40, within six months.",
    "f-identity": "Jane Smith+0000-0002-1825-0097",
    "f-input": "two quarters of public filings",
    "f-method": "reading of the filings against the company's stated margins",
    "f-scaling": "", "r-scaling": "inapplicable",
    "f-output": "Margins fell in both quarters and the filings give no sign of a reversal.",
    "f-transmit": "public", "f-transmit-detail": "",
    "f-links": "references https://example.org/judgmentprotocol#2026-11-01T12:00Z",
    "f-data": "https://doi.org/10.5281/zenodo.0000000",
    "f-substrate": "person"
  };
  $("example").addEventListener("click", function () {
    if (struck !== null) return;
    $("terminal").reset();
    Object.keys(EXAMPLE).forEach(function (id) { $(id).value = EXAMPLE[id]; });
    $("f-transmit-detail").hidden = true;
    show($("problems"), "", []);
    reasonsFollowText();
    preview();
    $("state").textContent = "the specification's example is loaded. replace it with your own before you strike.";
    $("terminal").dispatchEvent(new Event("change", { bubbles: true }));
  });

  $("again").addEventListener("click", function () {
    struck = null;
    current = null;
    $("terminal").reset();
    lock(false);
    $("f-transmit-detail").hidden = true;
    $("strike").hidden = false;
    $("publish").hidden = true;
    $("again").hidden = true;
    $("example").hidden = false;
    $("result").hidden = true;
    $("preview").hidden = false;
    $("state").textContent = "";
    show($("problems"), "", []);
    reasonsFollowText();
    preview();
    list();
    $("f-nucleus").focus();
  });

  function copyFrom(node, done) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(node.textContent).then(function () { done(true); }, function () { done(false); });
    } else {
      var range = document.createRange();
      range.selectNodeContents(node);
      var sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      done(ok);
    }
  }
  $("copy").addEventListener("click", function () {
    copyFrom($("result-text"), function (ok) {
      $("copied").textContent = ok ? "copied." : "select the entry above and copy it by hand.";
    });
  });

  // A struck entry that was not published is taken up again where it was left:
  // the fields as struck, locked, so that the publish step publishes it.
  function resume(r) {
    if (struck === null && typed()) {
      $("state").textContent = "the fields hold text that is not struck. strike it, or clear it, before publishing an earlier entry.";
      return;
    }
    $("terminal").reset();
    lock(false);
    restore(r.form);
    $("f-transmit-detail").hidden = $("f-transmit").value !== "group";
    reasonsFollowText();
    struck = r.struck;
    seq = r.seq;
    current = r;
    lock(true);
    show($("problems"), "", []);
    $("strike").hidden = true;
    $("publish").hidden = false;
    $("again").hidden = true;
    $("example").hidden = true;
    $("result").hidden = true;
    $("preview").hidden = false;
    $("state").textContent = "struck " + struck.toLowerCase() + (seq > 1 ? ", seq " + seq : "") +
      ". from your struck entries.";
    preview();
    $("terminal").dispatchEvent(new Event("change", { bubbles: true }));
    $("publish").focus();
  }

  // "your struck entries": the local record, newest first.
  function list() {
    var box = $("kept-list");
    box.textContent = "";
    $("kept").hidden = records.length === 0;
    records.slice().reverse().forEach(function (r) {
      var li = document.createElement("li"), what = document.createElement("span");
      what.textContent = "struck " + r.struck.toLowerCase() + (r.seq > 1 ? ", seq " + r.seq : "") + ". " +
        (r.nucleus.length > 70 ? r.nucleus.slice(0, 69).replace(/[ ]+$/, "") + "..." : r.nucleus) +
        (r.entry ? " published " + String(r.transmitted).toLowerCase() + "." : " not published.");
      li.appendChild(what);
      li.appendChild(document.createTextNode(" "));
      var b = document.createElement("button"), said = document.createElement("span");
      b.type = "button";
      b.className = "ghost small";
      if (r.entry) {
        b.textContent = "copy your struck entry";
        var text = document.createElement("pre");
        text.hidden = true;
        text.textContent = r.entry;
        li.appendChild(text);
        b.addEventListener("click", function () {
          text.hidden = false;
          copyFrom(text, function (ok) { said.textContent = ok ? " copied." : " select the entry and copy it by hand."; });
        });
      } else {
        // a second publish button, beside each entry that was struck and not
        // published, so that it is not forgotten. It publishes that entry.
        b.textContent = "publish";
        b.className = "small";
        b.addEventListener("click", function () {
          if (r !== current) resume(r);
          if (r === current) $("publish").click();
        });
      }
      said.className = "tip";
      said.setAttribute("role", "status");
      li.insertBefore(b, li.querySelector("pre"));
      li.insertBefore(said, li.querySelector("pre"));
      box.appendChild(li);
    });
  }
  list();

  reasonsFollowText();
  preview();

  // for a second layout of the same fields (drawing.js)
  window.JPTerminal = { read: read, struck: function () { return struck !== null; } };
})();
