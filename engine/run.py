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

def tidy(name, sym):
    if not name: return sym.split('.')[0]
    n = re.sub(r'[,.]?\s+(Inc|Incorporated|Corporation|Corp|Company|Co|Ltd|Limited|plc|PLC|Plc|S\.?A|SE|N\.?V|AG|Holdings?|Group|Class [A-C])\.?$', '', name.strip())
    n = re.sub(r'[,.]?\s+(Inc|Corporation|Corp|plc|PLC|Plc|Holdings|Group)\.?$', '', n)
    return n.title() if n.isupper() and len(n) > 4 else n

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
        if s in cache: continue
        try:
            i = yf.Ticker(s).get_info()
            cache[s] = {'name': tidy(i.get('shortName') or i.get('longName'), s), 'type': i.get('quoteType', '')}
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

def main():
    today = dt.datetime.utcnow().date()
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
        out = L.compute(S, picks, prices, cache, as_of, today=min(today, dt.date(S['season'] + 1, 1, 1)))
        out.update(league=name, title=S['title'], generated=dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%MZ'), missing=sorted(missing),
                   rules=S.get('rules', {}), settings={k: S[k] for k in ('pot', 'max_weight', 'min_weight', 'min_picks', 'max_picks', 'swaps', 'savings_rate')})
        path = os.path.join(ROOT, 'docs', 'data', name + '.json')
        if not prices and os.path.exists(path):
            print('no prices at all for', name, '- keeping yesterday\'s file'); old = json.load(open(path)); old['stale'] = True; out = old
        json.dump(clean(out), open(path, 'w'), separators=(',', ':'), allow_nan=False)
        index.append(dict(league=name, title=S['title'], season=S['season'], primary=S.get('primary', False)))
        print(name, 'as of', as_of, 'missing', missing)
    json.dump(index, open(os.path.join(ROOT, 'docs', 'data', 'index.json'), 'w'), indent=1)
    json.dump(cache, open(INFO_FILE, 'w'), indent=1, sort_keys=True)

if __name__ == '__main__':
    main()
