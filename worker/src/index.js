// Stock league pick entry.
// Players lock in next month's team from their phones with a PIN. Picks stay hidden (here, in KV) until the
// deadline, then get written into leagues/<league>/picks.csv on GitHub, which makes the nightly job rescore.
//
// KV keys:  pin:<league>:<player>          {salt, hash, set}
//           fail:<league>:<player>         wrong-PIN count, expires after 15 minutes
//           sealed:<league>:<n>:<player>   {rows:[{ticker, weight}], saved}   weight: number (percent) or "keep"
//           done:<league>:<n>              {at, players}  written to GitHub
//           health                         last GitHub error, cleared on success

const JSON_HEADERS = { 'content-type': 'application/json; charset=utf-8', 'access-control-allow-origin': '*',
  'access-control-allow-methods': 'GET, POST, OPTIONS', 'access-control-allow-headers': 'content-type' };
const reply = (body, status = 200, extra = {}) => new Response(JSON.stringify(body), { status, headers: { ...JSON_HEADERS, ...extra } });
const fail = (status, error) => reply({ ok: false, error }, status);
const GRACE = 5 * 60 * 1000;          // commit 5 minutes after the deadline, once every last-second save has landed
let entriesCache = null, entriesAt = 0, lastLazy = 0;

export default {
  async fetch(req, env, ctx) {
    if (req.method === 'OPTIONS') return new Response(null, { headers: JSON_HEADERS });
    const url = new URL(req.url), now = clock(env, req);
    try {
      if (now - lastLazy > 5 * 60 * 1000) { lastLazy = now; ctx.waitUntil(commitDue(env, now).catch(e => note(env, 'commit', e))); }
      const p = url.pathname.replace(/\/+$/, '');
      if (p === '' || p === '/') return new Response('Stock league picks server. The app talks to /api/…', { headers: { 'access-control-allow-origin': '*' } });
      if (p === '/api/status' && req.method === 'GET') return await status(env, url, now);
      if (p === '/api/search' && req.method === 'GET') return await search(env, url, ctx);
      if (req.method !== 'POST') return fail(404, 'Not found');
      let body; try { body = await req.json(); } catch { return fail(400, 'Bad request'); }
      if (p === '/api/me') return await me(env, body, now);
      if (p === '/api/submit') return await submit(env, body, now);
      if (p === '/api/clear') return await clear(env, body, now);
      return fail(404, 'Not found');
    } catch (e) {
      console.log('error', e && e.stack || e);
      return fail(e.status || 500, e.userMessage || 'Something went wrong on the server. Try again in a minute.');
    }
  },
  async scheduled(event, env, ctx) {
    const now = env.TEST_MODE === '1' && await env.PICKS.get('test:now') ? Date.parse(await env.PICKS.get('test:now')) : Date.now();
    ctx.waitUntil(commitDue(env, now).catch(e => note(env, 'commit', e)));
  },
};

function clock(env, req) {
  if (env.TEST_MODE === '1' && req.headers.get('x-now')) return Date.parse(req.headers.get('x-now'));
  if (env.TEST_MODE === '1' && env.FAKE_NOW) return Date.parse(env.FAKE_NOW);
  return Date.now();
}

// ---------- league settings, published by the nightly job ----------
async function entries(env, fresh = false) {
  if (!fresh && entriesCache && Date.now() - entriesAt < 60 * 1000) return entriesCache;
  let r = await gh(env, `contents/docs/data/entries.json?ref=${env.BRANCH}`, { headers: { accept: 'application/vnd.github.raw+json' } });
  if (r.status === 401 || r.status === 403) {   // bad token: still serve the app from the public copy, but say so
    const t = env.GITHUB_TOKEN || '', names = JSON.stringify(Object.keys(env).filter(k => /tok|git/i.test(k)));
    const shape = env.GITHUB_TOKEN === undefined ? `no GITHUB_TOKEN found; names I can see: ${names}` : !t ? 'GITHUB_TOKEN is there but empty' :   // never shows the key itself
      `key found: ${t.length} characters, ${t.startsWith('github_pat_') ? 'starts github_pat_' : t.startsWith('ghp_') ? 'classic ghp_ key' : 'unexpected start'}${/\s/.test(t) ? ', contains a space or line break' : ''}`;
    await note(env, 'token', `GitHub said ${r.status}; ${shape}`);
    r = await fetch(`${env.GITHUB_API}/repos/${env.REPO}/contents/docs/data/entries.json?ref=${env.BRANCH}`, { headers: { accept: 'application/vnd.github.raw+json', 'user-agent': 'stock-league' } });
  }
  else if (r.ok) {   // the token works: clear any old warning about it
    const h = await env.PICKS.get('health', 'json');
    if (h && h.what === 'token') await env.PICKS.delete('health');
  }
  if (!r.ok) throw Object.assign(new Error('entries ' + r.status), { userMessage: 'Couldn\'t read the league settings. Try again in a minute.' });
  entriesCache = await r.json(); entriesAt = Date.now(); return entriesCache;
}
async function league(env, name) {
  const L = (await entries(env))[name];
  if (!L) throw Object.assign(new Error('no league'), { status: 404, userMessage: 'This league doesn\'t take picks from the app.' });
  return L;
}
const openPeriod = (L, now) => L.schedule.find(s => Date.parse(s.deadline) > now) || null;

