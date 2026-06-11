"""
NSE data helper - uses nsepython to pull data directly from NSE's public site APIs.
Used for: index quotes, option chains, corporate announcements/filings (for red flags),
shareholding pattern, financial results.

Note: NSE's website APIs are unofficial and can rate-limit or change without notice.
This module wraps calls in try/except so the terminal degrades gracefully.
"""

import streamlit as st

try:
    from nsepython import (
        nse_eq,
        nse_get_index_quote,
        nse_optionchain_scrapper,
        nse_fno,
        nsefetch,
    )
except Exception:
    nse_eq = nse_get_index_quote = nse_optionchain_scrapper = nse_fno = nsefetch = None


@st.cache_data(ttl=15)
def get_index_quote(index_name):
    """e.g. 'NIFTY 50', 'NIFTY BANK', 'INDIA VIX'"""
    try:
        return nse_get_index_quote(index_name)
    except Exception as e:
        return {"error": str(e)}


@st.cache_data(ttl=15)
def get_equity_quote(symbol):
    """Full quote for an NSE equity symbol, e.g. 'RELIANCE'"""
    try:
        return nse_eq(symbol)
    except Exception as e:
        return {"error": str(e)}


@st.cache_data(ttl=10)
def get_option_chain(symbol):
    """Option chain for an index/stock, e.g. 'NIFTY', 'BANKNIFTY', 'RELIANCE'"""
    try:
        return nse_optionchain_scrapper(symbol)
    except Exception as e:
        return {"error": str(e)}


@st.cache_data(ttl=300)
def get_corporate_announcements(symbol=None):
    """Recent corporate announcements (used for red-flag detection:
    auditor resignations, board changes, delayed results, etc.)"""
    try:
        url = "https://www.nseindia.com/api/corporate-announcements?index=equities"
        if symbol:
            url += f"&symbol={symbol}"
        return nsefetch(url)
    except Exception as e:
        return {"error": str(e)}


@st.cache_data(ttl=3600)
def get_shareholding_pattern(symbol):
    """Promoter/FII/DII/public holding % - used to detect rising promoter pledge."""
    try:
        url = f"https://www.nseindia.com/api/corporate-share-holdings-master?index=equities&symbol={symbol}"
        return nsefetch(url)
    except Exception as e:
        return {"error": str(e)}


@st.cache_data(ttl=3600)
def get_financial_results(symbol):
    """Latest quarterly results - used to compute CFO vs PAT divergence etc."""
    try:
        url = f"https://www.nseindia.com/api/results-comparision?index={symbol}"
        return nsefetch(url)
    except Exception as e:
        return {"error": str(e)}
