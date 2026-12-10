"""Runs the Excel workbook (recalculated in LibreOffice) and the app's engine on the same made-up league and prices,
and compares every number the app shows.   python3 tests/compare.py REP YYYY-MM-DD"""
import sys, os, subprocess, datetime as dt, bisect, math
HERE = os.path.dirname(os.path.abspath(__file__)); HANDOFF = '/home/claude/work/handoff'
sys.path.insert(0, os.path.join(HERE, '..', 'engine')); import league as L
REP, NOW = sys.argv[1], sys.argv[2]
r = subprocess.run([sys.executable, 'check.py', REP, NOW], cwd=HANDOFF, capture_output=True, text=True); print(r.stdout.splitlines()[0] if r.stdout else r.stderr[-500:])
src = open(os.path.join(HANDOFF, 'check.py')).read().split('wb = xlsxwriter')[0]
sys.argv = ['x', REP, NOW]; os.chdir(HANDOFF); sys.path.insert(0, HANDOFF); g = {'__file__': os.path.join(HANDOFF, 'check.py')}; exec(src, g)
import openpyxl
w = openpyxl.load_workbook(os.path.join(HANDOFF, 'out/check.xlsx'), data_only=True); v = lambda s, c: w[s][c].value
P, feed, D, link, NOWd, REPi = g['P'], g['feed'], g['D'], g['link'], g['NOW'], g['REP']
picks = [(q + 1, n, t, wt) for n, qs in P.items() for q, h in enumerate(qs) for t, wt in h.items()]
# the workbook lists picks quarter by quarter? no: check.py writes player by player, quarter by quarter
prices, info = {}, {}
for t in {t for (_, _, t, _) in picks if t != 'CASH'}:
    sym = L.yahoo(t); prices[sym] = (D, list(map(float, feed[link[t]])))
    info[sym] = {'name': link[t].split(':')[1][:9] if ':' in link[t] else t, 'type': 'ETF' if t == 'XLON:VWRL' else 'EQUITY'}
prices['SPY'] = (D, list(map(float, feed['ARCX:SPY']))); prices['VT'] = (D, list(map(float, feed['ARCX:VT'])))
S = dict(season=2026, pot=10000, max_weight=1 / 3, min_weight=0.05, min_picks=4, max_picks=6, swaps=2, savings_rate=0.04,
         benchmarks={'S&P 500': 'SPY', 'World tracker': 'VT'}, exchange_suffixes=['', '.L', '.DE', '.PA', '.AS', '.MI', '.MC', '.SW', '.HK', '.AX', '.TO', '.T'], players=list(P))
as_of = v('Settings', 'B14'); as_of = as_of.date() if hasattr(as_of, 'date') else dt.date(1899, 12, 30) + dt.timedelta(int(as_of))
out = L.compute(S, picks, prices, info, as_of, report_quarter=REPi, today=NOWd)
bad = []; n_checks = [0]
def eq(name, got, exp):
    n_checks[0] += 1
    if hasattr(exp, 'date'): exp = exp.date()
    if exp is None or exp == '': exp = None
    if got == '' : got = None
    if isinstance(exp, str) and isinstance(got, str): ok = got.rstrip() == exp.rstrip()
    elif isinstance(exp, (int, float)) and isinstance(got, (int, float)): ok = abs(got - exp) < 1e-6 * max(1, abs(exp))
    else: ok = got == exp
    if not ok: bad.append((name, got, exp))
lb = out['leaderboard']
for i, b in enumerate(lb):
    rr = 5 + i
    for c, k in zip('ABCDEFGHI', ['rank', 'player', 'pot', 'week', 'move', 'quarter', 'overall', 'since_last_quarter', 'referee']): eq(f'board {c}{rr}', b[k], v('Leaderboard', f'{c}{rr}'))
    eq(f'board J{rr}', b['holdings'] + (f". Owes £{L.gbp(b['debt'])}, repaid next quarter" if b['debt'] and b['debt'] >= 0.5 else ''), v('Leaderboard', f'J{rr}'))
for i, b in enumerate(out['benchmarks']):
    rr = 17 + i
    for c, k in zip('ACDFGH', ['rank', 'pot', 'week', 'quarter', 'overall', 'beat']): eq(f'bench {c}{rr}', b[k], v('Leaderboard', f'{c}{rr}'))
for i, p in enumerate(P):
    for q in range(1, 5):
        eq(f'referee {p} Q{q}', out['referee'][p].get(q, ''), v('Referee', 'BCDE'[q - 1] + str(5 + i)))
        eq(f'swaps {p} Q{q}', out['swaps'][p][q], v('Referee', 'GHIJ'[q - 1] + str(5 + i)))
