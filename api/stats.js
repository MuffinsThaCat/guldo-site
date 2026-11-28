// GET /api/stats                  the numbers as JSON
// GET /api/stats?format=html      the same as a readable page
// Send the key as a header:  Authorization: Bearer <STATS_KEY>  (the STATS_KEY environment variable on Vercel).
// It is never accepted in the web address, so it cannot end up in browser history or logs. Anyone with it can read the numbers; nobody can change them through this address.
const crypto = require("crypto");

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const daysAgo = (n) => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10);
const K = (...p) => ["g"].concat(p).join(":");

async function redis(commands) {
  const url = process.env.KV_REST_API_URL || process.env.UPSTASH_REDIS_REST_URL;
  const token = process.env.KV_REST_API_TOKEN || process.env.UPSTASH_REDIS_REST_TOKEN;
  if (!url || !token) throw new Error("Redis is not connected");
  const r = await fetch(url + "/pipeline", { method: "POST", headers: { Authorization: "Bearer " + token, "content-type": "application/json" }, body: JSON.stringify(commands) });
  if (!r.ok) throw new Error("Redis " + r.status);
  return (await r.json()).map((x) => { if (x.error) throw new Error(x.error); return x.result; });
}
const pairs = (flat) => { const o = {}; for (let i = 0; i < (flat || []).length; i += 2) o[flat[i]] = Number(flat[i + 1]); return o; };
const same = (a, b) => { const x = Buffer.from(String(a)), y = Buffer.from(String(b)); return x.length === y.length && crypto.timingSafeEqual(x, y); };
const top = (o, n) => Object.entries(o).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, n).map(([name, count]) => ({ name, count }));

function windows(byDay) {
  const t = daysAgo(0), d7 = daysAgo(6), d30 = daysAgo(29);
  const s = { total: 0, today: 0, last7: 0, last30: 0 };
  Object.keys(byDay).forEach((d) => { const n = byDay[d]; s.total += n; if (d === t) s.today += n; if (d >= d7) s.last7 += n; if (d >= d30) s.last30 += n; });
  return s;
}

module.exports = async function handler(req, res) {
  res.setHeader("cache-control", "no-store");
  const json = (code, obj) => { res.setHeader("content-type", "application/json; charset=utf-8"); res.status(code).send(JSON.stringify(obj, null, 2)); };
  try {
    if (!process.env.STATS_KEY) return json(503, { error: "Stats are off until the STATS_KEY environment variable is set." });
    const q = req.query || Object.fromEntries(new URL(req.url, "http://x").searchParams);
    const given = String(req.headers.authorization || "").replace(/^Bearer\s+/i, "");
    if (!given || !same(given, process.env.STATS_KEY)) return json(401, { error: "Wrong or missing key. Send it as an Authorization: Bearer header (not in the address)." });

    const names = ((await redis([["SMEMBERS", K("ev")]]))[0] || []).sort();
    const days30 = []; for (let i = 29; i >= 0; i--) days30.push(daysAgo(i));
    const cmds = [["HGETALL", K("uv")]];
    names.forEach((e) => { cmds.push(["HGETALL", K("d", e)]); cmds.push(["HGETALL", K("v", e)]); });
    days30.forEach((d) => { cmds.push(["HGETALL", K("ref", d)]); cmds.push(["HGETALL", K("geo", d)]); cmds.push(["HGETALL", K("dev", d)]); });
    const rows = await redis(cmds);
    let k = 0;
    const uv = pairs(rows[k++]);
    const events = {};
    names.forEach((e) => {
      const counts = pairs(rows[k++]), vis = pairs(rows[k++]);
      const days = Object.keys(counts).sort();
      if (!days.length) return;
      events[e] = Object.assign(windows(counts), { visitor_days: Object.values(vis).reduce((a, b) => a + b, 0), visitor_days_last7: windows(vis).last7, visitor_days_last30: windows(vis).last30, since: days[0] });
    });
    const ref = {}, geo = {}, dev = {};
    days30.forEach((d) => {
      const r = pairs(rows[k++]), g = pairs(rows[k++]), v = pairs(rows[k++]);
      Object.keys(r).forEach((x) => { ref[x] = (ref[x] || 0) + r[x]; });
      Object.keys(g).forEach((x) => { geo[x] = (geo[x] || 0) + g[x]; });
      Object.keys(v).forEach((x) => { dev[x] = (dev[x] || 0) + v[x]; });
    });
    const payload = {
      generated_at: new Date().toISOString(),
      note: "Counts of what happened (total) and distinct anonymous visitors per day (visitor_days: the same person on two days counts twice). today / last7 / last30 are UTC days. referrers, countries and devices are counted once per visitor-day, from the visitor's first page view that day, for the last 30 days. Ad blockers and Do Not Track hide some visitors: treat every number as a floor.",
      visitors: Object.assign(windows(uv), { daily_last30: days30.map((d) => ({ day: d, n: uv[d] || 0 })) }),
      events,
      referrers_last30: top(ref, 25), countries_last30: top(geo, 25), devices_last30: top(dev, 5),
    };
    if (q.format !== "html") return json(200, payload);
    let html = `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Guldo counts</title>
<style>body{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#111}h2{margin-top:2rem}table{border-collapse:collapse;width:100%}th,td{text-align:right;padding:.35rem .6rem;border-bottom:1px solid #ddd}th:first-child,td:first-child{text-align:left}small{color:#666}</style>
<h1>Guldo counts</h1><small>${esc(payload.generated_at)} · ${esc(payload.note)}</small>
<h2>Visitors</h2><p>today ${payload.visitors.today} · 7 days ${payload.visitors.last7} · 30 days ${payload.visitors.last30} · all time ${payload.visitors.total} (visitor-days)</p>
<h2>Events</h2><table><tr><th>event</th><th>today</th><th>7 days</th><th>30 days</th><th>all time</th><th>visitor-days</th></tr>`;
    Object.keys(events).forEach((e) => { const s = events[e]; html += `<tr><td>${esc(e)}</td><td>${s.today}</td><td>${s.last7}</td><td>${s.last30}</td><td>${s.total}</td><td>${s.visitor_days}</td></tr>`; });
    html += "</table>";
    [["Referrers (30 days)", payload.referrers_last30], ["Countries (30 days)", payload.countries_last30], ["Devices (30 days)", payload.devices_last30]].forEach(([title, list]) => {
      html += `<h2>${esc(title)}</h2><table>` + list.map((x) => `<tr><td>${esc(x.name)}</td><td>${x.count}</td></tr>`).join("") + "</table>";
    });
    res.setHeader("content-type", "text/html; charset=utf-8"); res.status(200).send(html);
  } catch (e) {
    console.error(e); json(500, { error: "Could not read the counts." });
  }
};
