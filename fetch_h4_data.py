"""Fetch real XAUUSD H4 bars from MT5 and write to data/historical/XAUUSD_H4.csv."""
import sys
import MetaTrader5 as mt5
import pandas as pd
from datetime import datetime

SYMBOL = "XAUUSD"
TIMEFRAME = mt5.TIMEFRAME_H4
N_BARS = 1000
OUT_PATH = r"E:\C_Drive_Moved_Safe\forex-trading-bot\data\historical\XAUUSD_H4.csv"

if not mt5.initialize():
    print(f"MT5 initialize() failed — error: {mt5.last_error()}")
    print("Make sure MetaTrader 5 terminal is open and logged in.")
    sys.exit(1)

print(f"MT5 connected: {mt5.terminal_info().name}")

rates = mt5.copy_rates_from_pos(SYMBOL, TIMEFRAME, 0, N_BARS)
mt5.shutdown()

if rates is None or len(rates) == 0:
    print(f"No data returned for {SYMBOL} H4 — check symbol name and terminal connection.")
    sys.exit(1)

df = pd.DataFrame(rates)
df["time"] = pd.to_datetime(df["time"], unit="s")
df["date"] = df["time"].dt.strftime("%Y.%m.%d")
df["time_str"] = df["time"].dt.strftime("%H:%M")

out = df[["date", "time_str", "open", "high", "low", "close", "tick_volume"]].copy()
out.columns = ["date", "time", "open", "high", "low", "close", "volume"]

out.to_csv(OUT_PATH, index=False)
print(f"Saved {len(out)} bars to {OUT_PATH}")
print(f"Date range: {out['date'].iloc[0]} to {out['date'].iloc[-1]}")
