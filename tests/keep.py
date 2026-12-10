"""'keep' rows: a holding left alone takes whatever share it has grown to at the change date, and the
typed weights are scaled to fill the rest. Checked against an independent calculation on made-up prices."""
import os, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, 'monthly.py')).read().split('bad = []; n = [0]')[0]
__file__ = os.path.join(HERE, 'monthly.py'); exec(src)

g = share(P['Moe'][1], 1)                     # Moe's January team as it stood at the 30 Jan close
typed = {'BBB': .27, 'CCC': .15, 'EEE': .15}  # picked weeks early, thinking MOON was 43%
picks2 = [r for r in picks if not (r[1] == 'Moe' and r[0] >= 2)]
picks2 += [(2, 'Moe', 'MOON', 'keep'), (2, 'Moe', 'BBB', '27%'), (2, 'Moe', 'CCC', '15%'), (2, 'Moe', 'EEE', '15%'),
           (2, 'Moe', 'ZZZ', 'keep')]         # never held: flagged, worth nothing
K = g['MOON']; E = sum(typed.values()); f = (1 - K) / E
exp_w = {'MOON': K, 'BBB': .27 * f, 'CCC': .15 * f, 'EEE': .15 * f}
bad, n = [], 0
def eq(name, got, exp, tol=1e-9):
    global n; n += 1
    ok = abs(got - exp) < tol * max(1, abs(exp)) if isinstance(exp, float) else got == exp
    if not ok: bad.append((name, got, exp))
prices['ZZZ'] = prices['AAA']
for as_of in [dt.date(2026, 2, 20), dt.date(2026, 3, 13), dt.date(2026, 6, 30)]:
    out = L.compute(S, picks2, prices, info, as_of)
    rows = {r['ticker']: r for r in out['picks'] if r['player'] == 'Moe' and r['q'] == 2}
    for t, w in exp_w.items(): eq(f'{as_of} weight {t}', rows[t]['w'], w)
    for t in typed: eq(f'{as_of} entered {t}', rows[t]['entered'], typed[t])
    eq(f'{as_of} MOON check', rows['MOON']['check'], 'OK')           # 43.5%, kept, so allowed over a third
    eq(f'{as_of} ZZZ check', rows['ZZZ']['check'], 'Nothing to keep'); eq(f'{as_of} ZZZ weight', rows['ZZZ']['w'], 0.0)
    for t in typed: eq(f'{as_of} {t} check', rows[t]['check'], 'OK')
    eq(f'{as_of} swaps', out['swaps']['Moe'][2], 2)                 # DDD out, EEE and ZZZ in
    # pot: January as picked, then February with the resolved weights, then kept as it grew
    v = 1e4 * grow(P['Moe'][1], 1, as_of)
    h2 = dict(exp_w)
    if as_of > ME[1]: v *= grow(h2, 2, as_of)
    hq = h2
    for q in range(3, 13):
        if as_of > ME[q - 1]:
            hq = carried(hq, q - 1); v *= grow(hq, q, as_of)
    eq(f'{as_of} pot', next(r['pot'] for r in out['leaderboard'] if r['player'] == 'Moe'), v)
print(f'MOON had grown to {K:.2%}; typed weights scaled by {f:.4f}')
print(f'{n} checks,', 'ALL MATCH' if not bad else f'{len(bad)} MISMATCHES'); [print('   ', b) for b in bad[:20]]