// ---------- PINs ----------
async function sha(text) {
  const b = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join('');
}
async function auth(env, L, lg, player, pin, create = false) {
  if (!L.players.includes(player)) return { error: 'That name isn\'t in this league.' };
  const pl = L.pin_from || lg;   // leagues can share one PIN per player
  if (!/^\d{4,8}$/.test(String(pin || ''))) return { error: 'Your PIN is 4 to 8 digits.' };
  const fk = `fail:${pl}:${player}`, fails = +(await env.PICKS.get(fk) || 0);
  if (fails >= 8) return { error: 'Too many wrong PINs. Wait 15 minutes and try again.', status: 429 };
  const rec = await env.PICKS.get(`pin:${pl}:${player}`, 'json');
  if (!rec) {
    if (!create) return { error: 'Set your PIN first.' };
    const salt = [...crypto.getRandomValues(new Uint8Array(16))].map(x => x.toString(16).padStart(2, '0')).join('');
    await env.PICKS.put(`pin:${pl}:${player}`, JSON.stringify({ salt, hash: await sha(`${salt}|${pl}|${player}|${pin}`), set: new Date().toISOString() }));
    return { ok: true, created: true };
  }
  if (await sha(`${rec.salt}|${pl}|${player}|${pin}`) !== rec.hash) {
    await env.PICKS.put(fk, String(fails + 1), { expirationTtl: 900 });
    return fails + 1 >= 8 ? { error: 'Too many wrong PINs. Wait 15 minutes and try again.', status: 429 } : { error: 'Wrong PIN.', status: 401 };
  }
  if (fails) await env.PICKS.delete(fk);
  return { ok: true, created: false };
}

// ---------- endpoints ----------
async function status(env, url, now) {
  const lg = url.searchParams.get('league'), L = await league(env, lg), open = openPeriod(L, now);
  let submitted = [];
  if (open) submitted = (await env.PICKS.list({ prefix: `sealed:${lg}:${open.n}:` })).keys.map(k => k.name.split(':').slice(3).join(':'));
  const pins = (await env.PICKS.list({ prefix: `pin:${L.pin_from || lg}:` })).keys.map(k => k.name.split(':').slice(2).join(':'));
  return reply({ ok: true, now: new Date(now).toISOString(), open, submitted, sealed: L.sealed !== false, has_pin: pins, health: await env.PICKS.get('health', 'json'), can_save: await env.PICKS.get('writecheck') },
               200, { 'cache-control': 'no-store' });
}

async function me(env, b, now) {
  const L = await league(env, b.league), a = await auth(env, L, b.league, b.player, b.pin, true);
  if (!a.ok) return fail(a.status || 400, a.error);
  const open = openPeriod(L, now);
  const mine = open ? await env.PICKS.get(`sealed:${b.league}:${open.n}:${b.player}`, 'json') : null;
  return reply({ ok: true, created: a.created, open, mine });
}

