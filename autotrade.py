"""
Autotrading engine - BUY ORDERS ONLY.

This module deliberately implements ONLY buy-side order placement.
There is no sell/exit/short function anywhere in this file by design,
per user request. Existing positions must be exited manually via your
broker app/terminal.

Supported segments (via Angel One SmartAPI):
- NSE equity (EQ)
- NFO futures & options (FUT/CE/PE)
- ETFs (traded as NSE equity)
- MCX commodities (futures)

Strategy model:
- A "rule" defines: instrument, condition (price/indicator based), order params.
- The engine polls live ticks (from session ticks dict) or LTP via REST,
  evaluates conditions, and fires a BUY order when triggered.
- Each rule fires at most once per day by default (configurable) to avoid
  repeated/runaway buying.
"""

import json
import os
import time
from datetime import datetime, date

import streamlit as st

import config

AUTOTRADE_LOG_FILE = "autotrade_log.json"
AUTOTRADE_RULES_FILE = "autotrade_rules.json"

# Hard safety limits - edit cautiously
MAX_ORDERS_PER_DAY = 20
MAX_ORDER_VALUE_INR = 50000  # per single order, sanity cap


# ----------------------------------------------------------------------
# RULE STORAGE
# ----------------------------------------------------------------------
def load_rules():
    if os.path.exists(AUTOTRADE_RULES_FILE):
        with open(AUTOTRADE_RULES_FILE) as f:
            return json.load(f)
    return []


def save_rules(rules):
    with open(AUTOTRADE_RULES_FILE, "w") as f:
        json.dump(rules, f, indent=2)


def add_rule(rule):
    rules = load_rules()
    rule["id"] = (max([r["id"] for r in rules], default=0)) + 1
    rule["created_at"] = datetime.now().isoformat()
    rule["enabled"] = True
    rule["last_triggered_date"] = None
    rules.append(rule)
    save_rules(rules)
    return rule


def delete_rule(rule_id):
    rules = load_rules()
    rules = [r for r in rules if r["id"] != rule_id]
    save_rules(rules)


def toggle_rule(rule_id, enabled):
    rules = load_rules()
    for r in rules:
        if r["id"] == rule_id:
            r["enabled"] = enabled
    save_rules(rules)


# ----------------------------------------------------------------------
# ORDER LOG
# ----------------------------------------------------------------------
def load_log():
    if os.path.exists(AUTOTRADE_LOG_FILE):
        with open(AUTOTRADE_LOG_FILE) as f:
            return json.load(f)
    return []


def append_log(entry):
    log = load_log()
    log.append(entry)
    with open(AUTOTRADE_LOG_FILE, "w") as f:
        json.dump(log, f, indent=2)


def orders_placed_today():
    today = date.today().isoformat()
    return len([e for e in load_log() if e.get("date", "").startswith(today)])


# ----------------------------------------------------------------------
# CONDITION EVALUATION
# ----------------------------------------------------------------------
def evaluate_condition(rule, ltp):
    """Returns True if the rule's buy condition is currently met.

    Supported condition types:
      - "price_below": buy when LTP <= target_price
      - "price_above": buy when LTP >= target_price (breakout buy)
      - "pct_drop_from_ref": buy when LTP has dropped >= pct% from ref_price (dip buy)
      - "pct_rise_from_ref": buy when LTP has risen >= pct% from ref_price (momentum buy)
    """
    cond = rule["condition"]
    ctype = cond["type"]

    if ltp is None:
        return False

    if ctype == "price_below":
        return ltp <= cond["target_price"]

    if ctype == "price_above":
        return ltp >= cond["target_price"]

    if ctype == "pct_drop_from_ref":
        ref = cond["ref_price"]
        if ref <= 0:
            return False
        drop_pct = (ref - ltp) / ref * 100
        return drop_pct >= cond["pct"]

    if ctype == "pct_rise_from_ref":
        ref = cond["ref_price"]
        if ref <= 0:
            return False
        rise_pct = (ltp - ref) / ref * 100
        return rise_pct >= cond["pct"]

    return False


