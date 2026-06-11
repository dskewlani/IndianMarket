"""
Indian Stock Market Terminal - Streamlit app
Live data via Angel One SmartAPI (REST + WebSocket) and NSE public APIs.

Run:
    export ANGEL_API_KEY=...
    export ANGEL_CLIENT_ID=...
    export ANGEL_PASSWORD=...
    export ANGEL_TOTP_SECRET=...
    streamlit run app.py
"""

import time
from datetime import datetime, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import config
import nse_data
import red_flags
import autotrade
from angel_client import AngelClient
from angel_feed import AngelFeed, EXCHANGE_TYPE

st.set_page_config(page_title="India Market Terminal", layout="wide")

# ----------------------------------------------------------------------
# SESSION STATE / AUTH
# ----------------------------------------------------------------------
if "angel_client" not in st.session_state:
    st.session_state.angel_client = None
if "angel_logged_in" not in st.session_state:
    st.session_state.angel_logged_in = False
if "ticks" not in st.session_state:
    st.session_state.ticks = {}  # token -> latest tick dict
if "feed" not in st.session_state:
    st.session_state.feed = None
if "watchlist" not in st.session_state:
    st.session_state.watchlist = list(config.DEFAULT_WATCHLIST)


def on_tick(tick):
    st.session_state.ticks[tick["token"]] = tick


def login_angel():
    client = AngelClient()
    try:
        client.login()
        client.load_instruments()
        st.session_state.angel_client = client
        st.session_state.angel_logged_in = True

        feed = AngelFeed(
            jwt_token=client.jwt_token,
            api_key=client.api_key,
            client_id=client.client_id,
            feed_token=client.feed_token,
            on_tick=on_tick,
        )
        feed.connect()
        st.session_state.feed = feed
        return True, "Logged in to Angel One."
    except Exception as e:
        return False, str(e)


# ----------------------------------------------------------------------
# SIDEBAR
# ----------------------------------------------------------------------
st.sidebar.title("India Market Terminal")

if not st.session_state.angel_logged_in:
    st.sidebar.warning("Not connected to Angel One.")
    st.sidebar.caption(
        "Set ANGEL_API_KEY, ANGEL_CLIENT_ID, ANGEL_PASSWORD, ANGEL_TOTP_SECRET "
        "as environment variables, then click connect."
    )
    if st.sidebar.button("Connect to Angel One"):
        ok, msg = login_angel()
        if ok:
            st.sidebar.success(msg)
        else:
            st.sidebar.error(f"Login failed: {msg}")
else:
    st.sidebar.success("Connected to Angel One")
    if st.session_state.feed:
        st.sidebar.caption(f"WebSocket connected: {st.session_state.feed.connected}")

page = st.sidebar.radio(
    "Section",
    ["Market overview", "Watchlist & live ticks", "Charts", "Option chain",
     "MCX commodities", "Red flag screener", "Autotrading (BUY only)", "Portfolio"],
)

auto_refresh = st.sidebar.checkbox("Auto-refresh (15s)", value=True)


# ----------------------------------------------------------------------
# PAGE: MARKET OVERVIEW (NSE indices, free public data, no login needed)
# ----------------------------------------------------------------------
if page == "Market overview":
    st.header("Market overview")
    st.caption("Index data via NSE public API (refreshes every 15s)")

    cols = st.columns(len(config.INDEX_SYMBOLS))
    for col, idx_name in zip(cols, config.INDEX_SYMBOLS):
        data = nse_data.get_index_quote(idx_name)
        with col:
            st.metric(idx_name, "—")
            if isinstance(data, dict) and "error" not in data:
                try:
                    last = data.get("last") or data.get("lastPrice")
                    change = data.get("variation") or data.get("change")
                    pchange = data.get("percentChange")
                    st.metric(idx_name, f"{last}", f"{change} ({pchange}%)" if change else None)
                except Exception:
                    st.json(data)
            else:
                st.error(data.get("error", "unavailable"))


