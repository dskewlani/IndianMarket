"""
Red Flag Screener.

Computes governance/accounting/market-structure red flags per company using
data pulled from NSE (corporate announcements, shareholding pattern, results).

This is a heuristic, rules-based screener intended to highlight names for
further manual diligence - NOT a fraud-detection guarantee.
"""

import streamlit as st
import nse_data

# Keywords in corporate announcement subjects that often indicate trouble
RED_FLAG_KEYWORDS = {
    "High": [
        "resignation of statutory auditor",
        "resignation of auditor",
        "auditor resignation",
        "forensic audit",
        "show cause notice",
        "sebi order",
        "fraud",
        "investigation",
        "search and seizure",
        "resignation of independent director",
        "resignation of cfo",
        "resignation of chief financial officer",
        "resignation of company secretary",
    ],
    "Medium": [
        "delay in submission",
        "postponement",
        "rescheduled",
        "credit rating",
        "downgrade",
        "rating action",
        "related party transaction",
        "qualified opinion",
        "emphasis of matter",
    ],
    "Low": [
        "name change",
        "change of name",
        "change in registered office",
        "shifting of registered office",
    ],
}

SEVERITY_SCORE = {"High": 40, "Medium": 15, "Low": 5}


def scan_announcements(symbol):
    """Scan recent corporate announcements for red-flag keywords."""
    flags = []
    data = nse_data.get_corporate_announcements(symbol)

    if isinstance(data, dict) and "error" in data:
        return flags, data["error"]

    announcements = data if isinstance(data, list) else data.get("data", [])

    for ann in announcements:
        subject = (ann.get("desc") or ann.get("subject") or "").lower()
        for severity, keywords in RED_FLAG_KEYWORDS.items():
            for kw in keywords:
                if kw in subject:
                    flags.append({
                        "company": symbol,
                        "flag": ann.get("desc") or ann.get("subject"),
                        "date": ann.get("an_dt") or ann.get("date", ""),
                        "severity": severity,
                    })
                    break  # one match per announcement is enough

    return flags, None


def check_promoter_pledge(symbol, threshold_pct=50):
    """Flag if promoter pledged shares exceed threshold % of promoter holding."""
    flags = []
    data = nse_data.get_shareholding_pattern(symbol)

    if isinstance(data, dict) and "error" in data:
        return flags, data["error"]

    try:
        # Structure varies; this is a best-effort extraction
        records = data.get("data", []) if isinstance(data, dict) else data
        for rec in records:
            pledge_pct = rec.get("pledgePercentage") or rec.get("promoterPledge")
            if pledge_pct is not None and float(pledge_pct) >= threshold_pct:
                flags.append({
                    "company": symbol,
                    "flag": f"Promoter pledge at {pledge_pct}% of holding",
                    "date": rec.get("date", ""),
                    "severity": "High" if float(pledge_pct) >= 75 else "Medium",
                })
    except Exception:
        pass

    return flags, None


def compute_red_flag_score(flags):
    """Aggregate flags into a 0-100 'red flag index' (capped at 100)."""
    score = sum(SEVERITY_SCORE.get(f["severity"], 0) for f in flags)
    return min(score, 100)


@st.cache_data(ttl=900)
def run_screener(universe):
    """Run the full screener over a list of NSE symbols.

    Returns a list of dicts: {symbol, score, flags: [...]}
    """
    results = []
    for symbol in universe:
        all_flags = []

        ann_flags, err1 = scan_announcements(symbol)
        all_flags.extend(ann_flags)

        pledge_flags, err2 = check_promoter_pledge(symbol)
        all_flags.extend(pledge_flags)

        score = compute_red_flag_score(all_flags)

        results.append({
            "symbol": symbol,
            "score": score,
            "flags": all_flags,
            "errors": [e for e in (err1, err2) if e],
        })

    # sort highest risk first
    results.sort(key=lambda r: r["score"], reverse=True)
    return results
