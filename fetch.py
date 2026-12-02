"""Download daily OHLCV (split-adjusted, not dividend-adjusted) for the universe."""
import os, time
import pandas as pd
import yfinance as yf
from symbols import SYMBOLS, EXTRA

os.makedirs("data", exist_ok=True)
failed = []
JOBS = [(s, s) for s in SYMBOLS] + list(EXTRA.items())
for s, tk in JOBS:
    df = None
    for attempt in range(4):
        try:
            df = yf.download(tk, start="2019-01-01", interval="1d", auto_adjust=False,
                             actions=False, progress=False, threads=False)
            if df is not None and len(df) > 200:
                break
        except Exception as e:
            print(s, "attempt", attempt, "error", e)
        time.sleep(5 * (attempt + 1))
    if df is None or len(df) <= 200:
        failed.append(s)
        continue
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
    df.index = pd.to_datetime(df.index).strftime("%Y-%m-%d")
    df.index.name = "date"
    df.round(4).to_csv(f"data/{s}.csv")
    print(s, len(df), df.index[-1])
    time.sleep(1)

if failed:
    print("FAILED:", failed)
    raise SystemExit(1 if len(failed) > 5 else 0)