# ----------------------------------------------------------------------
# PAGE: WATCHLIST & LIVE TICKS (Angel One websocket)
# ----------------------------------------------------------------------
elif page == "Watchlist & live ticks":
    st.header("Watchlist - live ticks (Angel One WebSocket)")

    if not st.session_state.angel_logged_in:
        st.info("Connect to Angel One in the sidebar to see live ticks.")
    else:
        client: AngelClient = st.session_state.angel_client

        new_symbol = st.text_input("Add symbol (e.g. RELIANCE-EQ)", "")
        c1, c2 = st.columns([1, 5])
        with c1:
            if st.button("Add") and new_symbol:
                st.session_state.watchlist.append(new_symbol.upper())

        # Resolve tokens for watchlist symbols & subscribe
        rows = []
        tokens_to_subscribe = []
        for sym in st.session_state.watchlist:
            ins = client.find_token(sym, exchange="NSE")
            if not ins:
                rows.append({"Symbol": sym, "Token": "not found", "LTP": "-", "Change%": "-"})
                continue
            token = ins["token"]
            tokens_to_subscribe.append(token)
            tick = st.session_state.ticks.get(token, {})
            ltp = tick.get("ltp", "-")
            close = tick.get("close")
            chg_pct = "-"
            if close and isinstance(ltp, (int, float)) and close != 0:
                chg_pct = round((ltp - close) / close * 100, 2)
            rows.append({
                "Symbol": sym, "Token": token, "LTP": ltp, "Change%": chg_pct,
                "Open": tick.get("open", "-"), "High": tick.get("high", "-"),
                "Low": tick.get("low", "-"), "Volume": tick.get("volume_traded", "-"),
            })

        if st.session_state.feed and tokens_to_subscribe:
            st.session_state.feed.subscribe(EXCHANGE_TYPE["NSE_CM"], tokens_to_subscribe, mode=2)

        df = pd.DataFrame(rows)
        st.dataframe(df, use_container_width=True)


# ----------------------------------------------------------------------
# PAGE: CHARTS (historical candles via Angel One)
# ----------------------------------------------------------------------
elif page == "Charts":
    st.header("Charts")

    if not st.session_state.angel_logged_in:
        st.info("Connect to Angel One in the sidebar to load charts.")
    else:
        client: AngelClient = st.session_state.angel_client

        symbol = st.text_input("Trading symbol", "RELIANCE-EQ")
        interval = st.selectbox(
            "Interval",
            ["ONE_MINUTE", "FIVE_MINUTE", "FIFTEEN_MINUTE", "ONE_HOUR", "ONE_DAY"],
            index=2,
        )
        days = st.slider("Days of history", 1, 60, 5)

        if st.button("Load chart"):
            ins = client.find_token(symbol.upper(), exchange="NSE")
            if not ins:
                st.error("Symbol not found in instrument master.")
            else:
                to_date = datetime.now()
                from_date = to_date - timedelta(days=days)
                resp = client.get_candle_data(
                    exchange="NSE",
                    symbol_token=ins["token"],
                    interval=interval,
                    from_date=from_date.strftime("%Y-%m-%d %H:%M"),
                    to_date=to_date.strftime("%Y-%m-%d %H:%M"),
                )
                if not resp.get("status"):
                    st.error(f"Error: {resp}")
                else:
                    candles = resp["data"]
                    df = pd.DataFrame(candles, columns=["time", "open", "high", "low", "close", "volume"])
                    df["time"] = pd.to_datetime(df["time"])

                    fig = go.Figure(data=[go.Candlestick(
                        x=df["time"], open=df["open"], high=df["high"],
                        low=df["low"], close=df["close"], name=symbol,
                    )])
                    fig.update_layout(title=f"{symbol} ({interval})", xaxis_rangeslider_visible=False)
                    st.plotly_chart(fig, use_container_width=True)

                    fig_vol = go.Figure(data=[go.Bar(x=df["time"], y=df["volume"])])
                    fig_vol.update_layout(title="Volume", height=200)
                    st.plotly_chart(fig_vol, use_container_width=True)