for j, pr in enumerate(out['picks']):
    rr = 5 + j; assert v('Picks', f'B{rr}') == pr['player'] and v('Picks', f'C{rr}') == pr['ticker'], (rr, pr['player'], pr['ticker'])
    eq(f'name row {rr}', pr['name'], v('Picks', f'E{rr}')); eq(f'check row {rr}', pr['check'], v('Picks', f'H{rr}'))
    called = v('Picks', f'M{rr}'); called = None if called in (99999, None, '') else (called.date() if hasattr(called, 'date') else dt.date(1899, 12, 30) + dt.timedelta(int(called)))
    eq(f'call date row {rr}', dt.date.fromisoformat(pr['called']) if pr['called'] else None, called)
    if pr['called']: eq(f'debt row {rr}', pr['debt'], v('Picks', f'Q{rr}')); eq(f'loss row {rr}', pr['loss'], v('Picks', f'O{rr}'))
chat = [v('Chat', f'A{k}') for k in range(1, 30)]; chat = [c for c in chat if c is not None]
while chat and chat[-1] == '': chat.pop()
allc = [v('Chat', f'A{k}') for k in range(1, 30)]; last = max(k for k, c in enumerate(allc) if c not in (None, '')); eq('chat length', len(out['chat']), last + 1)
for k, line in enumerate(out['chat']): eq(f'chat line {k + 1}', line, v('Chat', f'A{k + 1}'))
st = out['stats']['rows']
for i, name in enumerate(list(P) + ['S&P 500', 'World tracker']):
    rr = 5 + i if name in P else (15 if name == 'S&P 500' else 16)
    for c, k in zip('BCDEFGHIJKO', ['weeks', 'volatility', 'sharpe', 'beta', 'alpha', 'market_driven', 'worst_fall', 'best_week', 'worst_week', 'beat_tracker', 'sp_beta']):
        eq(f'stats {name} {k}', st[name].get(k), v('Stats', f'{c}{rr}'))
    if name in P:
        eq(f'stats {name} swap effect', st[name].get('swap_effect'), v('Stats', f'L{rr}')); eq(f'stats {name} twin', st[name].get('twin'), v('Stats', f'M{rr}'))
        for j, o in enumerate(P): eq(f'corr {name}-{o}', out['stats']['corr'][name][o], v('Stats', f'{"BCDEFGHIJK"[j]}{20 + i}'))
for i, a in enumerate(out['awards']):
    if i == 4 and a['winner'] == 'Nobody yet':  # app improvement: no award when nobody's swaps cost them
        se = [st[p].get('swap_effect') for p in P if st[p].get('swap_effect') is not None]; eq('regret award only when nobody lost', min(se) > -0.0005, True); continue
    eq(f"award {a['award']}", a['winner'], v('Stats', f'B{34 + i}'))
rp = out['reports']['Ash'][REPi]
eq('report stars', '★' * rp['stars'] + '☆' * (5 - rp['stars']), v('Report', 'B3'))
eq('report subtitle', f"Q{REPi} 2026, ranked {rp['rank']} of {rp['of']}" + (f". Owes £{L.gbp(rp['debt'])}, repaid next quarter" if rp['debt'] else ''), v('Report', 'B4'))
for c, k in zip('BCDE', ['pot', 'quarter_return', 'overall', 'group_average']): eq(f'report {k}', rp[k], v('Report', f'{c}7'))
for j, h in enumerate(rp['holdings']):
    for c, k in zip('BCDE', ['name', 'weight', 'ret', 'added']): eq(f'report holding {j} {k}', h[k], v('Report', f'{c}{11 + j}'))
box = [(r, c) for r in range(3) for c in range(3) if v('Report', f'{"CDE"[c]}{20 + r}') == '●']
eq('report box', (['Punchy', 'Balanced', 'Cautious'].index(rp['style']), ['Sleeper', 'Tinkerer', 'Panicker'].index(rp['habit'])), box[0] if box else None)
eq('report note', rp['note'], v('Report', 'B24'))
for j, x in enumerate(rp['vs']):
    for c, k in zip('CDE', ['quarter', 'overall', 'you_vs']): eq(f"report vs {x['name']} {k}", x[k], v('Report', f'{c}{26 + j}'))
for c, k in zip('BCDE', ['sharpe', 'beta', 'alpha', 'worst_fall']): eq(f'report stat {k}', rp['stats'][k], v('Report', f'{c}30'))
for c, k in zip('BCDE', ['volatility', 'beat_tracker', 'swap_effect', 'twin']): eq(f'report stat {k}', rp['stats'][k], v('Report', f'{c}32'))
print(f'Q{REP} {NOW}: {n_checks[0]} checks,', 'ALL MATCH' if not bad else f'{len(bad)} MISMATCHES')
for b in bad[:25]: print('   ', b)
