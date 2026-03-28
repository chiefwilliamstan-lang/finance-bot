"""
sheets_helper.py
Sends data to Google Sheet via Apps Script Web App.
No credentials file needed.
"""

import requests
import os
from datetime import datetime
import pytz

# Read WEBAPP_URL from environment variable (set on Railway)
# Falls back to a placeholder so the bot gives a clear error message
WEBAPP_URL = os.environ.get("WEBAPP_URL", "")
TIMEZONE   = os.environ.get("TIMEZONE", "Asia/Jakarta")
CURRENCY   = os.environ.get("CURRENCY", "IDR")


def _call(payload: dict) -> dict:
    if not WEBAPP_URL or WEBAPP_URL == "":
        raise Exception("WEBAPP_URL is not set. Add it in Railway → Variables.")
    try:
        resp = requests.post(
            WEBAPP_URL,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=30,
            allow_redirects=True,
        )
        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.Timeout:
        raise Exception("Request timed out. Check your WEBAPP_URL.")
    except requests.exceptions.ConnectionError:
        raise Exception("Cannot reach Google Sheet. Check internet / WEBAPP_URL.")
    except Exception as e:
        raise Exception(f"Web App error: {e}")


def append_transaction(date, description, category, sub_category,
                       txn_type, amount, notes=""):
    result = _call({
        "action":       "append_transaction",
        "date":         date,
        "description":  description,
        "category":     category,
        "sub_category": sub_category,
        "txn_type":     txn_type,
        "amount":       amount,
        "notes":        notes,
    })
    if not result.get("success"):
        raise Exception(result.get("error", "Unknown error"))
    return True


def get_monthly_summary():
    result = _call({"action": "get_summary"})
    if not result.get("success"):
        raise Exception(result.get("error", "Unknown error"))
    return result


def get_today_summary():
    result = _call({"action": "get_today"})
    if not result.get("success"):
        raise Exception(result.get("error", "Unknown error"))
    return result


def get_last_transactions(n=5):
    result = _call({"action": "get_last", "n": n})
    if not result.get("success"):
        raise Exception(result.get("error", "Unknown error"))
    return result.get("transactions", [])


def format_idr(amount: float) -> str:
    return "Rp {:,}".format(int(amount)).replace(",", ".")