# ----------------------------------------------------------------------
# PAGE: OPTION CHAIN (NSE public data)
# ----------------------------------------------------------------------
elif page == "Option chain":
    st.header("Option chain")

    underlying = st.selectbox("Underlying", config.FNO_UNDERLYINGS)
    data = nse_data.get_option_chain(underlying)

    if isinstance(data, dict) and "error" in data:
        st.error(data["error"])
    else:
        try:
            records = data["records"]["data"]
            expiry_dates = data["records"]["expiryDates"]
            expiry = st.selectbox("Expiry", expiry_dates)

            rows = []
            for rec in records:
                if rec.get("expiryDate") != expiry:
                    continue
                strike = rec.get("strikePrice")
                ce = rec.get("CE", {})
                pe = rec.get("PE", {})
                rows.append({
                    "CE OI": ce.get("openInterest"),
                    "CE Chg OI": ce.get("changeinOpenInterest"),
                    "CE Vol": ce.get("totalTradedVolume"),
                    "CE LTP": ce.get("lastPrice"),
                    "CE IV": ce.get("impliedVolatility"),
                    "Strike": strike,
                    "PE IV": pe.get("impliedVolatility"),
                    "PE LTP": pe.get("lastPrice"),
                    "PE Vol": pe.get("totalTradedVolume"),
                    "PE Chg OI": pe.get("changeinOpenInterest"),
                    "PE OI": pe.get("openInterest"),
                })

            df = pd.DataFrame(rows).sort_values("Strike")
            underlying_value = data["records"].get("underlyingValue")
            st.metric(f"{underlying} spot", underlying_value)
            st.dataframe(df, use_container_width=True, height=600)

            # PCR
            total_ce_oi = df["CE OI"].sum()
            total_pe_oi = df["PE OI"].sum()
            pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi else None
            st.metric("Put-Call ratio (OI)", pcr)
        except Exception as e:
            st.error(f"Could not parse option chain: {e}")
            st.json(data)


# ----------------------------------------------------------------------
# PAGE: MCX COMMODITIES
# ----------------------------------------------------------------------
elif page == "MCX commodities":
    st.header("MCX commodities - live ticks")

    if not st.session_state.angel_logged_in:
        st.info("Connect to Angel One in the sidebar to see live MCX ticks.")
    else:
        client: AngelClient = st.session_state.angel_client

        st.caption(
            "Enter exact MCX trading symbols including expiry, e.g. 'GOLD25DECFUT'. "
            "Use the search box to find the correct contract symbol."
        )
        query = st.text_input("Search MCX instrument", "GOLD")
        if query:
            results = client.search_symbols(query, exchange="MCX", limit=15)
            if results:
                opt = st.selectbox(
                    "Select contract",
                    options=results,
                    format_func=lambda r: f"{r['symbol']} (token {r['token']})",
                )
                if st.button("Subscribe"):
                    st.session_state.feed.subscribe(EXCHANGE_TYPE["MCX_FO"], [opt["token"]], mode=2)
                    st.session_state.setdefault("mcx_tokens", []).append((opt["symbol"], opt["token"]))

        for sym, token in st.session_state.get("mcx_tokens", []):
            tick = st.session_state.ticks.get(token, {})
            st.metric(sym, tick.get("ltp", "-"))


# ----------------------------------------------------------------------
# PAGE: RED FLAG SCREENER
# ----------------------------------------------------------------------
elif page == "Red flag screener":
    st.header("Red flag / forensic screener")
    st.caption(
        "Heuristic screener using NSE corporate announcements & shareholding data. "
        "Flags areas for further diligence - not a fraud determination."
    )

    universe = st.multiselect(
        "Universe", config.SCREENER_UNIVERSE, default=config.SCREENER_UNIVERSE
    )

    if st.button("Run screener") and universe:
        with st.spinner("Scanning announcements and shareholding data..."):
            results = red_flags.run_screener(tuple(universe))

        for r in results:
            severity_color = "🔴" if r["score"] >= 40 else ("🟡" if r["score"] >= 15 else "🟢")
            with st.expander(f"{severity_color} {r['symbol']} - Red Flag Score: {r['score']}/100"):
                if r["flags"]:
                    st.dataframe(pd.DataFrame(r["flags"]), use_container_width=True)
                else:
                    st.write("No flags detected from available data.")
                if r["errors"]:
                    for e in r["errors"]:
                        st.caption(f"Note: {e}")


