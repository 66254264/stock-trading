# -*- coding: utf-8 -*-
import sys, os

# Use the directory of this script
base = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, base)

print("Testing data provider...")
try:
    from data.data_provider import get_stock_daily
    df = get_stock_daily("000001", "20250101", "20251231")
    print("Rows:", len(df))
    if not df.empty:
        print("Columns:", list(df.columns))
        print(df.tail(3))
    else:
        print("No data returned")
except Exception as e:
    print("Error:", e)
    import traceback
    traceback.print_exc()