async function submit(env, b, now) {
  const L = await league(env, b.league), a = await auth(env, L, b.league, b.player, b.pin);
  if (!a.ok) return fail(a.status || 400, a.error);
  const open = openPeriod(L, now);
  if (!open) return fail(400, 'The season\'s last deadline has passed.');
  if (+b.n !== open.n) return fail(409, `The ${L.schedule[b.n - 1]?.label || ''} deadline has passed. Reload to pick for ${open.label}.`);
  const v = validate(L, b.rows);
  if (v.error) return fail(400, v.error);
  const rec = { rows: v.rows, saved: new Date(now).toISOString() };
  await env.PICKS.put(`sealed:${b.league}:${open.n}:${b.player}`, JSON.stringify(rec));
  const warning = await publishNow(env, L, b.league, open, b.player, v.rows);
  return reply({ ok: true, open, mine: rec, ...(warning ? { warning } : {}) });
}

// Leagues with "sealed": false show picks straight away: write them to GitHub now, not at the deadline.
// If that fails, the copy kept here still gets written at the deadline.
async function publishNow(env, L, lg, open, player, rows) {
  if (L.sealed !== false) return null;
  try { await writePicks(env, lg, open, [{ player, rows }]); return null; }
  catch (e) { await note(env, 'commit', e); return 'Saved, but it couldn\'t reach the league yet. It will be added at the deadline.'; }
}

async function clear(env, b, now) {
  const L = await league(env, b.league), a = await auth(env, L, b.league, b.player, b.pin);
  if (!a.ok) return fail(a.status || 400, a.error);
  const open = openPeriod(L, now);
  if (!open || +b.n !== open.n) return fail(409, 'That deadline has passed.');
  await env.PICKS.delete(`sealed:${b.league}:${open.n}:${b.player}`);
  const warning = await publishNow(env, L, b.league, open, b.player, []);
  return reply({ ok: true, open, mine: null, ...(warning ? { warning } : {}) });
}

// The app checks every rule against live prices; this only stops junk getting into the picks file.
// The nightly referee still flags anything that breaks the rules.
function validate(L, rows) {
  if (!Array.isArray(rows) || !rows.length || rows.length > 12) return { error: 'Add between 1 and 12 holdings.' };
  const out = [], seen = new Set();
  for (const r of rows) {
    const t = String(r.ticker || '').trim().toUpperCase();
    if (!/^[A-Z0-9^][A-Z0-9.\-=:^&]{0,24}$/.test(t)) return { error: `"${t || '(blank)'}" isn't a ticker the league understands.` };
    if (seen.has(t)) return { error: `${t} is in there twice.` };
    seen.add(t);
    let w = r.weight;
    if (w !== 'keep') {
      w = Math.round(Number(w) * 100) / 100;
      if (!Number.isFinite(w) || w === 0 || Math.abs(w) > 100) return { error: `Check the weight for ${t}.` };
      if (t === 'CASH' && w < 0) return { error: 'Cash can\'t be short.' };
    }
    out.push({ ticker: t, weight: w, ...(r.name ? { name: String(r.name).slice(0, 60) } : {}) });
  }
  const picks = out.filter(r => r.ticker !== 'CASH').length;
  if (picks < L.rules.min_picks || picks > L.rules.max_picks) return { error: `Pick ${L.rules.min_picks} to ${L.rules.max_picks} holdings, not counting cash.` };
  if (!out.some(r => r.weight === 'keep')) {
    const tot = out.reduce((s, r) => s + Math.abs(r.weight), 0);
    if (Math.abs(tot - 100) > 0.05) return { error: `Your weights add up to ${tot.toFixed(1)}%, not 100%.` };
  }
  return { rows: out };
}

// ---------- ticker search, via Yahoo ----------
const SUFFIX = /[\s,.]+(inc|incorporated|corporation|corp|company|co|ltd|limited|plc|p\.l\.c|s\.?a|se|n\.?v|ag|nv|holdings?|group|& co|&|class [a-c]|ordinary shares?)\.?$/i;
function tidy(name, sym) {
  if (!name) return sym.split('.')[0];
  let n = name.trim().replace(/\s+(Ord|Ordinary)\b.*$/, '').replace(/^The\s+/, '').replace(/\s*\(The\)\s*$/, '');
  for (let i = 0; i < 4; i++) n = n.replace(SUFFIX, '').trim();
  if (n === n.toUpperCase() && n.length > 4) n = n.toLowerCase().replace(/\b\w/g, c => c.toUpperCase());
  return n || sym.split('.')[0];
}
const suffixOf = s => s.endsWith('=F') ? '=F' : (s.lastIndexOf('.') > 0 ? s.slice(s.lastIndexOf('.')) : '');