def already_triggered_today(rule):
    last = rule.get("last_triggered_date")
    if not last:
        return False
    return last == date.today().isoformat()


# ----------------------------------------------------------------------
# ORDER EXECUTION (BUY ONLY)
# ----------------------------------------------------------------------
def build_buy_order_params(rule):
    """Construct SmartAPI order payload. transactiontype is hardcoded BUY."""
    return {
        "variety": "NORMAL",
        "tradingsymbol": rule["tradingsymbol"],
        "symboltoken": rule["symboltoken"],
        "transactiontype": "BUY",  # HARD-CODED - autotrading never sells
        "exchange": rule["exchange"],
        "ordertype": rule.get("ordertype", "MARKET"),
        "producttype": rule.get("producttype", "DELIVERY"),
        "duration": "DAY",
        "quantity": str(rule["quantity"]),
        "price": str(rule.get("limit_price", "0")),
    }


def execute_rule(client, rule, ltp, dry_run=True):
    """Place (or simulate) a BUY order for a triggered rule.

    Returns a log entry dict.
    """
    order_params = build_buy_order_params(rule)
    estimated_value = ltp * rule["quantity"] if ltp else None

    entry = {
        "date": datetime.now().isoformat(),
        "rule_id": rule["id"],
        "rule_name": rule.get("name", ""),
        "tradingsymbol": rule["tradingsymbol"],
        "exchange": rule["exchange"],
        "quantity": rule["quantity"],
        "ltp_at_trigger": ltp,
        "estimated_value": estimated_value,
        "transactiontype": "BUY",
        "dry_run": dry_run,
    }

    # Safety checks
    if estimated_value and estimated_value > MAX_ORDER_VALUE_INR:
        entry["status"] = "blocked"
        entry["reason"] = (
            f"Order value Rs.{estimated_value:.2f} exceeds MAX_ORDER_VALUE_INR "
            f"(Rs.{MAX_ORDER_VALUE_INR}). Adjust quantity or raise the limit in "
            f"autotrade.py."
        )
        append_log(entry)
        return entry

    if orders_placed_today() >= MAX_ORDERS_PER_DAY:
        entry["status"] = "blocked"
        entry["reason"] = f"Daily order limit ({MAX_ORDERS_PER_DAY}) reached."
        append_log(entry)
        return entry

    if dry_run:
        entry["status"] = "simulated"
        entry["reason"] = "Dry run mode - no real order placed."
        append_log(entry)
        return entry

    # LIVE ORDER
    try:
        resp = client.place_order(order_params)
        if resp.get("status"):
            entry["status"] = "placed"
            entry["order_id"] = resp.get("data", {}).get("orderid")
        else:
            entry["status"] = "failed"
            entry["reason"] = json.dumps(resp)
    except Exception as e:
        entry["status"] = "error"
        entry["reason"] = str(e)

    append_log(entry)
    return entry


# ----------------------------------------------------------------------
# MAIN LOOP STEP - call this on each Streamlit refresh cycle
# ----------------------------------------------------------------------
def run_autotrader_step(client, ticks, dry_run=True):
    """Evaluate all enabled rules against latest ticks; execute triggered BUYs.

    ticks: dict of token -> tick dict (from session_state.ticks)
    Returns list of log entries created this step.
    """
    results = []
    rules = load_rules()

    for rule in rules:
        if not rule.get("enabled"):
            continue

        if rule.get("once_per_day", True) and already_triggered_today(rule):
            continue

        tick = ticks.get(rule["symboltoken"])
        ltp = tick.get("ltp") if tick else None

        if evaluate_condition(rule, ltp):
            entry = execute_rule(client, rule, ltp, dry_run=dry_run)
            results.append(entry)

            if entry["status"] in ("placed", "simulated"):
                # mark triggered today so it doesn't fire repeatedly
                all_rules = load_rules()
                for r in all_rules:
                    if r["id"] == rule["id"]:
                        r["last_triggered_date"] = date.today().isoformat()
                save_rules(all_rules)

    return results
