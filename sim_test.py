"""TEST (shadow) rule, added 2 Dec 2026 - research only, not the live rule.
Same as sim.py but target +10%, time stop 20 bars, 10 positions x 10%.
Based on Ahmad's fixed swing rule (27 Nov 2026). Long only, daily bars.
Signal at close: close >= max(last 100 closes) and close > SMA200.
Entry next open; target +20%, stop -5%; time stop 252 bars; max 5 positions x 20% equity;
ranking by 126-day return; costs 0.1% per side. Usage: python sim.py [data_dir]"""
import sys, os, json, datetime as dt
from zoneinfo import ZoneInfo
import pandas as pd
from symbols import SYMBOLS

DATA = sys.argv[1] if len(sys.argv) > 1 else "data"
START = "2019-11-01"; MAXPOS = 10; W = 0.10; COST = 0.001; TGT = 1.10; STP = 0.95; TSTOP = 20

ny = dt.datetime.now(ZoneInfo("America/New_York"))
today_ny = ny.date().isoformat()
session_done = (ny.hour, ny.minute) >= (16, 15)

px, warn = {}, []
for s in SYMBOLS:
    f = os.path.join(DATA, f"{s}.csv")
    if not os.path.exists(f):
        warn.append(f"{s}: no data file"); continue
    d = pd.read_csv(f, index_col="date").sort_index()
    d = d[~d.index.duplicated(keep="last")]
    d = d[pd.to_datetime(d.index).dayofweek < 5]
    if s == "PLTR": d = d[d.index >= "2020-10-01"]
    if len(d) and d.index[-1] == today_ny and not session_done:
        d = d.iloc[:-1]                                   # drop unfinished session
    r = d["Close"] / d["Close"].shift(1)
    for day, v in r.items():                              # data should be split-adjusted
        if v > 1.8 or v < 0.55: warn.append(f"{s}: suspicious jump {v:.2f}x on {day} (possible unadjusted split)")
    d["sma200"] = d["Close"].rolling(200).mean()
    d["hh100"] = d["Close"].rolling(100).max()
    d["ret126"] = d["Close"] / d["Close"].shift(126) - 1
    d["sig"] = (d["Close"] >= d["hh100"]) & (d["Close"] > d["sma200"]) & d["sma200"].notna()
    px[s] = d

dates = sorted(set().union(*[set(d.index) for d in px.values()]))
dates = [x for x in dates if x >= START]
last_date = dates[-1]
stale = [s for s, d in px.items() if d.index[-1] != last_date]
for s in stale: warn.append(f"{s}: last bar {px[s].index[-1]} (not {last_date})")

cash, pos, queue, trades = 10000.0, {}, [], []
lastclose = {}

def close_pos(s, day, price, why):
    global cash
    p = pos.pop(s)
    cash += p["sh"] * price * (1 - COST)
    trades.append({"sym": s, "entry_date": p["ed"], "entry": p["ep"], "exit_date": day,
                   "exit": price, "why": why,
                   "ret": price * (1 - COST) / (p["ep"] * (1 + COST)) - 1})

for day in dates:
    bars = {s: d.loc[day] for s, d in px.items() if day in d.index}
    # 1) entries from yesterday's queue
    new_today = []
    for s in queue:
        if len(pos) >= MAXPOS: break
        if s in pos or s not in bars: continue
        o = float(bars[s]["Open"])
        equity = cash + sum(p["sh"] * lastclose.get(k, p["ep"]) for k, p in pos.items())
        alloc = min(W * equity, cash)
        if alloc <= 0: break
        sh = alloc / (o * (1 + COST)); cash -= sh * o * (1 + COST)
        pos[s] = {"ed": day, "ep": o, "sh": sh, "stop": o * STP, "tgt": o * TGT, "n": 0}
        new_today.append(s)
    # 2) manage exits
    for s in list(pos):
        if s not in bars: continue
        b, p = bars[s], pos[s]
        o, h, l = float(b["Open"]), float(b["High"]), float(b["Low"])
        if s not in new_today:
            p["n"] += 1
            if p["n"] >= TSTOP: close_pos(s, day, o, "time"); continue
            if o <= p["stop"]: close_pos(s, day, o, "stop-gap"); continue
            if o >= p["tgt"]: close_pos(s, day, o, "target-gap"); continue
        if l <= p["stop"]: close_pos(s, day, p["stop"], "stop")
        elif h >= p["tgt"]: close_pos(s, day, p["tgt"], "target")
    for s, b in bars.items(): lastclose[s] = float(b["Close"])
    # 3) queue today's signals, ranked by 126-day return
    sigs = [(float(b["ret126"]) if pd.notna(b["ret126"]) else -9, s)
            for s, b in bars.items() if bool(b["sig"]) and s not in pos]
    queue = [s for _, s in sorted(sigs, reverse=True)]

free = MAXPOS - len(pos)
fresh = [s for s in queue if px[s].index[-1] == last_date]
fits, extra = fresh[:free], fresh[free:]
near = []
for s, d in px.items():
    if d.index[-1] != last_date or s in fresh or s in pos: continue
    b = d.iloc[-1]
    if pd.notna(b["sma200"]) and b["Close"] > b["sma200"] and b["Close"] >= 0.98 * b["hh100"]:
        near.append((float(b["Close"] / b["hh100"] - 1), s, float(b["Close"]), float(b["hh100"])))
near.sort(reverse=True)

wins = sum(t["ret"] > 0 for t in trades)
equity = cash + sum(p["sh"] * lastclose[k] for k, p in pos.items())
out = {
    "last_close_date": last_date,
    "fresh_signals_fit": [{"sym": s, "close": lastclose[s], "stop_dist": round(lastclose[s] * 0.05, 2),
                           "target_dist": round(lastclose[s] * 0.10, 2),
                           "ret126": round(float(px[s].iloc[-1]["ret126"]) * 100, 1)} for s in fits],
    "fresh_signals_no_slot": extra,
    "free_slots": free,
    "holdings": [{"sym": s, "entry_date": p["ed"], "entry": round(p["ep"], 2), "stop": round(p["stop"], 2),
                  "target": round(p["tgt"], 2), "last_close": lastclose[s],
                  "pl_pct": round((lastclose[s] / p["ep"] - 1) * 100, 1), "bars_held": p["n"]}
                 for s, p in sorted(pos.items(), key=lambda kv: kv[1]["ed"])],
    "near_trigger": [{"sym": s, "close": c, "hh100": round(h, 2), "gap_pct": round(g * 100, 2)} for g, s, c, h in near],
    "backtest": {"trades": len(trades), "win_rate_pct": round(100 * wins / max(1, len(trades)), 1),
                 "equity_multiple": round(equity / 10000, 2)},
    "recent_exits": trades[-5:],
    "warnings": warn,
}
json.dump(out, open("report_test.json", "w"), indent=1, default=str)
print(json.dumps(out, indent=1, default=str))