# ----------------------------------------------------------------------
# PAGE: AUTOTRADING (BUY ONLY)
# ----------------------------------------------------------------------
elif page == "Autotrading (BUY only)":
    st.header("Autotrading - BUY orders only")
    st.warning(
        "This module places live BUY orders automatically when conditions are met. "
        "It NEVER places sell/exit orders - exit positions manually in your broker app. "
        "Start with 'Dry run' mode and small quantities. You are solely responsible "
        "for orders placed by automated rules."
    )

    if not st.session_state.angel_logged_in:
        st.info("Connect to Angel One in the sidebar to use autotrading.")
    else:
        client: AngelClient = st.session_state.angel_client

        dry_run = st.toggle("Dry run (simulate only, no real orders)", value=True)
        st.session_state["autotrade_live_mode"] = not dry_run
        st.caption(
            f"Daily order cap: {autotrade.MAX_ORDERS_PER_DAY} | "
            f"Max value per order: Rs.{autotrade.MAX_ORDER_VALUE_INR:,} "
            f"(edit in autotrade.py)"
        )

        st.subheader("Add a buy rule")

        segment = st.selectbox(
            "Segment", ["NSE Equity / ETF", "NFO Future/Option", "MCX Commodity"]
        )
        exchange_map = {
            "NSE Equity / ETF": "NSE",
            "NFO Future/Option": "NFO",
            "MCX Commodity": "MCX",
        }
        exchange = exchange_map[segment]

        symbol_query = st.text_input("Search trading symbol", "")
        selected_ins = None
        if symbol_query:
            results = client.search_symbols(symbol_query, exchange=exchange, limit=15)
            if results:
                selected_ins = st.selectbox(
                    "Select instrument",
                    options=results,
                    format_func=lambda r: f"{r['symbol']} (token {r['token']})",
                )
            else:
                st.warning("No matches found in instrument master.")

        col1, col2 = st.columns(2)
        with col1:
            quantity = st.number_input("Quantity", min_value=1, value=1, step=1)
            ordertype = st.selectbox("Order type", ["MARKET", "LIMIT"])
            limit_price = 0.0
            if ordertype == "LIMIT":
                limit_price = st.number_input("Limit price", min_value=0.0, value=0.0, step=0.05)
        with col2:
            producttype = st.selectbox(
                "Product type",
                ["DELIVERY", "INTRADAY", "MARGIN", "CARRYFORWARD"],
                help="DELIVERY for equity/ETF holdings, CARRYFORWARD for F&O/MCX positions, "
                     "INTRADAY for same-day square-off (you'll need to exit manually).",
            )
            once_per_day = st.checkbox("Trigger at most once per day", value=True)

        st.markdown("**Buy condition**")
        cond_type = st.selectbox(
            "Condition type",
            [
                "price_below (buy if LTP <= target)",
                "price_above (buy on breakout if LTP >= target)",
                "pct_drop_from_ref (buy the dip)",
                "pct_rise_from_ref (buy momentum)",
            ],
        )

        condition = {}
        if cond_type.startswith("price_below"):
            target = st.number_input("Target price (buy when LTP <= this)", min_value=0.0, step=0.05)
            condition = {"type": "price_below", "target_price": target}
        elif cond_type.startswith("price_above"):
            target = st.number_input("Target price (buy when LTP >= this)", min_value=0.0, step=0.05)
            condition = {"type": "price_above", "target_price": target}
        elif cond_type.startswith("pct_drop_from_ref"):
            ref = st.number_input("Reference price", min_value=0.0, step=0.05)
            pct = st.number_input("Drop % to trigger buy", min_value=0.0, value=2.0, step=0.5)
            condition = {"type": "pct_drop_from_ref", "ref_price": ref, "pct": pct}
        else:
            ref = st.number_input("Reference price", min_value=0.0, step=0.05)
            pct = st.number_input("Rise % to trigger buy", min_value=0.0, value=2.0, step=0.5)
            condition = {"type": "pct_rise_from_ref", "ref_price": ref, "pct": pct}

        rule_name = st.text_input("Rule name (optional)", "")

        if st.button("Add rule", type="primary"):
            if not selected_ins:
                st.error("Select an instrument first.")
            else:
                rule = {
                    "name": rule_name or f"{selected_ins['symbol']} buy rule",
                    "tradingsymbol": selected_ins["symbol"],
                    "symboltoken": selected_ins["token"],
                    "exchange": exchange,
                    "quantity": int(quantity),
                    "ordertype": ordertype,
                    "limit_price": limit_price,
                    "producttype": producttype,
                    "once_per_day": once_per_day,
                    "condition": condition,
                }
                autotrade.add_rule(rule)
                st.success(f"Rule added: {rule['name']}")
                st.rerun()

        st.divider()
        st.subheader("Active rules")
        rules = autotrade.load_rules()
        if not rules:
            st.write("No rules configured yet.")
        else:
            for r in rules:
                tick = st.session_state.ticks.get(r["symboltoken"], {})
                ltp = tick.get("ltp", "-")
                cols = st.columns([4, 2, 2, 2, 1])
                cols[0].write(
                    f"**{r['name']}** — {r['tradingsymbol']} ({r['exchange']}) "
                    f"x{r['quantity']} | {r['condition']}"
                )
                cols[1].write(f"LTP: {ltp}")
                cols[2].write("Enabled" if r["enabled"] else "Disabled")
                cols[3].write(f"Last fired: {r.get('last_triggered_date') or '-'}")
                if cols[4].button("Delete", key=f"del_{r['id']}"):
                    autotrade.delete_rule(r["id"])
                    st.rerun()
                toggle = cols[1].checkbox("On", value=r["enabled"], key=f"toggle_{r['id']}")
                if toggle != r["enabled"]:
                    autotrade.toggle_rule(r["id"], toggle)
                    st.rerun()

            # subscribe to all rule tokens grouped by exchange-segment
            seg_map = {"NSE": "NSE_CM", "NFO": "NSE_FO", "MCX": "MCX_FO"}
            by_segment = {}
            for r in rules:
                seg = seg_map.get(r["exchange"], "NSE_CM")
                by_segment.setdefault(seg, []).append(r["symboltoken"])
            if st.session_state.feed:
                for seg, tokens in by_segment.items():
                    st.session_state.feed.subscribe(EXCHANGE_TYPE[seg], tokens, mode=2)

            st.divider()
            st.subheader("Run autotrader (this cycle)")
            if st.button("Evaluate rules now"):
                results = autotrade.run_autotrader_step(
                    client, st.session_state.ticks, dry_run=dry_run
                )
                if results:
                    for entry in results:
                        if entry["status"] == "placed":
                            st.success(f"BUY placed: {entry}")
                        elif entry["status"] == "simulated":
                            st.info(f"Simulated BUY: {entry}")
                        else:
                            st.error(f"{entry['status']}: {entry}")
                else:
                    st.write("No rules triggered this cycle.")

        st.divider()
        st.subheader("Order log")
        log = autotrade.load_log()
        if log:
            st.dataframe(pd.DataFrame(log), use_container_width=True)
        else:
            st.write("No autotrade orders logged yet.")


