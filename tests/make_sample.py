"""Writes docs/data/*.json from the made-up test world (no internet needed), so the app can be checked offline."""
import sys, os, json, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); HANDOFF = '/home/claude/work/handoff'
sys.path.insert(0, os.path.join(ROOT, 'engine')); sys.path.insert(0, HANDOFF)
import league as L, run as R
as_of = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.date(2026, 11, 6)
src = open(os.path.join(HANDOFF, 'check.py')).read().split('wb = xlsxwriter')[0]
sys.argv = ['x', '4', '2026-12-07']; g = {'__file__': os.path.join(HANDOFF, 'check.py')}; cwd = os.getcwd(); os.chdir(HANDOFF); exec(src, g); os.chdir(cwd)
P, feed, D, link = g['P'], g['feed'], g['D'], g['link']
names = {'Ash': 'Ameer', 'Beth': 'Jos', 'Cal': 'Asfan', 'Dev': 'Dev', 'Ellie': 'Ellie', 'Fay': 'Fay'}
picks = [(3 * q + 1 + i, names[n], t, w) for i in range(3) for n, qs in P.items() for q, h in enumerate(qs) for t, w in h.items()]
nice = {'NVDA': 'NVIDIA', 'SHEL.L': 'Shell', 'GSK.L': 'GSK', 'KO': 'Coca-Cola', 'MC.PA': 'LVMH', 'RR.L': 'Rolls-Royce', 'AAPL': 'Apple', 'VWRL.L': 'Vanguard FTSE All-World', 'MEME': 'GameStonk'}
prices, info = {}, {}
for t in {t for (_, _, t, _) in picks if t != 'CASH'}:
    s = L.yahoo(t); prices[s] = (D, list(map(float, feed[link[t]]))); info[s] = {'name': nice.get(s, s), 'type': 'ETF' if s == 'VWRL.L' else 'EQUITY'}
prices['SPY'] = (D, list(map(float, feed['ARCX:SPY']))); prices['VT'] = (D, list(map(float, feed['ARCX:VT'])))
S = json.load(open(os.path.join(ROOT, 'leagues', 'test-2026', 'settings.json'))); S['players'] = list(names.values()); S['title'] = 'Sample league'
out = L.compute(S, picks, prices, info, as_of, today=as_of + dt.timedelta(1))
out.update(league='sample', title='Sample league (made-up prices)', generated='2026-11-06T22:41Z', missing=[], settings={k: S[k] for k in ('pot', 'max_weight', 'min_weight', 'min_picks', 'max_picks', 'swaps', 'savings_rate')})
os.makedirs(os.path.join(ROOT, 'docs', 'data'), exist_ok=True)
json.dump(R.clean(out), open(os.path.join(ROOT, 'docs', 'data', 'sample.json'), 'w'), separators=(',', ':'), allow_nan=False)
S2 = json.load(open(os.path.join(ROOT, 'leagues', '2027', 'settings.json')))
out2 = L.compute(S2, [], {'SPY': (D[-30:], list(map(float, feed['ARCX:SPY'][-30:]))), 'VT': (D[-30:], list(map(float, feed['ARCX:VT'][-30:])))}, {}, dt.date(2026, 12, 9), today=dt.date(2026, 12, 10))
out2.update(league='2027', title=S2['title'], generated='2026-12-09T22:41Z', missing=[], settings={k: S2[k] for k in ('pot', 'max_weight', 'min_weight', 'min_picks', 'max_picks', 'swaps', 'savings_rate')})
json.dump(R.clean(out2), open(os.path.join(ROOT, 'docs', 'data', '2027.json'), 'w'), separators=(',', ':'), allow_nan=False)
json.dump([dict(league='2027', title=S2['title'], season=2027, primary=True), dict(league='sample', title='Sample league (made-up prices)', season=2026)], open(os.path.join(ROOT, 'docs', 'data', 'index.json'), 'w'), indent=1)
print('sample as of', out['as_of'], 'Q', out['quarter'], len(json.dumps(R.clean(out))) // 1024, 'KB;', '2027 started:', out2['started'], out2['as_of'])
