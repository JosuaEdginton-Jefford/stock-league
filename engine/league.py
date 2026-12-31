"""Stock league scoring. Same rules as the Excel workbook, checked against it in tests/compare.py.

compute(settings, picks, prices, info, as_of) -> dict that the app shows.
prices: {yahoo_symbol: ([dates], [closes])}, info: {yahoo_symbol: {"name":..., "type": "EQUITY"|"ETF"|...}}
"""
import bisect, datetime as dt, math
from decimal import Decimal, ROUND_HALF_UP
from statistics import mean, stdev

COMMODITIES = {'GOLD': 'GC=F', 'SILVER': 'SI=F', 'PLATINUM': 'PL=F', 'COPPER': 'HG=F', 'BRENT': 'BZ=F',
               'NATGAS': 'NG=F', 'WHEAT': 'ZW=F', 'COFFEE': 'KC=F', 'COCOA': 'CC=F', 'SUGAR': 'SB=F'}
MIC = {'XNYS': '', 'XNAS': '', 'ARCX': '', 'BATS': '', 'XLON': '.L', 'XETR': '.DE', 'XPAR': '.PA', 'XAMS': '.AS',
       'XMIL': '.MI', 'BMEX': '.MC', 'XSWX': '.SW', 'XHKG': '.HK', 'XASX': '.AX', 'XTSE': '.TO', 'XTKS': '.T'}
EPS = 1e-6
LEEWAY = 0.005  # half a percentage point: picks go in the night before the change-date close

def yahoo(ticker):
    """XLON:SHEL -> SHEL.L, XNAS:NVDA -> NVDA, GOLD -> GC=F, SHEL.L stays SHEL.L, CASH -> None"""
    t = ticker.strip().upper()
    if t == 'CASH': return None
    if t in COMMODITIES: return COMMODITIES[t]
    if ':' in t:
        ex, s = t.split(':', 1)
        s = s.rstrip('.').replace('.', '-')
        return s + MIC.get(ex, '.' + ex)
    return t

def suffix(sym):
    if sym.endswith('=F'): return '=F'
    i = sym.rfind('.')
    return sym[i:] if i > 0 else ''

# ---------- text formats, matching Excel's TEXT() ----------
def r_half(v, nd=0):
    return float(Decimal(repr(v)).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP))
def pct_signed(v): return '0.0%' if v == 0 else ('+' if v > 0 else '-') + f'{r_half(abs(v) * 100, 1):.1f}%'
def pct1(v): return f'{r_half(v * 100, 1):.1f}%'
def pct0(v): return f'{r_half(v * 100):.0f}%'
def gbp(v): return ('-' if v < 0 else '') + f'{int(r_half(abs(v))):,}'
def day(d): return f"{d:%a} {d.day} {d:%b}"

def fridays_before(d):  # most recent Friday strictly before d
    x = d - dt.timedelta(1)
    return x - dt.timedelta((x.weekday() - 4) % 7)

class Prices:
    def __init__(self, prices):
        self.p = {s: (list(ds), list(cs)) for s, (ds, cs) in prices.items() if ds}
    def has(self, s): return s in self.p
    def on(self, s, d):
        if s not in self.p: return None
        ds, cs = self.p[s]; i = bisect.bisect_right(ds, d) - 1
        return cs[i] if i >= 0 else None
    def between(self, s, a, b):  # closes with a < date <= b
        if s not in self.p: return []
        ds, cs = self.p[s]; i, j = bisect.bisect_right(ds, a), bisect.bisect_right(ds, b)
        return list(zip(ds[i:j], cs[i:j]))
    def last_date(self, s):
        return self.p[s][0][-1] if s in self.p else None

MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
def periods(S):
    """Change dates: the close on 31 Dec before the season, then the last day of each quarter or month."""
    y = S['season']
    if S.get('period') == 'year':   # buy and hold: pick once, no changes all season
        return [dt.date(y - 1, 12, 31), dt.date(y, 12, 31)], [str(y)], 'year'
    if S.get('period', 'quarter') == 'month':
        ends = [dt.date(y, m + 1, 1) - dt.timedelta(1) if m < 12 else dt.date(y, 12, 31) for m in range(1, 13)]
        return [dt.date(y - 1, 12, 31)] + ends, MONTHS[:], 'month'
    return [dt.date(y - 1, 12, 31), dt.date(y, 3, 31), dt.date(y, 6, 30), dt.date(y, 9, 30), dt.date(y, 12, 31)], ['Q1', 'Q2', 'Q3', 'Q4'], 'quarter'

def easter(y):
    a, b, c = y % 19, y // 100, y % 100; d, e = b // 4, b % 4; g = (8 * b + 13) // 25; h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4; l = (32 + 2 * e + 2 * i - h - k) % 7; m = (a + 11 * h + 22 * l) // 451
    mo = (h + l - 7 * m + 114) // 31; return dt.date(y, mo, (h + l - 7 * m + 114) % 31 + 1)
def nth_weekday(y, m, wd, n):  # n-th (1-based, -1 = last) weekday wd of a month
    if n > 0:
        d = dt.date(y, m, 1); return d + dt.timedelta((wd - d.weekday()) % 7 + 7 * (n - 1))
    d = dt.date(y, m + 1, 1) - dt.timedelta(1) if m < 12 else dt.date(y, 12, 31); return d - dt.timedelta((d.weekday() - wd) % 7)
def market_holidays(y):
    """Days the New York or London exchanges are shut (either one counts, so deadlines stay safe)."""
    def obs(d):  # weekend holidays move to a weekday
        return d - dt.timedelta(1) if d.weekday() == 5 else d + dt.timedelta(1) if d.weekday() == 6 else d
    e = easter(y); xmas = dt.date(y, 12, 25)
    h = {obs(dt.date(y, 1, 1)), dt.date(y, 1, 1) + dt.timedelta(2) if dt.date(y, 1, 1).weekday() == 5 else obs(dt.date(y, 1, 1)),
         e - dt.timedelta(2), e + dt.timedelta(1), nth_weekday(y, 1, 0, 3), nth_weekday(y, 2, 0, 3), nth_weekday(y, 5, 0, 1), nth_weekday(y, 5, 0, -1),
         obs(dt.date(y, 6, 19)), obs(dt.date(y, 7, 4)), nth_weekday(y, 8, 0, -1), nth_weekday(y, 9, 0, 1), nth_weekday(y, 11, 3, 4),
         obs(xmas), dt.date(y, 12, 26) if dt.date(y, 12, 26).weekday() < 5 else xmas + dt.timedelta((7 - xmas.weekday()) % 7 + 1)}
    if xmas.weekday() >= 5: h |= {xmas + dt.timedelta(7 - xmas.weekday()), xmas + dt.timedelta(8 - xmas.weekday())}
    return h
def change_day(d):
    """The last day on or before d when both markets trade: the close that a change is priced at."""
    while d.weekday() >= 5 or d in market_holidays(d.year): d -= dt.timedelta(1)
    return d
def schedule(S):
    """For each month or quarter: the close the new picks start from, and the 10pm-the-night-before deadline (UTC)."""
    from zoneinfo import ZoneInfo
    ST, labels, word = periods(S); out = []
    for n in range(1, len(ST)):
        c = change_day(ST[n - 1]); due = dt.datetime.combine(c - dt.timedelta(1), dt.time(22), ZoneInfo('Europe/London'))
        due = due.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        due = S.get('deadline_overrides', {}).get(str(n), due)   # a deadline moved by hand
        out.append(dict(n=n, label=labels[n - 1], change=c.isoformat(), deadline=due))
    return out

def parse_weight(x):
    s = str(x).strip().replace('%', '')
    v = float(s)
    return v / 100 if abs(v) > 1 or '%' in str(x) else v

