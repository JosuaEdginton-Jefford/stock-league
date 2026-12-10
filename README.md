# Stock league

A stock-picking league for mates. The app is at **https://josuaedginton-jefford.github.io/stock-league/**. Open it on your phone and add it to your home screen.

Prices update every weeknight at 22:30 UK time in winter (23:30 in summer), after the US market closes. Nobody has to open anything.

## Rules

- £10,000 pretend pot each. Pick 4 to 6 holdings: shares from the major indexes (FTSE 100/250, S&P 500, Nasdaq 100, DAX, CAC 40, AEX, FTSE MIB, IBEX 35, SMI, Hang Seng, ASX 200, TSX 60, Nikkei) or commodities.
- No ETFs, funds or investment trusts.
- Each holding is 5% to 33.33% of the pot when you pick it. Weights add up to 100%, ignoring minus signs.
- If a holding grows past a third, you can keep it at its grown size (the Now column on your report card) but you can't add to it. The same goes for one that shrinks below 5%: you don't have to top it up. There's half a percentage point of leeway, because picks go in the night before.
- Up to 2 swaps a month. Adding or dropping a pick counts as one, so does turning a long into a short. Changing weights is free.
- Shorts get a minus weight. If the price rises far enough to wipe out the stake (and any spare cash behind it), it's margin called at that day's close. If it jumps past that point in one go, the extra is debt, taken out of the pot at the start of the next month. Every month starts again from that month's opening price.
- Spare cash is the ticker CASH, up to 33.33%. It earns nothing and isn't a pick or a swap.
- Changes lock at 10pm UK time the night before the month's last trading day, and go through at that day's close. The season starts at the close on 31 Dec. The Team tab shows each deadline.
- Do nothing and your team rolls over as it has grown, like leaving a fantasy team alone. Margin-called shorts drop out.
- Returns are price only, in each share's own currency. No dividends, no exchange rates.

## Picking from your phone

Open the app, tap **Team**, pick your name and choose a PIN the first time. Your current team is already filled in, with each holding at the share it has grown to. Swap, reweight or short what you like, and the app checks the rules as you go. Tap **Lock in**. Nobody else can see your picks until the deadline. Then they're written into `leagues/2027/picks.csv` and show up in the app a few minutes later.

A holding you leave untouched is saved as `keep`. At the change it takes whatever share it has grown to by then, and your typed weights are scaled slightly so everything still adds to 100%. Locking in early doesn't lose you anything.

Forgot your PIN? In Cloudflare: Storage & databases, KV, open the namespace, delete the `pin:2027:<name>` key. The player then sets a new one.

## Running it

**Adding picks by hand.** You can still open `leagues/2027/picks.csv` on GitHub, tap the pencil, add rows and tap Commit changes. The app updates within about two minutes.

```
1,Jos,XLON:SHEL,30%
1,Jos,XNAS:TSLA,-20%
1,Jos,CASH,10%
```

Columns are month (1 to 12), player, ticker and weight. The weight can also be `keep` (hold it at whatever it has grown to). Tickers can be `XLON:SHEL` style, Yahoo style (`SHEL.L`, `NVDA`, `SAP.DE`, `7203.T`), a commodity code (GOLD, SILVER, PLATINUM, COPPER, BRENT, NATGAS, WHEAT, COFFEE, COCOA, SUGAR) or CASH.

**New month.** Nothing to do. Players change their own teams in the app, and anyone who doesn't keeps their team as it has grown.

**Adding a player.** Add their name to `players` in `leagues/2027/settings.json`.

**Updating right now.** Actions tab, Nightly prices, Run workflow.

**Something looks wrong.** The Table screen names any ticker it couldn't price. Red chips show rule breaks, the same checks as the spreadsheet's Referee tab.

## How it works

- `engine/league.py` does the scoring, with the same rules as the Excel workbook. `tests/compare.py` checks it against the workbook (which is quarterly), and `tests/monthly.py` checks the monthly version and the grown-past-the-cap rule.
- `engine/run.py` fetches closing prices from Yahoo Finance with yfinance, scores each league in `leagues/` and writes `docs/data/`.
- `.github/workflows/nightly.yml` runs that every weeknight, and whenever picks change, and publishes `docs/` to GitHub Pages.
- `worker/` is the picks server, a Cloudflare Worker. It keeps PINs and sealed picks, searches Yahoo for tickers, and 5 minutes after each deadline writes the picks into `picks.csv` with a GitHub token (the `GITHUB_TOKEN` secret in Cloudflare, allowed to edit this repo's contents only). Cloudflare redeploys it whenever this repo changes. `docs/config.json` tells the app where it lives.
- `tests/keep.py` checks the `keep` weights and the roll-over.
- `leagues/test-2026` is the made-up league from the TEST 2026 workbook, run on real 2026 prices, for checking.
