"""
Angel One SmartAPI client wrapper.

Handles:
- Login (TOTP based)
- Instrument master download/cache (needed to map trading symbols -> tokens)
- REST quote fetching (LTP, full market data)
- Order placement (optional, for trading)
- Historical candle data
"""

import json
import os
import time
import requests
import pyotp

import config


class AngelClient:
    def __init__(self):
        self.api_key = config.ANGEL_API_KEY
        self.client_id = config.ANGEL_CLIENT_ID
        self.password = config.ANGEL_PASSWORD
        self.totp_secret = config.ANGEL_TOTP_SECRET

        self.jwt_token = None
        self.refresh_token = None
        self.feed_token = None
        self.session = requests.Session()
        self.instruments = None  # list of dicts from instrument master

    # ------------------------------------------------------------------
    # AUTH
    # ------------------------------------------------------------------
    def login(self):
        if not all([self.api_key, self.client_id, self.password, self.totp_secret]):
            raise RuntimeError(
                "Angel One credentials missing. Set ANGEL_API_KEY, ANGEL_CLIENT_ID, "
                "ANGEL_PASSWORD, ANGEL_TOTP_SECRET as environment variables."
            )

        totp = pyotp.TOTP(self.totp_secret).now()

        url = f"{config.SMARTAPI_BASE}/rest/auth/angelbroking/user/v1/loginByPassword"
        headers = self._headers(public=True)
        payload = {
            "clientcode": self.client_id,
            "password": self.password,
            "totp": totp,
        }

        resp = self.session.post(url, headers=headers, json=payload, timeout=10)
        data = resp.json()

        if not data.get("status"):
            raise RuntimeError(f"Angel One login failed: {data}")

        self.jwt_token = data["data"]["jwtToken"]
        self.refresh_token = data["data"]["refreshToken"]
        self.feed_token = data["data"]["feedToken"]
        return data

    def _headers(self, public=False):
        h = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-UserType": "USER",
            "X-SourceID": "WEB",
            "X-ClientLocalIP": "127.0.0.1",
            "X-ClientPublicIP": "127.0.0.1",
            "X-MACAddress": "00:00:00:00:00:00",
            "X-PrivateKey": self.api_key,
        }
        if not public and self.jwt_token:
            h["Authorization"] = f"Bearer {self.jwt_token}"
        return h

    # ------------------------------------------------------------------
    # INSTRUMENT MASTER (token lookup)
    # ------------------------------------------------------------------
    def load_instruments(self, force_refresh=False):
        """Download (and cache) the full instrument list. ~30MB JSON."""
        if not force_refresh and os.path.exists(config.INSTRUMENT_CACHE_FILE):
            age = time.time() - os.path.getmtime(config.INSTRUMENT_CACHE_FILE)
            if age < 24 * 3600:  # cache for a day
                with open(config.INSTRUMENT_CACHE_FILE) as f:
                    self.instruments = json.load(f)
                return self.instruments

        resp = requests.get(config.INSTRUMENT_MASTER_URL, timeout=60)
        resp.raise_for_status()
        self.instruments = resp.json()
        with open(config.INSTRUMENT_CACHE_FILE, "w") as f:
            json.dump(self.instruments, f)
        return self.instruments

    def find_token(self, trading_symbol, exchange="NSE"):
        """Find instrument token for a given trading symbol + exchange.

        trading_symbol examples: 'RELIANCE-EQ', 'NIFTY28DEC23FUT', 'GOLD25DECFUT'
        exchange: NSE, BSE, NFO, MCX, CDS
        """
        if self.instruments is None:
            self.load_instruments()

        for ins in self.instruments:
            if ins.get("exch_seg") == exchange and ins.get("symbol") == trading_symbol:
                return ins
        return None

    def search_symbols(self, query, exchange=None, limit=20):
        """Fuzzy search instrument master by name/symbol substring."""
        if self.instruments is None:
            self.load_instruments()

        q = query.upper()
        results = []
        for ins in self.instruments:
            if exchange and ins.get("exch_seg") != exchange:
                continue
            if q in ins.get("symbol", "").upper() or q in ins.get("name", "").upper():
                results.append(ins)
                if len(results) >= limit:
                    break
        return results

    # ------------------------------------------------------------------
    # QUOTES (REST)
    # ------------------------------------------------------------------
    def get_ltp(self, exchange, trading_symbol, symbol_token):
        url = f"{config.SMARTAPI_BASE}/rest/secure/angelbroking/order/v1/getLtpData"
        payload = {
            "exchange": exchange,
            "tradingsymbol": trading_symbol,
            "symboltoken": symbol_token,
        }
        resp = self.session.post(url, headers=self._headers(), json=payload, timeout=10)
        return resp.json()

    def get_quote_full(self, exchange, tokens):
        """Bulk full market data quote. tokens = list of symbol tokens (strings)."""
        url = f"{config.SMARTAPI_BASE}/rest/secure/angelbroking/market/v1/quote/"
        payload = {
            "mode": "FULL",
            "exchangeTokens": {exchange: tokens},
        }
        resp = self.session.post(url, headers=self._headers(), json=payload, timeout=10)
        return resp.json()

    # ------------------------------------------------------------------
    # HISTORICAL CANDLES
    # ------------------------------------------------------------------
    def get_candle_data(self, exchange, symbol_token, interval, from_date, to_date):
        """interval: ONE_MINUTE, FIVE_MINUTE, FIFTEEN_MINUTE, ONE_HOUR, ONE_DAY
        from_date/to_date format: 'YYYY-MM-DD HH:MM'
        """
        url = f"{config.SMARTAPI_BASE}/rest/secure/angelbroking/historical/v1/getCandleData"
        payload = {
            "exchange": exchange,
            "symboltoken": symbol_token,
            "interval": interval,
            "fromdate": from_date,
            "todate": to_date,
        }
        resp = self.session.post(url, headers=self._headers(), json=payload, timeout=15)
        return resp.json()

    # ------------------------------------------------------------------
    # ORDER PLACEMENT (optional - real trading)
    # ------------------------------------------------------------------
    def place_order(self, order_params):
        """order_params dict per SmartAPI spec, e.g.:
        {
          "variety": "NORMAL",
          "tradingsymbol": "RELIANCE-EQ",
          "symboltoken": "2885",
          "transactiontype": "BUY",
          "exchange": "NSE",
          "ordertype": "MARKET",
          "producttype": "INTRADAY",
          "duration": "DAY",
          "quantity": "1"
        }
        """
        url = f"{config.SMARTAPI_BASE}/rest/secure/angelbroking/order/v1/placeOrder"
        resp = self.session.post(url, headers=self._headers(), json=order_params, timeout=10)
        return resp.json()

    def get_positions(self):
        url = f"{config.SMARTAPI_BASE}/rest/secure/angelbroking/order/v1/getPosition"
        resp = self.session.get(url, headers=self._headers(), timeout=10)
        return resp.json()

    def get_holdings(self):
        url = f"{config.SMARTAPI_BASE}/rest/secure/angelbroking/portfolio/v1/getHolding"
        resp = self.session.get(url, headers=self._headers(), timeout=10)
        return resp.json()