def compute(S, picks, prices, info, as_of, report_quarter=None, today=None):
    """S = settings dict. picks = list of (quarter, player, ticker, weight). as_of = date of the latest close to use."""
    px = Prices(prices); y = S['season']; pot0 = S['pot']; rf = S['savings_rate']
    ST, labels, word = periods(S)
    NP = len(ST) - 1
    players = S['players']; today = today or as_of + dt.timedelta(1)
    started = as_of > ST[0]
    cq = report_quarter or max(1, min(NP, bisect.bisect_left(ST, as_of)))  # period containing as_of
    show = max(ST[0], min(as_of, ST[cq])); week_from = max(ST[0], fridays_before(show))
    allowed = set(S['exchange_suffixes'])
    # ---- rows
    rows = []
    for i, (q, pl, t, w) in enumerate(picks):
        t = t.strip().upper(); sym = yahoo(t)
        keep = str(w).strip().lower() == 'keep'
        rows.append(dict(i=i, q=int(q), player=pl.strip(), ticker=t, sym=sym, w=None if keep else parse_weight(w), keep=keep))
    def nm(r):
        if r['ticker'] == 'CASH': return 'Cash'
        if r['ticker'] in COMMODITIES: return r['ticker'].title()
        return info.get(r['sym'], {}).get('name') or r['ticker']
    def q_rows(pl, q): return [r for r in rows if r['player'] == pl and r['q'] == q]
    def move(sym, a, b):
        p0, p1 = px.on(sym, a), px.on(sym, b)
        return None if p0 is None or p1 is None else p1 / p0 - 1
    # ---- margin calls and per-row values, one period at a time
    def process(r):
        q = r['q']; a, e = ST[q - 1], min(ST[q], as_of); hold = q_rows(r['player'], q)
        r['name'] = nm(r); r['short'] = r['w'] < 0; r['called'] = None; r['level'] = None
        r['ret'] = 0.0 if r['ticker'] == 'CASH' else (move(r['sym'], a, e) if as_of > a else None)
        if r['short']:
            cash = sum(h['w'] for h in hold if h['ticker'] == 'CASH'); neg = sum(h['w'] for h in hold if h['w'] < 0)
            r['level'] = 1 - cash / neg
            base = px.on(r['sym'], a)
            if base is not None and as_of > a:
                for d, c in px.between(r['sym'], a, e):
                    if c / base - 1 >= r['level'] - EPS:
                        r['called'] = d; r['loss'] = max(r['level'], c / base - 1); break
    def value_share(pl, q, d):
        """Each holding's share of the pot after it has grown or shrunk, measured at d (keyed by ticker, 'short' for shorts)."""
        hold = q_rows(pl, q); a = ST[q - 1]; e = min(d, ST[q], as_of); vals = {}
        for h in hold:
            if h['ticker'] == 'CASH': v = h['w']
            elif e <= a: v = abs(h['w'])
            elif h['short'] and h['called'] and h['called'] <= e: v = 0.0
            else:
                m = move(h['sym'], a, e) or 0.0
                v = h['w'] * (1 + m) if h['w'] >= 0 else abs(h['w']) * (1 - m)
            k = key(h); vals[k] = vals.get(k, 0) + max(v, 0.0)
        tot = sum(vals.values())
        return {k: v / tot for k, v in vals.items()} if tot > 0 else {}
    def key(r): return r['ticker'] + (' short' if r['w'] < 0 else '')
    def resolve_keeps(pl, q):
        """'keep' rows take whatever share the holding has grown to by the change date; the other rows are
        scaled to fill the rest, so a team picked weeks early still adds up to 100% on the day."""
        hold = q_rows(pl, q); keeps = [r for r in hold if r['keep']]
        if not keeps: return
        prev = {r['ticker']: r for r in q_rows(pl, q - 1)} if q > 1 else {}
        grown = value_share(pl, q - 1, ST[q - 1]) if prev else {}
        for r in keeps:
            p = prev.get(r['ticker'])
            r['w'] = 0.0 if p is None else (-1 if p['w'] < 0 else 1) * grown.get(key(p), 0.0)
            r['not_held'] = p is None
        rest = [r for r in hold if not r['keep']]
        K, E = sum(abs(r['w']) for r in keeps), sum(abs(r['w']) for r in rest)
        for r in rest:
            r['entered'] = r['w']
            if E > 0 and abs(K + E - 1) <= 0.05: r['w'] *= (1 - K) / E
    for q in range(1, NP + 1):
        if q > 1 and as_of > ST[q - 1]:  # skipped a month: keep the team as it has grown
            for pl in players:
                if not q_rows(pl, q) and q_rows(pl, q - 1):
                    for p in q_rows(pl, q - 1):
                        if p['called']: continue
                        rows.append(dict(i=len(rows), q=q, player=pl, ticker=p['ticker'], sym=p['sym'], w=None, keep=True, carried=True))
        for pl in {r['player'] for r in rows if r['q'] == q}: resolve_keeps(pl, q)
        for r in [r for r in rows if r['q'] == q]: process(r)
    rows[:] = [r for r in rows if not (r.get('carried') and abs(r['w']) < 1e-12)]
    for r in rows:
        q = r['q']; hold = q_rows(r['player'], q)
        grown = value_share(r['player'], q - 1, ST[q - 1]).get(key(r)) if q > 1 else None  # what it had grown to by the change date
        r['grown_to'] = grown
        w_chk = r.get('entered', r['w'])  # a scaled row is judged on what the player typed
        kept = grown is not None and abs(w_chk) <= grown + LEEWAY  # not topped up
        # checks, same order as the workbook
        twice = sum(1 for h in hold if h['ticker'] == r['ticker']) > 1
        typ = info.get(r['sym'], {}).get('type', '')
        if r['ticker'] != 'CASH' and not px.has(r['sym']): chk = 'Unknown ticker'
        elif r['ticker'] != 'CASH' and (typ in ('ETF', 'MUTUALFUND', 'INDEX') or r['ticker'] in S.get('banned', []) or r['sym'] in S.get('banned', [])
                                        or (suffix(r['sym']) not in allowed and r['ticker'] not in COMMODITIES)): chk = 'Banned'
        elif r.get('not_held'): chk = 'Nothing to keep'
        elif twice: chk = 'Picked twice'
        elif r['ticker'] == 'CASH' and r['w'] < 0: chk = 'Cash cannot be short'
        elif r_half(abs(w_chk), 4) > r_half(S['max_weight'], 4) and not kept: chk = 'Over the cap' if grown is None or grown <= S['max_weight'] else 'Topped up over the cap'
        elif r['ticker'] != 'CASH' and r_half(abs(w_chk), 4) < S['min_weight'] and not (grown is not None and abs(abs(w_chk) - grown) <= LEEWAY): chk = 'Under 5%'
        elif r['ret'] is None and today > ST[q] and r['ticker'] != 'CASH': chk = 'No price'
        else: chk = 'OK'
        r['check'] = chk
        if r['short'] and r['called']: r['name'] += ' (short, margin called)'
        elif r['short']: r['name'] += ' (short)'
    def contrib(r, d):  # contribution of a row to its quarter return, measured to date d
        q = r['q']; a = ST[q - 1]; e = min(d, ST[q], as_of)
        if r['ticker'] == 'CASH' or e <= a: return 0.0
        if r['short'] and r['called'] and r['called'] <= e: return r['w'] * r['loss']
        m = move(r['sym'], a, e)
        return r['w'] * (m or 0.0)
    def q_ret(pl, q, d=None): return sum(contrib(r, d or as_of) for r in q_rows(pl, q))
    def pot_at(pl, d):
        v = pot0
        for q in range(1, NP + 1):
            if d > ST[q - 1]:
                if q > 1 and v <= 0: break
                v *= 1 + q_ret(pl, q, d)
        return v
    def pot_end(pl, q): return pot_at(pl, min(ST[q], as_of)) if q > 0 else pot0
    def ranks(vals):
        return {k: 1 + sum(1 for x in vals.values() if x > v) for k, v in vals.items()}
    # ---- debt
    for r in rows:
        r['debt_share'] = max(0.0, abs(r['w']) * (r['loss'] - r['level'])) if r.get('called') else None
        r['debt'] = r['debt_share'] * pot_end(r['player'], r['q'] - 1) if r['debt_share'] and r['debt_share'] >= 0.00005 else None
    # ---- swaps and referee
    def swaps(pl, q):
        if q == 1 or not q_rows(pl, q) or not q_rows(pl, q - 1): return 0
        new = [key(r) for r in q_rows(pl, q) if r['ticker'] != 'CASH'] or ['none']
        old = [key(r) for r in q_rows(pl, q - 1) if r['ticker'] != 'CASH'] or ['none']
        return max(sum(1 for k in new if k not in old), sum(1 for k in old if k not in new))
    def verdict(pl, q):
        hold = q_rows(pl, q); n = sum(1 for r in hold if r['ticker'] != 'CASH')
        total = sum(abs(r['w']) for r in hold); bad = sum(1 for r in hold if r['check'] != 'OK')
        if q > 1 and pot_end(pl, q - 1) <= 0: return 'Bust'
        if n == 0: return ''
        if n < S['min_picks']: return f'Only {n} picks'
        if n > S['max_picks']: return f'{n} picks'
        if abs(total - 1) > 0.0005: return 'Adds to ' + pct1(total)
        if swaps(pl, q) > S['swaps']: return f'{swaps(pl, q)} swaps'
        if bad: return 'See Picks'
        return 'OK'
    # ---- benchmarks
    benches = S['benchmarks']  # {"S&P 500": "SPY", "World tracker": "VT"}
    def bench_ret(sym, a, b): return move(sym, a, b) or 0.0
    # ---- leaderboard (as at `show`)
    prev_day = max([d for d, _ in px.between(benches['S&P 500'], ST[0] - dt.timedelta(10), show - dt.timedelta(1))] or [ST[0]])
    now = {p: pot_end(p, cq) if show == ST[cq] else pot_at(p, show) for p in players}
    wk = {p: pot_at(p, week_from) for p in players}; yd = {p: pot_at(p, max(prev_day, ST[0])) for p in players}
    lastq = {p: pot_end(p, cq - 1) for p in players}
    rk, rk_wk, rk_q = ranks(now), ranks(wk), ranks(lastq)
    flat = max(wk.values()) == min(wk.values()) if wk else True
    def arrow(x): return '▲%d' % x if x > 0 else '▼%d' % -x if x < 0 else '='
    board = []
    for p in sorted(players, key=lambda p: -now[p]):
        hold = q_rows(p, cq); debt = sum(r['debt'] or 0 for r in hold)
        board.append(dict(rank=rk[p], player=p, pot=now[p], today=now[p] / yd[p] - 1 if yd[p] else 0, week=now[p] / wk[p] - 1 if wk[p] else 0,
                          move='' if flat else arrow(rk_wk[p] - rk[p]), quarter=q_ret(p, cq) if pot_end(p, cq - 1) > 0 else 0, overall=now[p] / pot0 - 1,
                          since_last_quarter='' if cq == 1 else arrow(rk_q[p] - rk[p]), referee=verdict(p, cq),
                          holdings=', '.join(r['name'] + ' ' + pct0(abs(r['w'])) for r in hold), debt=debt or None))
    bench_rows = []
    for label, sym in benches.items():
        ov = bench_ret(sym, ST[0], show); bp = pot0 * (1 + ov)
        beat = sum(1 for p in players if now[p] > bp)
        bench_rows.append(dict(rank=1 + beat, player=label, symbol=sym, pot=bp, today=bench_ret(sym, prev_day, show), week=bench_ret(sym, week_from, show),
                               quarter=bench_ret(sym, ST[cq - 1], show), overall=ov, beat=f'{beat} of {len(players)} beat it'))
    # ---- this week's best and worst holdings and margin calls
    cur = [r for r in rows if r['q'] == cq]
    for r in cur:
        r['this_week'] = None
        if r['ticker'] != 'CASH' and not (r['called'] and r['called'] <= week_from):
            m = move(r['sym'], week_from, show)
            if m is not None: r['this_week'] = -m if r['short'] else m
    scored = [r for r in cur if r['this_week'] is not None]
    def pick_line(fn):
        if not scored: return 'none yet'
        best = fn(r['this_week'] for r in scored); r0 = next(r for r in scored if r['this_week'] == best)
        owners = list(dict.fromkeys(r['player'] for r in scored if key(r) == key(r0)))
        return f"{r0['name']} {pct_signed(best)} ({', '.join(owners)})"
    calls = [f"{r['player']} on {r['name'].replace(' (short, margin called)', '')}" + (f" (£{gbp(r['debt'])} in debt)" if r['debt'] else '')
             for r in rows if r['called'] and week_from < r['called'] <= show]
    sp = bench_rows[0]
    msg = [f'Stock league, week to {day(show)}', ''] + [f"{b['rank']}. {b['player']} £{gbp(b['pot'])} ({pct_signed(b['week'])}) {b['move'].replace('=', '')}".rstrip() for b in board] + \
          ['', f"S&P 500: {pct_signed(sp['week'])} this week. {sp['beat']} overall.", 'Best pick: ' + pick_line(max), 'Worst pick: ' + pick_line(min)] + \
          (['MARGIN CALL: ' + ', '.join(calls)] if calls else [])
    # ---- weekly returns and stats
    stats, weekly = weekly_stats(S, players, rows, px, ST, cq, today, as_of, key, q_rows, pot_end, move)
    # ---- report cards, one per player per quarter so far
    reports = {p: {} for p in players}
    for q in range(1, cq + 1):
        sq = stats if q == cq else weekly_stats(S, players, rows, px, ST, q, today, as_of, key, q_rows, pot_end, move)[0]
        for p in players:
            reports[p][q] = report_card(p, q, players, q_rows, pot_end, q_ret, swaps, verdict, stats_for=sq, word=word, shares=value_share(p, q, show), cap=S['max_weight'],
                                        bench=lambda sym, q=q: (bench_ret(sym, ST[q - 1], min(ST[q], show)), bench_ret(sym, ST[0], min(ST[q], show))), benches=benches, ST=ST, pot0=pot0)
    # pot history for the chart: every trading day of the season so far
    days = [d for d, _ in px.between(benches['S&P 500'], ST[0], show)]
    history = {'dates': [ST[0].isoformat()] + [d.isoformat() for d in days],
               'players': {p: [pot0] + [round(pot_at(p, d), 2) for d in days] for p in players},
               'benchmarks': {l: [pot0] + [round(pot0 * (1 + bench_ret(s, ST[0], d)), 2) for d in days] for l, s in benches.items()}}
    awards = make_awards(stats, players, cq)
    teams = {p: {} for p in players}
    for p in players:
        for q in sorted({r['q'] for r in rows if r['player'] == p}):
            sh = value_share(p, q, show) if as_of > ST[q - 1] else None
            teams[p][q] = [dict(ticker=r['ticker'], name=nm(r), w=r['w'], keep=r['keep'], carried=bool(r.get('carried')), check=r['check'],
                                now=None if sh is None else (-1 if r['w'] < 0 else 1) * sh.get(key(r), 0.0)) for r in q_rows(p, q)]
    return dict(season=y, as_of=show.isoformat(), started=started, quarter=cq, week_from=week_from.isoformat(), prev_day=prev_day.isoformat(),
                quarter_dates=[d.isoformat() for d in ST], players=players, leaderboard=board, benchmarks=bench_rows, chat=msg,
                stats=stats, awards=awards, reports=reports, history=history, teams=teams, schedule=schedule(S),
                referee={p: {q: verdict(p, q) for q in range(1, NP + 1) if q_rows(p, q)} for p in players},
                swaps={p: {q: swaps(p, q) for q in range(1, NP + 1)} for p in players}, period_labels=labels, period_word=word,
                picks=[{k: (v.isoformat() if isinstance(v, dt.date) else v) for k, v in r.items() if k != 'i'} for r in rows],
                margin_calls=[dict(player=r['player'], name=r['name'], quarter=r['q'], date=r['called'].isoformat(), debt=r['debt']) for r in rows if r['called']])

