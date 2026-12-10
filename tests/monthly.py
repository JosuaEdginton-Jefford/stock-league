"""Independent check of the monthly version and the 'grown past the cap' rule, with made-up prices."""
import sys, os, bisect, datetime as dt, numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'engine')); import league as L
rng = np.random.default_rng(11)
D = [d for d in (dt.date(2025, 12, 1) + dt.timedelta(i) for i in range(400)) if d.weekday() < 5 and d <= dt.date(2026, 12, 31)]
ix = lambda d: bisect.bisect_right(D, d) - 1
mk = rng.normal(.0004, .009, len(D)); feed = {}
for t in ['AAA', 'BBB', 'CCC', 'DDD', 'EEE', 'SPY', 'VT']: feed[t] = 100 * np.cumprod(1 + (1 if t in ('SPY', 'VT') else rng.uniform(.4, 1.4)) * mk + rng.normal(0, .01, len(D)))
t0 = ix(dt.date(2025, 12, 31)); feed['MOON'] = feed['AAA'].copy(); feed['MOON'][t0 + 1:t0 + 22] *= np.linspace(1.03, 1.7, 21); feed['MOON'][t0 + 22:] *= 1.7   # +70% in January
feed['SINK'] = feed['BBB'].copy(); feed['SINK'][t0 + 1:] *= 0.33                                                                                         # -67% on 2 Jan
j = ix(dt.date(2026, 3, 31)); feed['MEME'] = np.r_[np.full(j + 1, 10.0), np.full(len(D) - j - 1, 10.0)]
k = ix(dt.date(2026, 4, 14)); feed['MEME'][k:] = 28.0; feed['MEME'][k - 3:k] = 18.0                                                                       # April: 10 -> 18 -> 28 overnight
ME = [dt.date(2025, 12, 31)] + [dt.date(2026, m + 1, 1) - dt.timedelta(1) for m in range(1, 12)] + [dt.date(2026, 12, 31)]
px = lambda t, d: 1.0 if t == 'CASH' else feed[t][ix(d)]
mv = lambda t, a, b: px(t, b) / px(t, a) - 1
P = {'Moe': {1: {'MOON': .33, 'BBB': .25, 'CCC': .22, 'DDD': .20}},
     'Sid': {1: {'SINK': .10, 'AAA': .30, 'CCC': .30, 'DDD': .30}},
     'Kat': {1: {'AAA': .30, 'BBB': .30, 'CCC': .20, 'DDD': .20}, 2: {'AAA': .30, 'BBB': .30, 'CCC': .20, 'DDD': .20}, 3: {'AAA': .30, 'BBB': .30, 'CCC': .20, 'DDD': .20},
             4: {'AAA': .30, 'BBB': .20, 'CCC': .20, 'EEE': .20, 'MEME': -.20, 'CASH': .10}}}   # adds 1 sums to 120%? fixed below
P['Kat'][4] = {'AAA': .25, 'BBB': .20, 'CCC': .15, 'EEE': .10, 'MEME': -.20, 'CASH': .10}
def level(h): return 1 + h.get('CASH', 0) / -sum(w for w in h.values() if w < 0)
def called(h, t, q, d):
    a = ME[q - 1]; return next((x for x in D if a < x <= min(d, ME[q]) and px(t, x) / px(t, a) - 1 >= level(h) - 1e-6), None)
def grow(h, q, d):
    tot = 1
    for t, w in h.items():
        c = w < 0 and called(h, t, q, d); tot += w * (mv(t, ME[q - 1], c) if c else (0 if t == 'CASH' else mv(t, ME[q - 1], min(d, ME[q]))))
    return tot
def share(h, q):  # value shares at the end of month q
    vals = {}
    for t, w in h.items():
        if t == 'CASH': v = w
        elif w < 0: v = 0 if called(h, t, q, ME[q]) else -w * (1 - mv(t, ME[q - 1], ME[q]))
        else: v = w * (1 + mv(t, ME[q - 1], ME[q]))
        vals[t] = v
    s = sum(vals.values()); return {t: v / s for t, v in vals.items()}
# Moe keeps MOON at its grown share in Feb (fine), then tops it up in March (not allowed)
g = share(P['Moe'][1], 1)['MOON']; print(f'MOON grew to {g:.1%} of Moe\'s pot by 31 Jan')
rest = 1 - round(g, 3); P['Moe'][2] = {'MOON': round(g, 3), 'BBB': round(rest * .4, 4), 'CCC': round(rest * .3, 4), 'DDD': round(rest - round(rest * .4, 4) - round(rest * .3, 4), 4)}
g2 = share(P['Moe'][2], 2)['MOON']; top = round(g2 + .03, 3); r2 = 1 - top
P['Moe'][3] = {'MOON': top, 'BBB': round(r2 * .4, 4), 'CCC': round(r2 * .3, 4), 'DDD': round(r2 - round(r2 * .4, 4) - round(r2 * .3, 4), 4)}
# Sid leaves SINK at its shrunk share in Feb (fine), then cuts it further in March (not allowed)
s1 = share(P['Sid'][1], 1)['SINK']; print(f'SINK shrank to {s1:.1%} of Sid\'s pot by 31 Jan')
P['Sid'][2] = {'SINK': round(s1, 4), 'AAA': round((1 - round(s1, 4)) / 3, 4), 'CCC': round((1 - round(s1, 4)) / 3, 4)}; P['Sid'][2]['DDD'] = round(1 - sum(P['Sid'][2].values()), 4)
P['Sid'][3] = {'SINK': .02, 'AAA': .33, 'CCC': .33, 'DDD': .32}
expect = {('Moe', 1, 'MOON'): 'OK', ('Moe', 2, 'MOON'): 'OK', ('Moe', 3, 'MOON'): 'Topped up over the cap', ('Sid', 1, 'SINK'): 'OK', ('Sid', 2, 'SINK'): 'OK', ('Sid', 3, 'SINK'): 'Under 5%'}
picks = [(q, n, t, w) for n, qs in P.items() for q, h in qs.items() for t, w in h.items()]
# A skipped month keeps the team as it has grown (margin-called shorts drop out): PE is what each player really held
def carried(h, q): sh = share(h, q); return {t: (-v if h[t] < 0 else v) for t, v in sh.items() if v > 1e-12}
PE = {pl: dict(qs) for pl, qs in P.items()}
for pl in PE:
    for q in range(2, 13):
        if q not in PE[pl] and q - 1 in PE[pl]: PE[pl][q] = carried(PE[pl][q - 1], q - 1)
