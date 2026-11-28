// POST /api/hit   body {"event": "...", "site": "Guldo", "page": "...", "ref": "..."}   -> always 204
// Guldo's own counter (the same design as the Rogue Wave one, with more events). Runs on Vercel; the numbers live in a Redis database (Upstash, from Vercel's Marketplace).
// No cookies. No IP address or browser string is stored by us: a visitor is a hash of (secret SALT + today's date + IP + browser) that changes every day and is kept
// for at most three days (the sets expire 48 hours after their last write, and a set is per UTC day), to avoid counting the same person twice in a day. Only totals are kept: per event and day, per referring website and day, per country and day,
// per device class (phone or computer) and day. Vercel keeps its own request logs outside this code.
const crypto = require("crypto");

const SITE = "Guldo";
// the pages the site has (clean addresses, no .html); keep in step with build_site.PAGES: test_site_analytics.py checks it
const PAGES = ["index", "install", "domains", "propose", "guide", "method", "results", "preregistrations", "compete", "certify", "agent", "verify", "buyers", "log", "claims", "limits", "audit", "privacy"];
const ROUND_PAGE = /^round-[a-z0-9-]{1,30}$/;       // one page per scheduled competition; counted only while there are fewer than MAX_DYNAMIC of them
const MAX_DYNAMIC = 120;
const PAGE_EVENTS = ["pv", "eng"];                  // pv = a page was opened; eng = it stayed open 30 s with the page visible and the reader doing something
const EVENTS = ["download-zip", "copy-install", "outbound-pypi", "outbound-github", "verify-run", "verify-demo", "verify-ok", "verify-warn", "verify-bad", "buyers-print"];
const BOT = /bot|crawl|spider|slurp|headless|preview|curl|wget|python-requests|httpclient|monitor|lighthouse|pingdom|uptime/i;
const sha = (t) => crypto.createHash("sha256").update(t).digest("hex").slice(0, 16);
const K = (...p) => ["g"].concat(p).join(":");      // every key starts with g: so the database can be shared with another site without collisions

async function redis(commands) {
  const url = process.env.KV_REST_API_URL || process.env.UPSTASH_REDIS_REST_URL;
  const token = process.env.KV_REST_API_TOKEN || process.env.UPSTASH_REDIS_REST_TOKEN;
  if (!url || !token) throw new Error("Redis is not connected (missing KV_REST_API_URL / KV_REST_API_TOKEN)");
  const r = await fetch(url + "/pipeline", { method: "POST", headers: { Authorization: "Bearer " + token, "content-type": "application/json" }, body: JSON.stringify(commands) });
  if (!r.ok) throw new Error("Redis " + r.status);
  return (await r.json()).map((x) => { if (x.error) throw new Error(x.error); return x.result; });
}

function referrer(raw) {
  let h = String(raw || "").toLowerCase().trim();
  if (!/^[a-z0-9.-]{3,60}$/.test(h) || h.indexOf(".") < 0) return "";
  h = h.replace(/^www\./, "");
  if (h === "guldo.org" || h.endsWith(".guldo.org") || h.endsWith(".vercel.app")) return "";
  return h;
}

module.exports = async function handler(req, res) {
  res.setHeader("cache-control", "no-store");
  try {
    if (req.method !== "POST") { res.status(405).end(); return; }
    if (!process.env.SALT) { console.error("SALT is not set; not counting"); res.status(204).end(); return; }

    // fail closed: with ALLOWED_ORIGINS unset only the real site counts (previews and other sites do not), so a forgotten variable cannot inflate the numbers
    let allowed = (process.env.ALLOWED_ORIGINS || "").split(",").map((s) => s.trim()).filter(Boolean);
    if (!allowed.length) allowed = ["https://guldo.org"];
    let origin = req.headers.origin || "";
    if (!origin && req.headers.referer) { try { origin = new URL(req.headers.referer).origin; } catch (e) { origin = ""; } }   // some browsers omit Origin on a same-site beacon: use the Referer's origin instead
    if (!allowed.includes(origin)) { res.status(204).end(); return; }
    const ua = String(req.headers["user-agent"] || "");
    if (BOT.test(ua)) { res.status(204).end(); return; }

    let body = req.body;
    if (Buffer.isBuffer(body)) body = body.toString("utf8");
    if (typeof body === "string") { try { body = JSON.parse(body); } catch (e) { body = {}; } }
    body = body && typeof body === "object" ? body : {};
    const event = String(body.event || "");
    if (String(body.site || "") !== SITE) { res.status(204).end(); return; }
    let name, dynamic = false;
    if (PAGE_EVENTS.includes(event)) {
      const page = String(body.page || "");
      if (PAGES.includes(page)) name = event + ":" + page;
      else if (ROUND_PAGE.test(page)) { name = event + ":" + page; dynamic = true; }
      else { res.status(204).end(); return; }
    } else if (EVENTS.includes(event)) name = event;
    else { res.status(204).end(); return; }

    const ip = String(req.headers["x-forwarded-for"] || "").split(",")[0].trim() || (req.socket && req.socket.remoteAddress) || "";
    const day = new Date().toISOString().slice(0, 10);
    const vid = sha([process.env.SALT, day, ip, ua].join("|"));

    // at most 60 counts a minute from one address
    const rl = K("rl", sha(process.env.SALT + "|" + ip), Math.floor(Date.now() / 60000));
    const [n] = await redis([["INCR", rl], ["EXPIRE", rl, 120]]);
    if (n > 60) { res.status(204).end(); return; }

    if (dynamic) {   // a bounded number of distinct round pages, so a hostile sender cannot grow the database
      const [member, size] = await redis([["SISMEMBER", K("ev"), name], ["SCARD", K("ev")]]);
      if (!member && size >= MAX_DYNAMIC + PAGES.length * 2 + EVENTS.length) { res.status(204).end(); return; }
    }

    const seen = K("s", name, day);
    const out = await redis([
      ["HINCRBY", K("d", name), day, 1],     // how many times
      ["SADD", seen, vid],                    // is this visitor new today, for this event?
      ["EXPIRE", seen, 172800],
      ["SADD", K("ev"), name],                // which events exist
    ]);
    if (out[1] === 1) await redis([["HINCRBY", K("v", name), day, 1]]);   // visitor-days for this event

    if (event === "pv") {                     // the first page view of a visitor's day also counts the visitor, where from, and on what kind of device
      const u = K("u", day);
      const first = await redis([["SADD", u, vid], ["EXPIRE", u, 172800]]);
      if (first[0] === 1) {
        const cmds = [["HINCRBY", K("uv"), day, 1], ["HINCRBY", K("dev", day), /mobi|android|iphone|ipad/i.test(ua) ? "phone-or-tablet" : "computer", 1]];
        const cc = String(req.headers["x-vercel-ip-country"] || "").toUpperCase();
        if (/^[A-Z]{2}$/.test(cc)) cmds.push(["HINCRBY", K("geo", day), cc, 1]);
        const ref = referrer(body.ref);
        if (ref) {                             // at most 200 distinct referring sites a day
          const [has, len] = await redis([["HEXISTS", K("ref", day), ref], ["HLEN", K("ref", day)]]);
          if (has || len < 200) cmds.push(["HINCRBY", K("ref", day), ref, 1]);
        } else cmds.push(["HINCRBY", K("ref", day), "(direct or this site)", 1]);
        await redis(cmds);
      }
    }
    res.status(204).end();
  } catch (e) {
    console.error(e);
    res.status(204).end();   // counting must never break the site
  }
};
