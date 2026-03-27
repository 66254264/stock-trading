import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from data.data_provider import get_stock_daily

df = get_stock_daily("000001", "20250101", "20251231")
print(f"rows: {len(df)}")
if not df.empty:
    print(df.columns.tolist())
    print(df.tail(3).to_string())