prices = {t: (D, list(map(float, feed[t]))) for t in feed}; info = {t: {'name': t, 'type': 'EQUITY'} for t in feed}
S = dict(season=2026, period='month', pot=10000, max_weight=1 / 3, min_weight=.05, min_picks=4, max_picks=6, swaps=2, savings_rate=.04,
         benchmarks={'S&P 500': 'SPY', 'World tracker': 'VT'}, exchange_suffixes=[''], players=list(P))
bad = []; n = [0]
def eq(name, got, exp, tol=1e-9):
    n[0] += 1
    ok = abs(got - exp) < tol * max(1, abs(exp)) if isinstance(exp, float) and isinstance(got, float) else got == exp
    if not ok: bad.append((name, got, exp))
for as_of in [dt.date(2026, 1, 20), dt.date(2026, 2, 27), dt.date(2026, 4, 10), dt.date(2026, 4, 15), dt.date(2026, 5, 29), dt.date(2026, 12, 31)]:
    out = L.compute(S, picks, prices, info, as_of)
    cq = out['quarter']; eq(f'{as_of} period', out['period_labels'][cq - 1], ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][as_of.month - 1])
    for pl in P:
        v = 1e4
        for q in range(1, 13):
            if as_of > ME[q - 1] and q in PE[pl]:
                if v <= 0: break
                v *= grow(PE[pl][q], q, as_of)
        got = next(r['pot'] for r in out['leaderboard'] if r['player'] == pl); eq(f'{as_of} pot {pl}', got, v)
    carried_rows = sum(1 for r in out['picks'] if r.get('carried')); eq(f'{as_of} carried rows', carried_rows, sum(len(PE[pl][q]) for pl in P for q in PE[pl] if q not in P[pl] and as_of > ME[q - 1]))
    for r in out['picks']:
        if r.get('carried'): eq(f"{as_of} carried weight {r['player']} M{r['q']} {r['ticker']}", r['w'], PE[r['player']][r['q']][r['ticker']])
        h = PE[r['player']][r['q']]; t = r['ticker']
        if ME[r['q'] - 1] >= as_of: continue  # month not started: growth so far isn't final
        if (r['player'], r['q'], t) in expect: eq(f"{as_of} check {r['player']} M{r['q']} {t}", r['check'], expect[(r['player'], r['q'], t)])
        elif r['check'] != 'OK': bad.append((f"{as_of} unexpected check {r['player']} M{r['q']} {t}", r['check'], 'OK'))
        if h[t] < 0:
            c = called(h, t, r['q'], as_of); eq(f"{as_of} call {r['player']} {t}", r['called'], c.isoformat() if c else None)
            if c:
                debt = -h[t] * (mv(t, ME[r['q'] - 1], c) - level(h)); start = 1e4
                for q in range(1, r['q']): start *= grow(PE[r['player']][q], q, ME[q])
                eq(f'{as_of} debt', r['debt'], debt * start)
    for pl in P:
        for q in range(2, 13):
            if q in PE[pl] and q - 1 in PE[pl] and as_of > ME[q - 1]:
                a, b = set(PE[pl][q]) - {'CASH'}, set(PE[pl][q - 1]) - {'CASH'}; eq(f'{as_of} swaps {pl} M{q}', out['swaps'][pl][str(q)] if str(q) in out['swaps'][pl] else out['swaps'][pl][q], max(len(a - b), len(b - a)))
    rp = out['reports']['Moe'][cq] if cq in out['reports']['Moe'] else None
print(f'{n[0]} checks,', 'ALL MATCH' if not bad else f'{len(bad)} MISMATCHES'); [print('   ', b) for b in bad[:20]]
out = L.compute(S, picks, prices, info, dt.date(2026, 4, 15))
print('Kat April:', [(r['ticker'], r['called'], round(r['debt'] or 0, 2)) for r in out['picks'] if r['player'] == 'Kat' and r['q'] == 4 and r['w'] < 0], '| referee', {p: out['referee'][p] for p in P})
print('Moe now:', [(h['name'], round(h['weight'], 4), round(h['now'], 4)) for h in out['reports']['Moe'][3]['holdings']])
