/* Guldo's own page counter (see privacy.html). No cookies, no storage, no fingerprinting: it sends a few named events to /api/hit on this same site.
   It does nothing when the browser says Do Not Track or Global Privacy Control, and nothing off http(s). It never reads what a person types or what a bundle contains. */
(function () {
  "use strict";
  var URL = "/api/hit", SITE = "Guldo";
  try {
    if (navigator.doNotTrack === "1" || window.doNotTrack === "1" || navigator.msDoNotTrack === "1" || navigator.globalPrivacyControl) return;
    if (location.protocol !== "https:" && location.protocol !== "http:") return;
  } catch (e) { return; }

  function page() { return location.pathname.replace(/^\/+|\/+$/g, "").replace(/\.html$/, "") || "index"; }
  function send(event, extra) {
    try {
      var body = { event: event, site: SITE };
      for (var k in extra) body[k] = extra[k];
      if (navigator.sendBeacon) navigator.sendBeacon(URL, JSON.stringify(body));
      else fetch(URL, { method: "POST", body: JSON.stringify(body), keepalive: true });
    } catch (e) { /* counting must never break the page */ }
  }
  function refHost() {
    try {
      if (!document.referrer) return "";
      var h = new window.URL(document.referrer).hostname;
      return h && h !== location.hostname ? h : "";
    } catch (e) { return ""; }
  }

  var P = page();
  send("pv", { page: P, ref: refHost() });

  // engaged: the page stayed visible for 30 seconds and the reader scrolled, clicked or typed
  var visible = 0, acted = false, done = false;
  function act() { acted = true; }
  ["scroll", "pointerdown", "keydown", "touchstart"].forEach(function (ev) { window.addEventListener(ev, act, { passive: true, once: true }); });
  var timer = setInterval(function () {
    if (document.visibilityState === "visible") visible++;
    if (!done && visible >= 30 && acted) { done = true; clearInterval(timer); send("eng", { page: P }); }
  }, 1000);

  var ran = false;                               // a Verify run was counted on this page load
  function run() { ran = true; send("verify-run"); }

  // clicks, recognised by what they point at (no markup on the pages needs to change)
  document.addEventListener("click", function (e) {
    var t = e.target && e.target.closest ? e.target.closest("a,button") : null;
    if (!t) return;
    var href = t.getAttribute("href") || "";
    if (t.id === "v-go") return run();
    if (t.id === "v-demo") { ran = true; return send("verify-demo"); }
    if (t.tagName === "A" && /downloads\/[^?#]+\.zip$/.test(href)) return send("download-zip");
    if (t.tagName === "A" && /^https?:\/\/([^/]*\.)?pypi\.org\//.test(href)) return send("outbound-pypi");
    if (t.tagName === "A" && /^https?:\/\/([^/]*\.)?github\.com\//.test(href)) return send("outbound-github");
    if (t.tagName === "BUTTON" && t.hasAttribute("data-copy") && /guldo-cli|pipx|pip install/.test(t.getAttribute("data-copy") || "")) return send("copy-install");
  }, true);

  // the Verify page: choosing or dropping a folder starts a check; the result banner says how it ended (ok / warn / bad). Only the outcome class is sent.
  var out = document.getElementById("v-out");
  if (out) {
    var drop = document.getElementById("v-drop"), folder = document.getElementById("v-folder"), seen = typeof WeakSet === "function" ? new WeakSet() : null;
    if (folder) folder.addEventListener("change", run);
    if (drop) drop.addEventListener("drop", run);
    if (typeof MutationObserver === "function") new MutationObserver(function () {
      var b = out.querySelector(".vbanner");
      if (!b || (seen && seen.has(b))) return;
      if (seen) seen.add(b);
      if (!ran) { ran = true; send("verify-run"); }     // a check started from a link (?bundle=...) or the demo button has a result but no click of ours
      send(/\bv-ok\b/.test(b.className) ? "verify-ok" : /\bv-warn\b/.test(b.className) ? "verify-warn" : "verify-bad");
    }).observe(out, { childList: true });
  }

  // the one-page certificate guide on the Buyers page was printed
  if (P === "buyers") window.addEventListener("beforeprint", function () { send("buyers-print"); });
})();
