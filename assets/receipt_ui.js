/* Every untrusted value is textContent. Loading a receipt never loads its subject or runs code. */
'use strict';
document.addEventListener('DOMContentLoaded', () => {
  const R = GuldoReceipt, V = GuldoVerify, $ = id => document.getElementById(id);
  let receipt = null, generation = 0;
  const say = text => { $('r-status').textContent = text; };
  function text(parent, tag, value) {const el = document.createElement(tag); el.textContent = value; parent.append(el); return el;}
  async function display(r, token) {
    await R.verify(r); if (token !== generation) return;
    const out = $('r-out'); out.replaceChildren(); receipt = r;
    text(out, 'h2', r.outcome.toUpperCase() + ' — claimed outcome');
    text(out, 'p', 'Integrity checked. ' + (r.signer ? 'Signed by key ' + r.signer + '. A key is not a verified person.' : 'Unsigned. Verifier name is a claim, not an authenticated identity.'));
    text(out, 'p', r.claim_limit);
    text(out, 'p', 'Receipt ID: ' + r.receipt_id).className = 'mono';
    text(out, 'p', 'Implementation: ' + r.verifier.implementation + ' / ' + r.verifier.name + ' / version ' + r.verifier.version);
    text(out, 'p', 'Claimed at (self-asserted): ' + r.claimed_at);
    text(out, 'p', 'Round: ' + r.subject.round_id + ' | Domain: ' + r.subject.domain);
    text(out, 'p', 'Manifest: ' + (r.subject.manifest_sha256 || 'unavailable')).className = 'mono';
    text(out, 'h3', 'Not checked'); const ul = document.createElement('ul'); out.append(ul);
    for (const s of r.not_checked) text(ul, 'li', s);
    if (!r.not_checked.length) text(ul, 'li', 'No omissions declared; inspect the checks and claim limit.');
    text(out, 'h3', 'Checks'); const list = document.createElement('ul'); out.append(list);
    for (const c of r.checks) text(list, 'li', c.state.toUpperCase() + ' — ' + c.name + ': ' + c.detail);
    const detail = document.createElement('details'); out.append(detail); text(detail, 'summary', 'Recorded trust keys, options and source hashes');
    text(detail, 'pre', JSON.stringify({inputs: r.inputs, source_hashes: r.verifier.source_hashes}, null, 2));
    await R.actions(out, r); say('Receipt intact; not yet reproduced.');
  }
  async function load(raw, isLink) {
    const token = ++generation; receipt = null; $('r-out').replaceChildren(); say('Checking receipt…');
    try { await display(isLink ? await R.fromLink(raw) : R.parse(raw), token); }
    catch (e) { if (token === generation) say('REJECTED: ' + e.message); }
  }
  $('r-file').addEventListener('change', async e => {
    const file = e.target.files[0]; if (!file) return;
    if (file.size > R.LIMIT) { receipt = null; generation++; $('r-out').replaceChildren(); say('REJECTED: receipt exceeds 128 KiB.'); return; }
    await load(new Uint8Array(await file.arrayBuffer()), false);
  });
  async function rerun(files) {
    if (!receipt) {say('Load an intact receipt first.'); return;}
    const r = receipt, token = generation; say('Re-running with the recorded options and trust keys…');
    try {
      const [status, detail] = await R.reproduce(r, files, await R.sources());
      if (token === generation) say(status.toUpperCase() + ': ' + detail);
    } catch (e) {if (token === generation) say('CANNOT REPRODUCE: ' + e.message);}
  }
  function bounded(n, bytes) { if (n > 2000 || bytes > 100 * 1024 * 1024) throw new Error('Bundle limit is 2000 files / 100 MB.'); }
  function rootOf(map) {
    const roots = Object.keys(map).filter(p => p === 'BUNDLE.json' || p.endsWith('/BUNDLE.json'));
    if (roots.length !== 1) throw new Error('Choose exactly one bundle with BUNDLE.json.');
    const prefix = roots[0].slice(0, -11), files = Object.create(null);
    for (const [p, b] of Object.entries(map)) if (p.startsWith(prefix)) files[p.slice(prefix.length)] = b;
    return files;
  }
  $('r-bundle').addEventListener('change', async e => {
    try {
      const list = [...e.target.files], map = Object.create(null); let bytes = 0;
      bounded(list.length, 0);
      for (const f of list) {bytes += f.size; bounded(list.length, bytes); map[f.webkitRelativePath || f.name] = new Uint8Array(await f.arrayBuffer());}
      await rerun(rootOf(map));
    } catch (e) {say('CANNOT REPRODUCE: ' + e.message);}
  });
  const drop = $('r-drop');
  drop.addEventListener('dragover', e => {e.preventDefault();});
  drop.addEventListener('drop', async e => {
    e.preventDefault(); const map = Object.create(null); let n = 0, bytes = 0;
    async function visit(entry, prefix, depth) {
      if (depth > 32) throw new Error('Folder nesting limit exceeded.');
      if (entry.isFile) {
        const f = await new Promise((resolve, reject) => entry.file(resolve, reject));
        n++; bytes += f.size; bounded(n, bytes);
        map[prefix + entry.name] = new Uint8Array(await f.arrayBuffer());
      } else if (entry.isDirectory) {
        const reader = entry.createReader();
        for (;;) {const batch = await new Promise((res, rej) => reader.readEntries(res, rej)); if (!batch.length) break; for (const item of batch) await visit(item, prefix + entry.name + '/', depth + 1);}
      }
    }
    try {
      const entries = [...e.dataTransfer.items].map(i => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
      if (!entries.length) throw new Error('Use the Choose bundle folder button in this browser.');
      for (const entry of entries) await visit(entry, '', 0);
      await rerun(rootOf(map));
    } catch (e) {say('CANNOT REPRODUCE: ' + e.message);}
  });
  window.addEventListener('hashchange', () => load(location.hash, true));
  if (location.hash) load(location.hash, true);
});
