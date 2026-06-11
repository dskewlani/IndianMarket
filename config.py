"""
Configuration for the Indian Market Terminal.

IMPORTANT - SET THESE BEFORE RUNNING:
1. Angel One SmartAPI credentials (https://smartapi.angelbroking.com/)
   - Create an app to get API_KEY
   - You need: Client ID (your Angel One login id), Password/PIN, and TOTP secret
     (enable TOTP in Angel One app under Settings > TOTP, scan QR, save the base32 secret)

2. Set these as environment variables (recommended) or fill in directly below:
   ANGEL_API_KEY
   ANGEL_CLIENT_ID
   ANGEL_PASSWORD
   ANGEL_TOTP_SECRET
"""

import os

ANGEL_API_KEY = os.environ.get("ANGEL_API_KEY", "")
ANGEL_CLIENT_ID = os.environ.get("ANGEL_CLIENT_ID", "")
ANGEL_PASSWORD = os.environ.get("ANGEL_PASSWORD", "")
ANGEL_TOTP_SECRET = os.environ.get("ANGEL_TOTP_SECRET", "")

# Angel One SmartAPI endpoints
SMARTAPI_BASE = "https://apiconnect.angelbroking.com"
WS_FEED_URL = "wss://smartapisocket.angelone.in/smart-stream"

# Instrument master (Angel One publishes this; cached locally)
INSTRUMENT_MASTER_URL = "https://margincalculator.angelone.in/OpenAPI_File/files/OpenAPIScripMaster.json"
INSTRUMENT_CACHE_FILE = "instrument_master.json"

# Default watchlist (NSE trading symbols as used in Angel instrument master, e.g. "RELIANCE-EQ")
DEFAULT_WATCHLIST = [
    "RELIANCE-EQ",
    "TCS-EQ",
    "HDFCBANK-EQ",
    "INFY-EQ",
    "ICICIBANK-EQ",
    "ADANIENT-EQ",
    "ZOMATO-EQ",
    "TATAMOTORS-EQ",
]

# Index symbols (for NSE python index quotes)
INDEX_SYMBOLS = ["NIFTY 50", "NIFTY BANK", "NIFTY MIDCAP 100", "INDIA VIX"]

# F&O underlyings for option chain
FNO_UNDERLYINGS = ["NIFTY", "BANKNIFTY", "RELIANCE", "TCS", "HDFCBANK"]

# MCX symbols (commodity) - Angel One trading symbols, exchange = MCX
MCX_WATCHLIST = ["GOLD", "SILVER", "CRUDEOIL", "NATURALGAS"]

# Red flag screener universe (sample - extend to Nifty 500 as needed)
SCREENER_UNIVERSE = [
    "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK", "ADANIENT",
    "ZOMATO", "TATAMOTORS", "SBIN", "AXISBANK", "BAJFINANCE", "ITC",
]