async function search(env, url, ctx) {
  const q = (url.searchParams.get('q') || '').trim().slice(0, 40), lg = url.searchParams.get('league');
  if (q.length < 1) return reply({ ok: true, results: [] });
  const L = await league(env, lg), cache = caches.default;
  const key = new Request(`https://cache.stock-league/search?q=${encodeURIComponent(q.toLowerCase())}&l=${encodeURIComponent(lg)}`);
  const hit = await cache.match(key);
  if (hit) return new Response(hit.body, { headers: { ...JSON_HEADERS, 'x-cache': 'hit' } });
  let quotes = [];
  try {
    const r = await fetch(`${env.YAHOO}/v1/finance/search?q=${encodeURIComponent(q)}&quotesCount=12&newsCount=0&listsCount=0&enableFuzzyQuery=false`,
      { headers: { 'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36', accept: 'application/json' } });
    if (!r.ok) throw new Error('yahoo ' + r.status);
    quotes = (await r.json()).quotes || [];
  } catch (e) {
    console.log('search failed', String(e));
    return reply({ ok: false, error: 'Search isn\'t working right now. Type the ticker instead, like SHEL.L or NVDA.' }, 502);
  }
  const commodity = Object.fromEntries(Object.entries(L.commodities).map(([k, v]) => [v, k]));
  const banned = new Set(L.banned.map(s => s.toUpperCase())), allowed = new Set(L.exchange_suffixes);
  const results = quotes.filter(x => x.symbol).map(x => {
    const sym = String(x.symbol).toUpperCase(), type = x.quoteType || '', exch = x.exchDisp || x.exchange || '';
    let ticker = sym, why = '';
    if (commodity[sym]) ticker = commodity[sym];
    else if (type === 'FUTURE') why = 'Only the league\'s commodities';
    else if (type === 'ETF') why = 'ETF';
    else if (type === 'MUTUALFUND') why = 'Fund';
    else if (type === 'INDEX') why = 'Index';
    else if (type === 'CRYPTOCURRENCY') why = 'Crypto';
    else if (type === 'CURRENCY') why = 'Currency';
    else if (type !== 'EQUITY') why = type ? type.toLowerCase() : 'Not a share';
    else if (!allowed.has(suffixOf(sym))) why = `${exch || 'This exchange'} isn't in the league`;
    else if (banned.has(sym) || banned.has(sym.split('.')[0])) why = 'Banned in this league';
    const name = commodity[sym] ? commodity[sym][0] + commodity[sym].slice(1).toLowerCase() : tidy(x.longname || x.shortname, sym);
    return { ticker, symbol: sym, name, exch, type, ok: !why, why };
  });
  results.sort((a, b) => (b.ok - a.ok));
  const body = JSON.stringify({ ok: true, results });
  ctx.waitUntil(cache.put(key, new Response(body, { headers: { 'content-type': 'application/json', 'cache-control': 'max-age=3600' } })));
  return new Response(body, { headers: JSON_HEADERS });
}

// ---------- writing picks to GitHub after each deadline ----------
function gh(env, path, init = {}) {
  return fetch(`${env.GITHUB_API}/repos/${env.REPO}/${path}`, { ...init, headers: {
    authorization: `Bearer ${env.GITHUB_TOKEN}`, 'user-agent': 'stock-league-worker', 'x-github-api-version': '2022-11-28',
    accept: 'application/vnd.github+json', ...(init.headers || {}) } });
}
const b64 = text => { let s = ''; for (const c of new TextEncoder().encode(text)) s += String.fromCharCode(c); return btoa(s); };
const unb64 = b => new TextDecoder().decode(Uint8Array.from(atob(b.replace(/\n/g, '')), c => c.charCodeAt(0)));

async function note(env, what, e) {
  console.log('problem', what, String(e && e.message || e));
  await env.PICKS.put('health', JSON.stringify({ what, error: String(e && e.message || e).slice(0, 200), at: new Date().toISOString() }));
}