def weekly_stats(S, players, rows, px, ST, rep, today, as_of, key, q_rows, pot_end, move):
    rf = S['savings_rate']; benches = S['benchmarks']; tracker = benches['World tracker']; spx = benches['S&P 500']
    first = ST[0] + dt.timedelta((4 - ST[0].weekday()) % 7)
    wk = [first + dt.timedelta(7 * k) for k in range(54)]
    def wq(f): return max(1, bisect.bisect_right(ST[:-1], f - dt.timedelta(3)))
    ks = [k for k in range(1, 53) if wk[k] < today and wq(wk[k]) <= rep]
    def wret(sym, k):
        if sym is None or not px.has(sym): return 0.0
        m = move(sym, wk[k - 1], wk[k])
        return 0.0 if m is None or abs(m) > 0.45 else m
    series = {}
    for p in players:
        series[p] = [sum(r['w'] * wret(r['sym'], k) for r in q_rows(p, wq(wk[k])) if not (r['called'] and r['called'] <= wk[k - 1])) for k in ks]
    series['S&P 500'] = [wret(spx, k) for k in ks]; series['World tracker'] = [wret(tracker, k) for k in ks]
    mk, sp = series['World tracker'], series['S&P 500']
    def slope(a, b): return cov(a, b) / cov(b, b) if cov(b, b) else None
    def cov(a, b):
        ma, mb = mean(a), mean(b); return sum((x - ma) * (z - mb) for x, z in zip(a, b)) / (len(a) - 1)
    def corr(a, b):
        d = math.sqrt(cov(a, a) * cov(b, b)); return cov(a, b) / d if d else None
    out = {}
    for name, z in series.items():
        n = len(z); row = dict(weeks=n)
        if n >= 8:
            vol = stdev(z) * math.sqrt(52); beta = slope(z, mk)
            path = [1.0]
            for x in z: path.append(path[-1] * (1 + x))
            peak, dd = 1.0, 0.0
            for v in path: peak = max(peak, v); dd = min(dd, v / peak - 1)
            c = corr(z, mk)
            row.update(volatility=vol, sharpe=(mean(z) * 52 - rf) / vol if vol else None, beta=beta,
                       alpha=n * (mean(z) - rf / 52 - beta * (mean(mk) - rf / 52)) if beta is not None else None,
                       market_driven=c * c if c is not None else None, worst_fall=dd, best_week=max(z), worst_week=min(z),
                       beat_tracker=sum(1 for x, m in zip(z, mk) if x > m) / n, sp_beta=slope(z, sp))
            if name in players:
                others = {o: corr(z, series[o]) for o in players if o != name}
                others = {o: v for o, v in others.items() if v is not None}
                row['twin'] = max(others, key=lambda o: others[o]) if others else None
                row['swap_effect'] = swap_effect(name, rep, rows, px, ST, as_of, q_rows, pot_end, S['pot'], move)
        out[name] = row
    corr_grid = {p: {o: (corr(series[p], series[o]) if p != o and len(series[p]) >= 2 else None) for o in players} for p in players}
    return dict(rows=out, corr=corr_grid, weeks=[wk[k].isoformat() for k in ks]), series

