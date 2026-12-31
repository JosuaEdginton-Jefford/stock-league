"""Nightly job: fetch closing prices from Yahoo Finance, score every league in leagues/, write docs/data/*.json."""
import csv, json, math, os, re, sys, time, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import league as L

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INFO_FILE = os.path.join(ROOT, 'leagues', 'info.json')

def read_picks(path):
    rows = []
    with open(path, newline='') as f:
        for line in csv.reader(l for l in f if l.strip() and not l.lstrip().startswith('#')):
            if line[0].strip().lower() in ('quarter', 'month', 'period'): continue
            q, player, ticker, weight = [x.strip() for x in line[:4]]
            rows.append((int(q), player, ticker, weight))
    return rows

SUFFIX = re.compile(r'[\s,.]+(inc|incorporated|corporation|corp|company|co|ltd|limited|plc|p\.l\.c|s\.?a|se|n\.?v|ag|nv|holdings?|group|& co|&|class [a-c]|ordinary shares?)\.?$', re.I)
def tidy(name, sym):
    """'The Coca-Cola Company' -> 'Coca-Cola', 'Shell plc' -> 'Shell', 'JPMorgan Chase & Co.' -> 'JPMorgan Chase'."""
    if not name: return sym.split('.')[0]
    n = re.sub(r'\s+(Ord|Ordinary)\b.*$', '', name.strip())          # London listings: 'Shell Plc Ord Eur0.07'
    n = re.sub(r'^The\s+', '', n); n = re.sub(r'\s*\(The\)\s*$', '', n)
    for _ in range(4): n = SUFFIX.sub('', n).strip()
    if n.isupper() and len(n) > 4: n = n.title()
    return n or sym.split('.')[0]

def display(v, sym):
    """Prefer Yahoo's long name; fall back to the short one when the long one is a mouthful (LVMH)."""
    long_, short = tidy(v.get('long') or v.get('name'), sym), tidy(v.get('short'), sym) if v.get('short') else None
    if short and len(long_) > 24 and len(short) < len(long_): return short
    return long_

def fetch(symbols, start, end):
    import yfinance as yf
    out = {}
    todo = sorted(set(symbols))
    for attempt in range(3):
        if not todo: break
        try:
            df = yf.download(todo, start=start.isoformat(), end=end.isoformat(), auto_adjust=False, progress=False, threads=True, group_by='column')
        except Exception as e:
            print('download failed:', e); time.sleep(20); continue
        if df is not None and not df.empty:
            close = df['Close']
            if hasattr(close, 'columns'):
                for s in close.columns:
                    col = close[s].dropna()
                    if len(col): out[s] = ([d.date() for d in col.index], [float(x) for x in col.values])
            else:
                col = close.dropna()
                if len(col): out[todo[0]] = ([d.date() for d in col.index], [float(x) for x in col.values])
        todo = [s for s in todo if s not in out]
        if todo: print('retrying', todo); time.sleep(15)
    return out, todo

def fetch_info(symbols, cache):
    import yfinance as yf
    for s in symbols:
        if s in cache and 'long' in cache[s]: continue
        try:
            i = yf.Ticker(s).get_info()
            cache[s] = {'long': i.get('longName'), 'short': i.get('shortName'), 'type': i.get('quoteType', '')}
        except Exception as e:
            print('no info for', s, e)
        time.sleep(1)
    return cache

def clean(x):
    if isinstance(x, float): return None if math.isnan(x) or math.isinf(x) else round(x, 8)
    if isinstance(x, dict): return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [clean(v) for v in x]
    if isinstance(x, dt.date): return x.isoformat()
    return x

def write_entries():
    """docs/data/entries.json: what the pick-entry server needs (players, deadlines, rules). No prices needed."""
    out = {}
    for name in sorted(os.listdir(os.path.join(ROOT, 'leagues'))):
        f = os.path.join(ROOT, 'leagues', name, 'settings.json')
        if not os.path.exists(f): continue
        S = json.load(open(f))
        if not S.get('entries'): continue
        out[name] = dict(title=S['title'], season=S['season'], players=S['players'], period_word=L.periods(S)[2], schedule=L.schedule(S),
                         rules={k: S[k] for k in ('max_weight', 'min_weight', 'min_picks', 'max_picks', 'swaps')},
                         exchange_suffixes=S['exchange_suffixes'], banned=S.get('banned', []), commodities=L.COMMODITIES,
                         pin_from=S.get('pin_from', name), sealed=S.get('sealed', True))
    os.makedirs(os.path.join(ROOT, 'docs', 'data'), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, 'docs', 'data', 'entries.json'), 'w'), indent=1)
    return out

def main():
    today = dt.datetime.utcnow().date()
    entries = write_entries()
    leagues = sorted(d for d in os.listdir(os.path.join(ROOT, 'leagues')) if os.path.isdir(os.path.join(ROOT, 'leagues', d)))
    cache = json.load(open(INFO_FILE)) if os.path.exists(INFO_FILE) else {}
    os.makedirs(os.path.join(ROOT, 'docs', 'data'), exist_ok=True)
    index = []
    for name in leagues:
        folder = os.path.join(ROOT, 'leagues', name)
        S = json.load(open(os.path.join(folder, 'settings.json')))
        picks = read_picks(os.path.join(folder, 'picks.csv'))
        syms = {L.yahoo(t) for _, _, t, _ in picks} - {None}
        syms |= set(S['benchmarks'].values())
        start = min(dt.date(S['season'] - 1, 12, 31), today) - dt.timedelta(20)
        end = min(dt.date(S['season'] + 1, 1, 8), today + dt.timedelta(1))
        prices, missing = fetch(syms, start, end)
        cache = fetch_info(sorted(prices), cache)
        spy = prices.get(S['benchmarks']['S&P 500'])
        as_of = min(spy[0][-1], dt.date(S['season'], 12, 31)) if spy else today
        names = {k: {'name': display(v, k), 'type': v.get('type', '')} for k, v in cache.items()}
        out = L.compute(S, picks, prices, names, as_of, today=min(today, dt.date(S['season'] + 1, 1, 1)))
        out.update(league=name, title=S['title'], generated=dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%MZ'), missing=sorted(missing),
                   rules=S.get('rules', {}), entries=name in entries, pin_from=S.get('pin_from', name), exchange_suffixes=S['exchange_suffixes'], banned=S.get('banned', []),
                   settings={k: S[k] for k in ('pot', 'max_weight', 'min_weight', 'min_picks', 'max_picks', 'swaps', 'savings_rate')})
        path = os.path.join(ROOT, 'docs', 'data', name + '.json')
        if not prices and os.path.exists(path):
            print('no prices at all for', name, '- keeping yesterday\'s file'); old = json.load(open(path)); old['stale'] = True; out = old
        json.dump(clean(out), open(path, 'w'), separators=(',', ':'), allow_nan=False)
        index.append(dict(league=name, title=S['title'], season=S['season'], primary=S.get('primary', False), entries=name in entries))
        print(name, 'as of', as_of, 'missing', missing)
    json.dump(index, open(os.path.join(ROOT, 'docs', 'data', 'index.json'), 'w'), indent=1)
    json.dump(cache, open(INFO_FILE, 'w'), indent=1, sort_keys=True)

if __name__ == '__main__':
    write_entries() if '--entries' in sys.argv else main()
