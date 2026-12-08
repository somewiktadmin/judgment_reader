// Judgment Protocol: the terminal page, second layout. The entry is filled in
// on its own drawing: select the nucleus or a facet and its field opens in a
// centered popup. The fields themselves, the strike and publish steps and the
// preview are page.js, unchanged; this file only moves each field into a popup
// and writes what was typed onto the drawing.
// Copyright (C) 2026 Susarb LLC. License: GNU AGPL v3.
"use strict";

(function () {
  var T = JPTerminal;
  function $(id) { return document.getElementById(id); }
  var STOPS = ["nucleus", "identity", "input", "method", "scaling", "output"];  // what must be filled, in order
  var PARTS = STOPS.concat(["transmit"]);
  var form = $("terminal"), pops = {};

  function button(text, cls) {
    var b = document.createElement("button");
    b.type = "button";
    b.textContent = text;
    if (cls) b.className = cls;
    return b;
  }

  function popup(id, body, nextText) {
    var d = document.createElement("dialog");
    d.className = "pop";
    d.id = "pop-" + id;
    d.appendChild(body);
    var p = document.createElement("p");
    p.className = "actions";
    var next = button(nextText), close = button("close", "ghost");
    p.appendChild(next);
    p.appendChild(close);
    d.appendChild(p);
    form.appendChild(d);   // inside the form, so page.js still hears every change
    close.addEventListener("click", function () { d.close(); });
    d.addEventListener("close", draw);
    pops[id] = d;
    return next;
  }

  // each field leaves the column and gets a popup of its own
  PARTS.forEach(function (name) {
    var field = $("f-" + name).closest(".field");
    var next = popup(name, field, "next");
    next.addEventListener("click", function () { complete(name); });
    var controls = field.querySelectorAll("textarea, input[type=text]");
    for (var i = 0; i < controls.length; i++) controls[i].setAttribute("enterkeyhint", "next");
    // Every field is one line, so Enter never means a new line: it means done.
    field.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
        ev.preventDefault();
        complete(name);
      }
    });
  });
  var more = $("optional");
  more.open = true;
  popup("more", more, "done").addEventListener("click", function () { pops.more.close(); });
  $("open-more").addEventListener("click", function () { open("more"); });

  function empty(name) { return !T.read()[name]; }

  function open(id) {
    var d = pops[id];
    if (!d.open) d.showModal();
    var first = d.querySelector("textarea:not(:disabled), input:not(:disabled):not([hidden]), select:not(:disabled)");
    if (first) first.focus();
  }

  // Finishing a field goes on to the first one still empty: nucleus first,
  // whichever part was started with. With nothing left empty, to the button.
  function complete(name) {
    pops[name].close();
    var rest = STOPS.filter(function (n) { return n !== name && empty(n); });
    if (rest.length && !T.struck()) open(rest[0]);
    else (T.struck() ? $("publish") : $("strike")).focus();
  }

  function wrap(text, width, lines) {
    var words = text.split(" "), out = [], line = "";
    words.forEach(function (w) {
      while (w.length > width) {            // a word longer than a line is broken
        if (line) { out.push(line); line = ""; }
        out.push(w.slice(0, width));
        w = w.slice(width);
      }
      if (!line) line = w;
      else if ((line + " " + w).length <= width) line += " " + w;
      else { out.push(line); line = w; }
    });
    if (line) out.push(line);
    if (out.length > lines) {
      out = out.slice(0, lines);
      out[lines - 1] = out[lines - 1].slice(0, width - 1).replace(/[ ]+$/, "") + "\u2026";
    }
    return out;
  }

  function draw() {
    var f = T.read();
    PARTS.forEach(function (name) {
      var g = form.querySelector("[data-part=" + name + "]"), value = f[name], rows;
      if (name === "nucleus") {
        rows = value ? wrap(value, 16, 3) : ["not given"];
        var top = -2 - 9 * (rows.length - 1);
        for (var i = 0; i < 3; i++) {
          var t = $("n-" + i);
          t.textContent = rows[i] || "";
          t.setAttribute("y", top + 19 * i);
        }
      } else {
        rows = value ? wrap(value, 22, 2) : g.getAttribute("data-gloss").split("|");
        $("v-" + name + "-0").textContent = rows[0] || "";
        $("v-" + name + "-1").textContent = rows[1] || "";
      }
      g.setAttribute("class", g.getAttribute("class").replace(/ filled/g, "") + (value ? " filled" : ""));
      g.setAttribute("aria-label", name + ": " + (value || "not given, select to fill in"));
      var dot = $("dot-" + name);
      if (dot) dot.textContent = STOPS.indexOf(name) >= 0 && !value ? " \u25cf" : "";
    });
  }

  var parts = form.querySelectorAll(".part");
  for (var i = 0; i < parts.length; i++) {
    (function (g) {
      var name = g.getAttribute("data-part");
      g.addEventListener("click", function () { open(name); });
      g.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(name); }
      });
    })(parts[i]);
  }

  form.addEventListener("input", draw);
  form.addEventListener("change", draw);
  ["strike", "publish", "again"].forEach(function (id) {
    $(id).addEventListener("click", function () { setTimeout(draw, 0); });
  });
  draw();
})();