def swap_effect(p, rep, rows, px, ST, as_of, q_rows, pot_end, pot0, move):
    opening = q_rows(p, 1)
    if not opening: return None
    cash = sum(r['w'] for r in opening if r['ticker'] == 'CASH'); neg = sum(r['w'] for r in opening if r['w'] < 0)
    t = (1 - cash / neg if neg else 1) - EPS
    v = 1.0
    for q in range(1, rep + 1):
        a, e = ST[q - 1], min(ST[q], as_of); tot = 0.0
        for r in opening:
            if r['ticker'] == 'CASH': continue
            x = (move(r['sym'], a, e) if as_of > a else None) or 0.0
            if r['w'] < 0:
                base = px.on(r['sym'], a)
                pk = max([c / base - 1 for _, c in px.between(r['sym'], a, e)], default=None) if base else None
                if x >= t or (pk is not None and pk >= t): x = t
            tot += r['w'] * x
        v *= 1 + tot
    return (pot_end(p, rep) / pot0 - 1) - (v - 1)

def report_card(p, q, players, q_rows, pot_end, q_ret, swaps, verdict, stats_for, bench, benches, ST, pot0, word='quarter', shares=None, cap=1/3):
    pots = {o: pot_end(o, q) for o in players}
    rank = 1 + sum(1 for v in pots.values() if v > pots[p]); n = len(players)
    stars = round(5 - 4 * (rank - 1) / max(1, n - 1) + 1e-9)
    hold = sorted([dict(name=r['name'], weight=abs(r['w']), ret=(0.0 if r['ticker'] == 'CASH' else (-(r['loss']) if (r['short'] and r['called']) else ((-1 if r['short'] else 1) * (r['ret'] if r['ret'] is not None else 0)))),
                        added=None, debt=r['debt'], called=r['called'].isoformat() if r['called'] else None, short=r['short'],
                        now=(shares or {}).get(r['ticker'] + (' short' if r['w'] < 0 else ''))) for r in q_rows(p, q)],
                  key=lambda h: 0)
    for h in hold: h['added'] = h['weight'] * h['ret']
    hold.sort(key=lambda h: -h['added'])
    big = max([h['weight'] for h in hold if h['name'] != 'Cash'] or [0])
    style = 'Punchy' if big >= 0.3 else 'Balanced' if big >= 0.22 else 'Cautious'
    sw = swaps(p, q); habit = ['Sleeper', 'Tinkerer', 'Panicker'][min(sw, 2)]
    note = ''
    if hold:
        b, w = hold[0], hold[-1]
        note = f"Best call: {b['name']} ({pct_signed2(b['ret'])}). Worst call: {w['name']} ({pct_signed2(w['ret'])}). " + \
               (f'Insufferable until next {word}.' if rank == 1 else 'First round is on them.' if rank == n else 'Mid-table. Nobody remembers mid-table.')
    overall = pots[p] / pot0 - 1
    qrets = [q_ret(o, q) if pot_end(o, q - 1) > 0 else 0 for o in players]
    vs = []
    for label, sym in benches.items():
        bq, bo = bench(sym); vs.append(dict(name=label, quarter=bq, overall=bo, you_vs=overall - bo))
    st = stats_for['rows'].get(p, {})
    debt = sum(r['debt'] or 0 for r in q_rows(p, q))
    return dict(player=p, quarter=q, rank=rank, of=n, stars=stars, pot=pots[p], quarter_return=q_ret(p, q) if pot_end(p, q - 1) > 0 else 0, overall=overall,
                group_average=sum(qrets) / len(qrets), holdings=hold, style=style, habit=habit, swaps=sw, note=note, vs=vs, debt=debt or None,
                referee=verdict(p, q), stats={k: st.get(k) for k in ('sharpe', 'beta', 'alpha', 'worst_fall', 'volatility', 'beat_tracker', 'swap_effect', 'twin', 'weeks')})