// Once, after setup: prove the key can write, long before the first deadline needs it.
async function writeCheck(env, now) {
  if (await env.PICKS.get('writecheck')) {   // passed: drop any warning left over from a failed try
    const h = await env.PICKS.get('health', 'json');
    if (h && String(h.error).startsWith('test save')) await env.PICKS.delete('health');
    return;
  }
  const path = 'leagues/picks-server-check.txt', got = await gh(env, `contents/${path}?ref=${env.BRANCH}`);
  const sha = got.ok ? (await got.json()).sha : undefined;
  const put = await gh(env, `contents/${path}`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({
    message: 'Picks server can write to the league', branch: env.BRANCH, ...(sha ? { sha } : {}),
    content: b64(`The picks server wrote this on ${new Date(now).toISOString()} to check its GitHub key can save picks.\n`),
    committer: { name: 'league-bot', email: 'league-bot@users.noreply.github.com' } }) });
  if (!put.ok) throw new Error(`test save: GitHub said ${put.status}. The key needs Contents: Read and write on stock-league.`);
  await env.PICKS.put('writecheck', new Date(now).toISOString());
  await env.PICKS.delete('health');
}

async function commitDue(env, now) {
  await writeCheck(env, now);
  const all = await entries(env, true);
  for (const [lg, L] of Object.entries(all)) {
    const open = openPeriod(L, now);   // unsealed league: publish picks locked in before it was unsealed
    if (L.sealed === false && open && !(await env.PICKS.get(`pubsync:${lg}:${open.n}`))) {
      const sealed = [];
      for (const k of (await env.PICKS.list({ prefix: `sealed:${lg}:${open.n}:` })).keys) {
        const rec = await env.PICKS.get(k.name, 'json');
        if (rec) sealed.push({ player: k.name.split(':').slice(3).join(':'), rows: rec.rows });
      }
      if (sealed.length) await writePicks(env, lg, open, sealed);
      await env.PICKS.put(`pubsync:${lg}:${open.n}`, new Date(now).toISOString());
    }
    for (const s of L.schedule) {
      if (Date.parse(s.deadline) + GRACE > now) break;                 // not due yet (the schedule is in order)
      const done = await env.PICKS.get(`done:${lg}:${s.n}`, 'json');   // written for this deadline? (it can be moved later)
      if (done && (done.deadline ? done.deadline === s.deadline : Date.parse(done.at) >= Date.parse(s.deadline))) continue;
      const keys = (await env.PICKS.list({ prefix: `sealed:${lg}:${s.n}:` })).keys;
      const sealed = [];
      for (const k of keys) {
        const rec = await env.PICKS.get(k.name, 'json');
        if (rec) sealed.push({ player: k.name.split(':').slice(3).join(':'), rows: rec.rows });
      }
      if (sealed.length) await writePicks(env, lg, s, sealed);
      await env.PICKS.put(`done:${lg}:${s.n}`, JSON.stringify({ at: new Date(now).toISOString(), deadline: s.deadline, players: sealed.map(x => x.player) }));
    }
  }
}

async function writePicks(env, lg, s, sealed) {
  const path = `leagues/${lg}/picks.csv`;
  for (let attempt = 0; attempt < 3; attempt++) {
    const r = await gh(env, `contents/${path}?ref=${env.BRANCH}`);
    if (!r.ok) throw new Error(`reading ${path}: GitHub said ${r.status}`);
    const file = await r.json(), who = new Set(sealed.map(x => x.player));
    const lines = unb64(file.content).replace(/\r/g, '').split('\n');
    while (lines.length && lines[lines.length - 1] === '') lines.pop();
    const kept = lines.filter(line => {
      const f = line.split(',');
      if (line.trim().startsWith('#') || f.length < 4 || !/^\s*\d+\s*$/.test(f[0])) return true;
      return !(+f[0] === s.n && who.has(f[1].trim()));                // their old rows for this month get replaced
    });
    for (const x of sealed) for (const row of x.rows)
      kept.push(`${s.n},${x.player},${row.ticker},${row.weight === 'keep' ? 'keep' : row.weight + '%'}`);
    const put = await gh(env, `contents/${path}`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({
      message: sealed.every(x => !x.rows.length) ? `${sealed.map(x => x.player).join(', ')} cancelled ${s.label} picks` : `${s.label} picks from ${sealed.map(x => x.player).join(', ')}`, content: b64(kept.join('\n') + '\n'), sha: file.sha, branch: env.BRANCH,
      committer: { name: 'league-bot', email: 'league-bot@users.noreply.github.com' } }) });
    if (put.ok) { await env.PICKS.delete('health'); return; }
    if (put.status !== 409 && put.status !== 422) throw new Error(`saving ${path}: GitHub said ${put.status}`);
  }
  throw new Error(`saving ${path}: kept clashing with other changes`);
}
