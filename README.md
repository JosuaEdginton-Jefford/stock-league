# Stock league

A stock-picking league for mates. The app is at **https://josuaej.github.io/stock-league/**. Open it on your phone and add it to your home screen.

Prices update every weeknight at 22:30 UK time in winter (23:30 in summer), after the US market closes. Nobody has to open anything.

## Rules

- £10,000 pretend pot each. Pick 4 to 6 holdings: shares from the major indexes (FTSE 100/250, S&P 500, Nasdaq 100, DAX, CAC 40, AEX, FTSE MIB, IBEX 35, SMI, Hang Seng, ASX 200, TSX 60, Nikkei) or commodities.
- No ETFs, funds or investment trusts.
- Each holding is 5% to 33.33% of the pot when you pick it. Weights add up to 100%, ignoring minus signs.
- If a holding grows past a third, you can keep it at its grown size (the Now column on your report card) but you can't add to it. The same goes for one that shrinks below 5%: you don't have to top it up. There's half a percentage point of leeway, because picks go in the night before.
- Up to 2 swaps a month. Adding or dropping a pick counts as one, so does turning a long into a short. Changing weights is free.
- Shorts get a minus weight. If the price rises far enough to wipe out the stake (and any spare cash behind it), it's margin called at that day's close. If it jumps past that point in one go, the extra is debt, taken out of the pot at the start of the next month. Every month starts again from that month's opening price.
- Spare cash is the ticker CASH, up to 33.33%. It earns nothing and isn't a pick or a swap.
- Swaps are in by 10pm the night before the last day of the month and go through at that day's close. The season starts at the close on 31 Dec.
- Returns are price only, in each share's own currency. No dividends, no exchange rates.

## Running it

**Adding picks.** Open `leagues/2027/picks.csv` on GitHub, tap the pencil, add one row per holding, and tap Commit changes. The app updates within about two minutes.

```
1,Jos,XLON:SHEL,30%
1,Jos,XNAS:TSLA,-20%
1,Jos,CASH,10%
```

Columns are month (1 to 12), player, ticker and weight. Tickers can be `XLON:SHEL` style, Yahoo style (`SHEL.L`, `NVDA`, `SAP.DE`, `7203.T`), a commodity code (GOLD, SILVER, PLATINUM, COPPER, BRENT, NATGAS, WHEAT, COFFEE, COCOA, SUGAR) or CASH.

**New month.** Copy each player's rows, change the month number and make the swaps. Anyone who hasn't messaged keeps their picks: use the Now figures from their report card as the weights, so nothing gets sold. Nothing needs locking: closed months never change.

**Adding a player.** Add their name to `players` in `leagues/2027/settings.json`.

**Updating right now.** Actions tab, Nightly prices, Run workflow.

**Something looks wrong.** The Table screen names any ticker it couldn't price. Red chips show rule breaks, the same checks as the spreadsheet's Referee tab.

## How it works

- `engine/league.py` does the scoring, with the same rules as the Excel workbook. `tests/compare.py` checks it against the workbook (which is quarterly), and `tests/monthly.py` checks the monthly version and the grown-past-the-cap rule.
- `engine/run.py` fetches closing prices from Yahoo Finance with yfinance, scores each league in `leagues/` and writes `docs/data/`.
- `.github/workflows/nightly.yml` runs that every weeknight and publishes `docs/` to GitHub Pages.
- `leagues/test-2026` is the made-up league from the TEST 2026 workbook, run on real 2026 prices, for checking.
