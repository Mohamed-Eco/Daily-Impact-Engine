import os
import json
import csv
import requests
from datetime import datetime, timezone
import yfinance as yf

os.makedirs("data", exist_ok=True)

COUNTRIES = {
    "DZD": {"name": "Algeria", "ticker": "DZD=X", "type": "oil", "breakeven": 80.0},
    "EGP": {"name": "Egypt", "ticker": "EGP=X", "type": "import", "wheat_weight": 0.4},
    "MAD": {"name": "Morocco", "ticker": "MAD=X", "type": "import", "wheat_weight": 0.3},
    "TND": {"name": "Tunisia", "ticker": "TND=X", "type": "import", "wheat_weight": 0.35},
    "LYD": {"name": "Libya", "ticker": "LYD=X", "type": "oil", "breakeven": 75.0},
}

def fetch_yf(ticker, period="5d"):
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period=period)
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

def fetch_series(ticker, period="45d"):
    try:
        hist = yf.Ticker(ticker).history(period=period)
        if hist.empty:
            return {}
        closes = hist["Close"].dropna()
        return {idx.strftime("%Y-%m-%d"): round(float(val), 4) for idx, val in closes.items()}
    except Exception:
        return {}

def fetch_fx_fallback():
    try:
        r = requests.get("https://open.er-api.com/v6/latest/USD", timeout=15).json()
        return r.get("rates", {})
    except Exception:
        return {}

def build_history(brent_val, dxy_val, wheat_val, fx_map, today_str):
    brent_s = fetch_series("BZ=F")
    dxy_s = fetch_series("DX-Y.NYB")
    wheat_s = fetch_series("ZW=F")
    dzd_s = fetch_series("DZD=X")
    egp_s = fetch_series("EGP=X")
    mad_s = fetch_series("MAD=X")
    tnd_s = fetch_series("TND=X")
    lyd_s = fetch_series("LYD=X")

    all_dates = sorted(set(brent_s.keys()) | set(dzd_s.keys()) | set(egp_s.keys()))
    all_dates = all_dates[-35:] # آخر 35 جلسة تداول

    if today_str not in all_dates:
        all_dates.append(today_str)

    rows = []
    prev_wheat = None
    for d in all_dates:
        b = brent_val if d == today_str else brent_s.get(d)
        x = dxy_val if d == today_str else dxy_s.get(d)
        w = wheat_val if d == today_str else wheat_s.get(d)

        dzd = fx_map.get("DZD") if d == today_str else dzd_s.get(d)
        egp = fx_map.get("EGP") if d == today_str else egp_s.get(d)
        mad = fx_map.get("MAD") if d == today_str else mad_s.get(d)
        tnd = fx_map.get("TND") if d == today_str else tnd_s.get(d)
        lyd = fx_map.get("LYD") if d == today_str else lyd_s.get(d)

        if w is not None and prev_wheat is not None and prev_wheat != 0:
            w_chg = round(((w - prev_wheat) / prev_wheat) * 100.0, 2)
        else:
            w_chg = 0.0
        if w is not None:
            prev_wheat = w

        rows.append([
            d, b, x, w, w_chg,
            round(dzd, 4) if dzd else None,
            round(egp, 4) if egp else None,
            round(mad, 4) if mad else None,
            round(tnd, 4) if tnd else None,
            round(lyd, 4) if lyd else None,
        ])
    return rows

def main():
    now_utc = datetime.now(timezone.utc)
    today_str = now_utc.strftime("%Y-%m-%d")
    fallback_rates = fetch_fx_fallback()

    brent = fetch_yf("BZ=F")
    gas = fetch_yf("NG=F")
    wheat = fetch_yf("ZW=F")
    corn = fetch_yf("ZC=F")
    dxy = fetch_yf("DX-Y.NYB")
    eurusd = fetch_yf("EURUSD=X")

    brent_val = brent["last"] if brent["last"] is not None else 80.0
    dxy_val = dxy["last"]
    wheat_val = wheat["last"]
    wheat_chg = wheat["change_pct"] if wheat["change_pct"] is not None else 0.0

    fx_table = []
    live_fx_map = {}
    for code, meta in COUNTRIES.items():
        yf_fx = fetch_yf(meta["ticker"])
        rate_val = yf_fx["last"]
        if rate_val is None:
            rate_val = round(float(fallback_rates.get(code, 0.0)), 4)
        live_fx_map[code] = rate_val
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

    with open("data/daily_pulse.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    # بناء وكتابة history.csv بالبيانات التاريخية الكاملة بدون تكرار
    hist_rows = build_history(brent_val, dxy_val, wheat_val, live_fx_map, today_str)
    with open("data/history.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "brent", "dxy", "wheat", "wheat_chg", "usd_dzd", "usd_egp", "usd_mad", "usd_tnd", "usd_lyd"])
        writer.writerows(hist_rows)

if __name__ == "__main__":
    main()