# ----------------------------------------------------------------------
# PAGE: PORTFOLIO
# ----------------------------------------------------------------------
elif page == "Portfolio":
    st.header("Portfolio & positions")

    if not st.session_state.angel_logged_in:
        st.info("Connect to Angel One in the sidebar to view your portfolio.")
    else:
        client: AngelClient = st.session_state.angel_client

        st.subheader("Holdings")
        holdings = client.get_holdings()
        if holdings.get("status"):
            df = pd.DataFrame(holdings.get("data") or [])
            st.dataframe(df, use_container_width=True)
        else:
            st.error(holdings)

        st.subheader("Positions")
        positions = client.get_positions()
        if positions.get("status"):
            df = pd.DataFrame(positions.get("data") or [])
            st.dataframe(df, use_container_width=True)
        else:
            st.error(positions)


# ----------------------------------------------------------------------
# BACKGROUND AUTOTRADER EVALUATION
# Runs every refresh cycle so rules fire even if you're on another page.
# Defaults to dry_run=True for safety; toggle "Live mode" on the
# Autotrading page to allow real orders (stored in session state).
# ----------------------------------------------------------------------
if st.session_state.angel_logged_in and autotrade.load_rules():
    live_mode = st.session_state.get("autotrade_live_mode", False)
    autotrade.run_autotrader_step(
        st.session_state.angel_client, st.session_state.ticks, dry_run=not live_mode
    )

# ----------------------------------------------------------------------
# AUTO REFRESH
# ----------------------------------------------------------------------
if auto_refresh:
    time.sleep(15)
    st.rerun()