def pct_signed2(v):  # TEXT(x,"+0.0%;-0.0%"): zero shows as +0.0%
    return ('-' if v < 0 else '+') + f'{r_half(abs(v) * 100, 1):.1f}%'

def make_awards(stats, players, cq):
    rows = stats['rows']
    def pick(k, fn):
        vals = {p: rows[p].get(k) for p in players if rows[p].get(k) is not None}
        return fn(vals, key=lambda p: vals[p]) if vals else 'Too early'
    def regret():  # only someone whose swaps actually cost them money
        vals = {p: rows[p].get('swap_effect') for p in players if rows[p].get('swap_effect') is not None}
        if not vals: return 'Too early'
        p = min(vals, key=lambda p: vals[p])
        return p if vals[p] < -0.0005 else 'Nobody yet'
    return [dict(award='Brains', why='Best Sharpe ratio', winner=pick('sharpe', max)),
            dict(award='Rollercoaster', why='Most volatile', winner=pick('volatility', max)),
            dict(award='Basically an ETF', why='Moves most like the market', winner=pick('market_driven', max)),
            dict(award='Biggest faceplant', why='Worst fall from a high', winner=pick('worst_fall', min)),
            dict(award="Should've left it alone", why='Swaps cost them the most', winner='Too early' if cq == 1 else regret())]
