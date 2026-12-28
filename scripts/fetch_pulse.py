import os
import json
import csv
import requests
from datetime import datetime, timezone
import yfinance as yf

# إعداد المجلدات
os.makedirs("data", exist_ok=True)

COUNTRIES = {
    "DZD": {"name": "Algeria", "ticker": "DZD=X", "type": "oil", "breakeven": 80.0},
    "EGP": {"name": "Egypt", "ticker": "EGP=X", "type": "import", "wheat_weight": 0.4},
    "MAD": {"name": "Morocco", "ticker": "MAD=X", "type": "import", "wheat_weight": 0.3},
    "TND": {"name": "Tunisia", "ticker": "TND=X", "type": "import", "wheat_weight": 0.35},
    "LYD": {"name": "Libya", "ticker": "LYD=X", "type": "oil", "breakeven": 75.0},
}

def fetch_yf(ticker):
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period="5d")
        if hist.empty:
            return {"last": None, "change_pct": 0.0}
        closes = hist["Close"].dropna()
        last = float(closes.iloc[-1])
        if len(closes) >= 2:
            prev = float(closes.iloc[-2])
            change = ((last - prev) / prev) * 100.0
        else:
            change = 0.0
        return {"last": round(last, 4), "change_pct": round(change, 2)}
    except Exception as e:
        return {"last": None, "change_pct": 0.0, "error": str(e)}

def fetch_fx_fallback():
    try:
        r = requests.get("https://open.er-api.com/v6/latest/USD", timeout=15).json()
        return r.get("rates", {})
    except Exception:
        return {}

def main():
    now_utc = datetime.now(timezone.utc)
    fallback_rates = fetch_fx_fallback()

    # 1. النبض العالمي اليومي
    brent = fetch_yf("BZ=F")
    gas = fetch_yf("NG=F")
    wheat = fetch_yf("ZW=F")
    corn = fetch_yf("ZC=F")
    dxy = fetch_yf("DX-Y.NYB")
    eurusd = fetch_yf("EURUSD=X")

    brent_val = brent["last"] if brent["last"] is not None else 80.0
    wheat_chg = wheat["change_pct"] if wheat["change_pct"] is not None else 0.0

    # 2. جدول أسعار الصرف ومؤشر الحساسية
    fx_table = []
    for code, meta in COUNTRIES.items():
        yf_fx = fetch_yf(meta["ticker"])
        rate_val = yf_fx["last"]
        if rate_val is None:
            rate_val = round(float(fallback_rates.get(code, 0.0)), 4)
        fx_chg = yf_fx["change_pct"]

        if meta["type"] == "oil":
            buffer_pct = ((brent_val - meta["breakeven"]) / meta["breakeven"]) * 100.0
            if buffer_pct > 0:
                score = "Stable / Fixed-Managed" if code == "DZD" else "Oil-Dependent"
                alert = "Oil Buffer Strong"
                status = "green"
            else:
                score = "Fiscal Pressure"
                alert = "Below Breakeven"
                status = "red"
        else:
            pressure = (wheat_chg * meta["wheat_weight"]) - (fx_chg * 0.5)
            if pressure > 0.3:
                score = "Pressure"
                alert = "Import Cost Escalation"
                status = "red"
            elif pressure > -0.2:
                score = "Moderate"
                alert = "Watch Import Costs"
                status = "amber"
            else:
                score = "Resilient"
                alert = "Trade Stable"
                status = "green"

        fx_table.append({
            "code": code,
            "country": meta["name"],
            "usd_rate": rate_val,
            "change_pct": fx_chg,
            "vulnerability": score,
            "alert": alert,
            "status": status
        })

    # 3. الملخص التنفيذي الآلي
    oil_pos = brent_val > 80.0
    brief = (
        f"Crude at ${round(brent_val, 2)} "
        f"{'supports' if oil_pos else 'pressures'} Algerian and Libyan fiscal buffers (target $78-82), "
        f"while wheat ({wheat_chg:+.2f}%) and USD/DXY at {dxy['last'] or 'N/A'} "
        f"{'maintain subsidy and import pressures' if wheat_chg > 0 else 'ease near-term import pressure'} across Egypt, Tunisia & Morocco."
    )

    payload = {
        "updated_utc": now_utc.isoformat(),
        "global_benchmarks": {
            "brent_crude": brent,
            "natural_gas": gas,
            "cbot_wheat": wheat,
            "cbot_corn": corn,
            "us_dollar_index": dxy,
            "eur_usd": eurusd
        },
        "fx_sensitivity_index": fx_table,
        "executive_brief": brief
    }

    # حفظ JSON
    with open("data/daily_pulse.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    # حفظ سجل تاريخي CSV للرسم البياني لاحقاً
    history_file = "data/history.csv"
    file_exists = os.path.exists(history_file)
    with open(history_file, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["date", "brent", "dxy", "wheat", "wheat_chg", "usd_dzd", "usd_egp", "usd_mad", "usd_tnd", "usd_lyd"])
        fx_map = {item["code"]: item["usd_rate"] for item in fx_table}
        writer.writerow([
            now_utc.strftime("%Y-%m-%d"),
            brent["last"], dxy["last"], wheat["last"], wheat_chg,
            fx_map.get("DZD"), fx_map.get("EGP"), fx_map.get("MAD"), fx_map.get("TND"), fx_map.get("LYD")
        ])

if __name__ == "__main__":
    main()
