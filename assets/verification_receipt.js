/* Receipt v1: bounded, strictly validated, number-free canonical JSON. No receipt is HTML. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./guldo_verify.js'));
  else root.GuldoReceipt = factory(root.GuldoVerify);
})(typeof self !== 'undefined' ? self : this, function (V) {
  'use strict';
  const FORMAT = 'guldo-verification-receipt-v1', VERSION = '1', LIMIT = 131072;
  const CLAIM_LIMIT = "This receipt records claimed checks, not proof that they ran or that a model produced the results; keys do not establish a person's identity or independence, and claimed_at is self-asserted.";
  const BODY = ['format', 'subject', 'verifier', 'inputs', 'checks', 'outcome', 'not_checked', 'claimed_at', 'claim_limit', 'signer'];
  const INPUT = ['trusted', 'party_keys', 'verifier_party', 'require_registry', 'require_joint', 'log_key', 'log_witnesses', 'require_log', 'complete', 'key_source'];
  const te = new TextEncoder(), td = new TextDecoder('utf-8', {fatal: true});
  function fail(s) { throw new Error(s); }
  function keys(o, expected) {
    if (!o || typeof o !== 'object' || Array.isArray(o) || Object.keys(o).length !== expected.length || !expected.every(k => Object.prototype.hasOwnProperty.call(o, k))) fail('Unexpected or missing fields');
  }
  function str(s, max = 4096, empty = true) {
    if (typeof s !== 'string' || s.length > max || (!empty && !s)) fail('Invalid string');
    for (let j = 0; j < s.length; j++) {
      const c = s.charCodeAt(j);
      if (c >= 0xd800 && c <= 0xdbff) {
        const n = s.charCodeAt(++j);
        if (!(n >= 0xdc00 && n <= 0xdfff)) fail('Unpaired surrogate');
      } else if (c >= 0xdc00 && c <= 0xdfff) fail('Unpaired surrogate');
    }
  }
  function hash(h, nullable = false) { if (!(nullable && h === null) && !(typeof h === 'string' && h.length === 64 && /^[0-9a-f]{64}$/.test(h))) fail('Invalid hash or key'); }
  function outcome(checks, omitted, implementation) {
    if (checks.some(c => c.state === 'fail')) return 'fail';
    if (!checks.some(c => c.state === 'pass') || checks.some(c => c.name === 'audit incomplete')) return 'incomplete';
    return implementation === 'browser' || checks.some(c => c.state === 'skip') || omitted.length ? 'narrow-pass' : 'pass';
  }
  function validate(r) {
    if (!r || typeof r !== 'object') fail('Receipt must be an object');
    const signed = r.signer !== null;
    keys(r, [...BODY, 'receipt_id', ...(signed ? ['signature'] : [])]);
    if (r.format !== FORMAT || r.claim_limit !== CLAIM_LIMIT) fail('Unknown format or claim limit');
    keys(r.subject, ['manifest_sha256', 'round_id', 'domain', 'certificate_path', 'certificate_statement_sha256']);
    hash(r.subject.manifest_sha256, true); hash(r.subject.certificate_statement_sha256, true);
    for (const k of ['round_id', 'domain', 'certificate_path']) str(r.subject[k], 512);
    keys(r.verifier, ['name', 'version', 'implementation', 'source_hashes']);
    const v = r.verifier;
    str(v.name, 128, false); str(v.version, 64, false);
    if (!['python', 'browser'].includes(v.implementation)) fail('Unknown implementation');
    if (!v.source_hashes || typeof v.source_hashes !== 'object' || Array.isArray(v.source_hashes) || Object.keys(v.source_hashes).length < 1 || Object.keys(v.source_hashes).length > 16) fail('Invalid source hashes');
    for (const [name, h] of Object.entries(v.source_hashes)) { str(name, 128, false); hash(h); }
    const i = r.inputs; keys(i, INPUT);
    for (const k of ['trusted', 'party_keys', 'log_witnesses']) {
      if (!Array.isArray(i[k]) || i[k].length > 64) fail('Invalid key list');
      i[k].forEach(h => hash(h));
      if (V.canon(i[k]) !== V.canon([...new Set(i[k])].sort())) fail('Keys must be sorted and unique');
    }
    str(i.verifier_party, 128); hash(i.log_key, true);
    for (const k of ['require_registry', 'require_joint', 'require_log', 'complete']) if (typeof i[k] !== 'boolean') fail('Invalid boolean option');
    if (!['you', 'site', 'link', 'none'].includes(i.key_source)) fail('Invalid key source');
    if (!Array.isArray(r.checks) || r.checks.length < 1 || r.checks.length > 512) fail('Invalid checks');
    for (const c of r.checks) {
      keys(c, ['name', 'state', 'detail']); str(c.name, 1024, false); str(c.detail);
      if (!['pass', 'fail', 'info', 'skip'].includes(c.state)) fail('Invalid check state');
    }
    if (!Array.isArray(r.not_checked) || r.not_checked.length > 512) fail('Invalid not_checked');
    r.not_checked.forEach(s => str(s));
    if (r.outcome !== outcome(r.checks, r.not_checked, v.implementation)) fail('Outcome does not follow from checks');
    if (['pass', 'narrow-pass'].includes(r.outcome) && r.subject.manifest_sha256 === null) fail('Successful receipt needs a manifest');
    str(r.claimed_at, 20);
    if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(r.claimed_at) || r.claimed_at.startsWith('0000') || !Number.isFinite(Date.parse(r.claimed_at)) || new Date(r.claimed_at).toISOString() !== r.claimed_at.slice(0, -1) + '.000Z') fail('Invalid claimed_at');
    hash(r.receipt_id); hash(r.signer, true);
    if (signed) {
      keys(r.signature, ['public_key', 'value']);
      if (r.signature.public_key !== r.signer || typeof r.signature.value !== 'string' || r.signature.value.length !== 128 || !/^[0-9a-f]{128}$/.test(r.signature.value)) fail('Invalid signature envelope');
    }
    if (V.canon(r).length > LIMIT) fail('Canonical receipt exceeds 128 KiB');
    return Object.fromEntries(BODY.map(k => [k, r[k]]));
  }
  async function verify(r) {
    const body = validate(r), raw = V.canon(body);
    if (await V.sha256hex(raw) !== r.receipt_id) fail('receipt_id mismatch');
    if (r.signer !== null && !await V.ed25519Verify(V.hexToBytes(r.signer), te.encode(raw), V.hexToBytes(r.signature.value))) fail('Signature does not verify');
    return body;
  }
  function parse(raw) {
    if (typeof raw !== 'string') raw = td.decode(raw);
    if (te.encode(raw).length > LIMIT) fail('Receipt exceeds 128 KiB');
    return V.parseJSON(raw);
  }
  function inputs(o = {}) {
    return {trusted: [...new Set(o.pinned || [])].sort(), party_keys: [...new Set(o.partyPins || [])].sort(), verifier_party: o.verifierParty || '',
      require_registry: false, require_joint: false, log_key: null, log_witnesses: [], require_log: false, complete: o.complete !== false, key_source: o.keySource || 'you'};
  }
  async function subject(files) {
    const s = {manifest_sha256: null, round_id: '', domain: '', certificate_path: '', certificate_statement_sha256: null};
    if (files['BUNDLE.json']) s.manifest_sha256 = await V.sha256hex(files['BUNDLE.json']);
    try {
      const man = V.parseJSON(td.decode(files['BUNDLE.json']));
      if (typeof man.round === 'string') s.round_id = man.round;
      const path = Object.keys(files).filter(p => /^certificates\/[^/]+$/.test(p)).sort((a, b) => { const x = Array.from(a), y = Array.from(b); for (let j = 0; j < Math.min(x.length, y.length); j++) { const d = x[j].codePointAt(0) - y[j].codePointAt(0); if (d) return d; } return x.length - y.length; })[0];
      if (path) {
        const doc = V.parseJSON(td.decode(files[path]));
        const st = doc && doc.signature !== undefined ? doc.statement : doc;
        s.certificate_path = path;
        s.certificate_statement_sha256 = await V.sha256hex(V.canon(st));
        s.domain = st && st.round && typeof st.round.domain === 'string' ? st.round.domain : '';
      }
    } catch (_) { /* malformed bundles still get failure receipts */ }
    return s;
  }
  async function sources() {
    const out = {};
    for (const name of ['guldo_verify.js', 'verification_receipt.js']) {
      const r = await fetch(new URL('assets/' + name, location.href), {cache: 'no-cache'});
      if (!r.ok) fail('Cannot fingerprint verifier source');
      out[name] = await V.sha256hex(new Uint8Array(await r.arrayBuffer()));
    }
    return out;
  }
  async function make(files, result, opts, sourceHashes, claimedAt) {
    const checks = result.checks.map(c => ({name: c.title, state: c.status, detail: c.detail || ''}));
    const omitted = (result.notCheckedHere || []).map(c => c.join(': '));
    for (const c of checks) if (c.state === 'skip') omitted.push(c.name + ': ' + c.detail);
    if (!checks.length) checks.push({name: 'audit incomplete', state: 'skip', detail: 'No checks returned'});
    const body = {format: FORMAT, subject: await subject(files), verifier: {name: 'guldo-browser-audit', version: VERSION, implementation: 'browser', source_hashes: sourceHashes},
      inputs: inputs(opts), checks, outcome: outcome(checks, omitted, 'browser'), not_checked: omitted,
      claimed_at: claimedAt || new Date().toISOString().slice(0, 19) + 'Z', claim_limit: CLAIM_LIMIT, signer: null};
    const r = {...body, receipt_id: await V.sha256hex(V.canon(body))};
    await verify(r); return r;
  }
  async function transform(bytes, mode) {
    const stream = new Blob([bytes]).stream().pipeThrough(mode === 'compress' ? new CompressionStream('deflate') : new DecompressionStream('deflate'));
    const reader = stream.getReader(), chunks = []; let total = 0;
    try {
      for (;;) {
        const {done, value} = await reader.read(); if (done) break;
        total += value.length; if (total > LIMIT) fail('Compressed receipt exceeds size cap'); chunks.push(value);
      }
    } catch (e) { await reader.cancel(); throw e; }
    const out = new Uint8Array(total); let n = 0;
    for (const c of chunks) {out.set(c, n); n += c.length;} return out;
  }
  async function link(r, base) {
    await verify(r);
    const url = new URL(base || 'https://guldo.org/receipt.html');
    if (!['http:', 'https:'].includes(url.protocol) || url.search || url.hash || url.username) fail('Invalid base URL');
    const packed = await transform(te.encode(V.canon(r)), 'compress');
    let bin = ''; for (const b of packed) bin += String.fromCharCode(b);
    return url.href + '#r1=' + btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }
  async function fromLink(url) {
    const token = url.split('#r1=').pop();
    if (token.length > LIMIT * 2 || !/^[A-Za-z0-9_-]+$/.test(token)) fail('Invalid receipt link');
    const bin = atob(token.replace(/-/g, '+').replace(/_/g, '/'));
    const raw = await transform(Uint8Array.from(bin, c => c.charCodeAt(0)), 'decompress');
    const r = parse(raw); await verify(r); return r;
  }
  async function reproduce(r, files, sourceHashes) {
    await verify(r);
    if (V.canon(await subject(files)) !== V.canon(r.subject)) return ['differs', 'Bundle subject does not match'];
    if (r.verifier.implementation !== 'browser' || r.verifier.name !== 'guldo-browser-audit' || r.verifier.version !== VERSION) return ['cannot reproduce', 'Use Python: guldo agent-receipt verify RECEIPT.json --bundle BUNDLE'];
    if (V.canon(sourceHashes) !== V.canon(r.verifier.source_hashes)) return ['cannot reproduce', 'Verifier source hashes differ'];
    const i = r.inputs;
    if (i.require_registry || i.require_joint || i.require_log || i.log_key || i.log_witnesses.length) return ['cannot reproduce', 'Options unsupported by browser profile'];
    const opts = {pinned: i.trusted, partyPins: i.party_keys, verifierParty: i.verifier_party || undefined, complete: i.complete, keySource: i.key_source};
    const other = await make(files, await V.verifyBundle(files, opts), opts, sourceHashes);
    if (other.outcome === 'incomplete') return ['cannot reproduce', 'Audit could not finish'];
    const same = ['subject', 'checks', 'outcome', 'not_checked'].every(k => V.canon(other[k]) === V.canon(r[k]));
    return same ? ['reproduced', 'Same subject, checks, coverage and outcome; trust keys came from this receipt.'] : ['differs', 'Checks, coverage or outcome differ'];
  }
  function badge(r) {
    validate(r);
    const scope = r.outcome === 'pass' ? 'full' : 'narrow';
    const label = 'Guldo ' + scope + ' / ' + r.outcome;
    const color = r.outcome === 'fail' ? '#b3261e' : r.outcome !== 'pass' ? '#785b00' : '#17633b';
    return '<svg xmlns="http://www.w3.org/2000/svg" width="620" height="58" role="img" aria-label="' + label + '"><rect width="620" height="58" rx="6" fill="' + color + '"/><g fill="white" font-family="monospace"><text x="12" y="23" font-size="15">' + label + '</text><text x="12" y="45" font-size="9">' + r.receipt_id + '</text></g></svg>';
  }
  function download(name, data, type) {
    const url = URL.createObjectURL(new Blob([data], {type})), a = document.createElement('a'); a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  async function actions(parent, r) {
    const base = new URL('receipt.html', location.href).href;
    const status = document.createElement('p'); status.setAttribute('role', 'status');
    for (const [label, action] of [
      ['Download receipt', () => download(r.receipt_id + '.json', V.canon(r) + '\n', 'application/json')],
      ['Copy link', async () => navigator.clipboard.writeText(await link(r, base))],
      ['Copy badge', async () => { const target = await link(r, base); await navigator.clipboard.writeText('<a href="' + target.replace(/&/g, '&amp;').replace(/"/g, '&quot;') + '">' + badge(r) + '</a>'); }],
      ['Download badge', () => download(r.receipt_id + '.svg', badge(r), 'image/svg+xml')]
    ]) {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'vbtn alt'; b.textContent = label;
      b.addEventListener('click', async () => { try {await action(); status.textContent = label.startsWith('Copy') ? 'Copied.' : 'Downloaded.';} catch (e) {status.textContent = e.message + '. Download the receipt if clipboard or compressed links are unavailable.';} }); parent.append(b, document.createTextNode(' '));
    }
    parent.append(status);
  }
  return {FORMAT, VERSION, LIMIT, CLAIM_LIMIT, validate, verify, parse, outcome, inputs, subject, sources, make, link, fromLink, reproduce, badge, actions};
});
