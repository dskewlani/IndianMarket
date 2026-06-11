# India Market Terminal (Streamlit)

A live market terminal for NSE equities, F&O, and MCX commodities, plus a
red-flag/forensic screener — built with Streamlit, Angel One SmartAPI
(REST + WebSocket), and NSE's public data APIs.

## 1. Install

```bash
pip install -r requirements.txt
```

## 2. Get Angel One SmartAPI credentials

1. Sign up / log in at https://smartapi.angelbroking.com/ (you need an active
   Angel One trading account).
2. Create an app → get your **API Key**.
3. Your **Client ID** is your Angel One login ID (e.g. `A123456`).
4. Enable **TOTP** in the Angel One mobile app: Settings → TOTP → scan the QR
   with an authenticator app, but also save the **base32 secret key** shown —
   that's your `ANGEL_TOTP_SECRET`.
5. Your **Password** is your Angel One trading PIN (4-digit) — check whether
   your account uses the PIN or full password for API login (SmartAPI docs
   specify this; it has changed over time).

## 3. Set credentials as environment variables

```bash
export ANGEL_API_KEY="your_api_key"
export ANGEL_CLIENT_ID="A123456"
export ANGEL_PASSWORD="your_pin"
export ANGEL_TOTP_SECRET="your_base32_totp_secret"
```

(On Windows, use `set` instead of `export`, or add to a `.env` and load it.)

## 4. Run

```bash
streamlit run app.py
```

Then in the sidebar, click **Connect to Angel One**. The first connection
also downloads and caches the instrument master (~30MB JSON, refreshed daily)
which maps trading symbols (e.g. `RELIANCE-EQ`) to the numeric tokens
required by the API and WebSocket feed.

## What works without Angel One login

- **Market overview** (Nifty, Bank Nifty, India VIX) — uses NSE's public API
  via `nsepython`, no login required.
- **Option chain** — also via NSE public API.
- **Red flag screener** — uses NSE corporate announcements & shareholding
  data, no login required.

## What requires Angel One login

- **Watchlist & live ticks** — real-time LTP via WebSocket.
- **Charts** — historical candle data.
- **MCX commodities** — live commodity futures ticks.
- **Portfolio** — your actual holdings & positions (also enables real order
  placement via `angel_client.place_order()`, not wired into the UI by default
  for safety).

## Important notes

- **NSE public APIs are unofficial.** They can rate-limit, block IPs, or
  change response formats without notice. `nsepython` works around some of
  this (cookies/session handling) but expect occasional failures — the app
  is written to degrade gracefully (shows errors instead of crashing).
- **MCX symbols include expiry dates** (e.g. `GOLD25DECFUT`). Use the search
  box on the MCX page to find the exact current contract symbol — these
  change every month/quarter.
- **WebSocket binary tick parsing** in `angel_feed.py` follows Angel One's
  documented SmartStream binary protocol for LTP/Quote modes. If Angel
  updates the protocol, only this parsing function needs updating.
- **This is a personal trading tool, not investment advice.** The red flag
  screener is heuristic (keyword/threshold based) and meant to surface names
  for further manual research — not a definitive fraud signal.
- **Order placement is implemented but not exposed in the UI** — add a form
  on the Portfolio page calling `client.place_order(...)` only once you've
  tested thoroughly, ideally first against Angel One's paper/sandbox if
  available.
- **Rate limits**: SmartAPI has per-second/per-minute limits on REST calls
  (especially historical candles and quotes). The 15s auto-refresh is set
  conservatively; reduce frequency if you hit `429`/rate-limit errors.

## Autotrading (BUY only)

The **Autotrading (BUY only)** page lets you create rules that automatically
place **BUY** orders when a price condition is met. There is no sell/exit
logic anywhere in the codebase by design — you must manage exits manually.

### Rule conditions
- `price_below` — buy when LTP <= target price
- `price_above` — buy on breakout when LTP >= target price
- `pct_drop_from_ref` — "buy the dip": buy when LTP has fallen X% from a reference price
- `pct_rise_from_ref` — "buy momentum": buy when LTP has risen X% from a reference price

### Safety features
- **Dry run mode** (default ON) — simulates orders without sending them to the broker.
- **Daily order cap** (`MAX_ORDERS_PER_DAY`, default 20) and **per-order value cap**
  (`MAX_ORDER_VALUE_INR`, default ₹50,000) — edit in `autotrade.py`.
- Each rule fires **at most once per day** by default.
- All triggers (simulated or real) are logged to `autotrade_log.json`.
- Rules are stored in `autotrade_rules.json` (created automatically).

### How it works
1. Connect to Angel One.
2. Go to **Autotrading (BUY only)**, search for an instrument (equity, ETF,
   F&O, or MCX), set quantity/order type/product type, and define a buy condition.
3. Add the rule. The app subscribes to live ticks for that instrument.
4. Each refresh cycle (and via "Evaluate rules now"), the engine checks live
   LTP against your conditions and places a BUY (or simulates one in dry run).
5. Toggle **Dry run** off only when you're confident — this enables real
   order placement in the background on every refresh, as long as the app
   is running and connected.

**Strongly recommended**: test thoroughly in dry run, with tiny quantities,
during market hours, before disabling dry run.



```
app.py             - Streamlit UI (all pages)
config.py          - credentials, default watchlist, universe lists
angel_client.py    - Angel One SmartAPI REST wrapper (auth, quotes, orders, history)
angel_feed.py      - Angel One SmartAPI WebSocket wrapper (live ticks)
nse_data.py        - NSE public API helpers (indices, option chain, announcements)
red_flags.py       - Red flag screener logic
autotrade.py       - Autotrading engine (BUY orders only)
requirements.txt
.gitignore
```

## Deploying

1. Push this folder to a GitHub repo (the `.gitignore` excludes credential
   files, instrument cache, and autotrade logs/rules — don't commit secrets).
2. On Streamlit Community Cloud (or your own server), set the four
   `ANGEL_*` values as **secrets/environment variables** (never hardcode them
   in `config.py`).
3. Set the entry point to `app.py`.

> Note: live WebSocket connections and background autotrading depend on the
> app process staying alive and the browser tab/session active — behavior on
> free hosting tiers (sleep/idle) may differ from running it on your own
> machine.
