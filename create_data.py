#!/usr/bin/env python3
"""
create_data.py

One-shot cleaner. For each folder data/DATA1, data/DATA2, data/DATA3:
 - loads users, books, orders (CSV / YAML / Parquet heuristics)
 - cleans and normalizes columns
 - parses timestamps into timestamp_parsed
 - computes paid_price (quantity * unit_price; € -> $1.2)
 - computes daily_revenue and spend_by_root
 - writes outputs into data_cleaned/<DATASET>/:
     users_cleaned.csv
     books_cleaned.csv
     orders_cleaned.csv
     daily_revenue.csv
     spend_by_root.csv
     daily_revenue.png
"""
import os, re
from pathlib import Path
from collections import defaultdict, Counter
from itertools import combinations
import pandas as pd
import numpy as np
from dateutil import parser as dateutil_parser
import matplotlib.pyplot as plt
import yaml

EUR_TO_USD = 1.2
DATA_ROOT = Path("data")
OUT_ROOT = Path("data_cleaned")
DATASETS = ["DATA1", "DATA2", "DATA3"]
DROP_EXACT_DUPLICATES = True

def parse_timestamp_flexible(x):
    if pd.isna(x):
        return pd.NaT
    s = str(x).strip()
    if s == "":
        return pd.NaT
    s = s.replace(";", " ").replace("\u200b", "")
    s = s.replace("A.M.", "AM").replace("P.M.", "PM").replace("a.m.", "AM").replace("p.m.", "PM")
    s = s.replace(",", " ")
    s = re.sub(r"(?P<digit>\d)(?P<letter>[A-Za-z])", r"\1 \2", s)
    s = re.sub(r"(?P<letter>[A-Za-z])(?P<digit>\d)", r"\1 \2", s)
    try:
        if re.search(r"\d{4}-\d{2}-\d{2}", s):
            dt = pd.to_datetime(s, errors="coerce")
            if pd.notna(dt):
                return dt
    except Exception:
        pass
    try:
        return pd.to_datetime(dateutil_parser.parse(s, dayfirst=False))
    except Exception:
        try:
            return pd.to_datetime(dateutil_parser.parse(s, dayfirst=True))
        except Exception:
            return pd.NaT

def duckdb_read_parquet_try(path: Path):
    try:
        import duckdb
        return duckdb.read_parquet(str(path)).df()
    except Exception:
        return None

def try_fastparquet_read(path: Path):
    try:
        return pd.read_parquet(path, engine="fastparquet")
    except Exception:
        return None

def read_books_yaml(path: Path):
    with open(path, "r", encoding="utf8") as f:
        data = yaml.safe_load(f)
    return pd.DataFrame(data)

def clean_orders_frame(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.copy()
    # trim whitespace
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].astype(str).str.strip().replace({"": None})
    # quantity numeric
    if "quantity" not in df.columns:
        df["quantity"] = 0
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0).astype(int)
    # unit_price numeric
    if "unit_price_clean" in df.columns:
        df["unit_price_clean"] = pd.to_numeric(df["unit_price_clean"], errors="coerce")
    else:
        if "unit_price" in df.columns:
            df["unit_price_clean"] = pd.to_numeric(
                df["unit_price"].astype(str).str.replace(r"[^0-9.\-]", "", regex=True),
                errors="coerce",
            )
        else:
            df["unit_price_clean"] = np.nan
    # raw text for currency detection
    df["unit_price_raw"] = df.get("unit_price_raw", df.get("unit_price", ""))
    if "currency" not in df.columns:
        df["currency"] = ""
    df["currency"] = df["currency"].fillna("").astype(str)
    # vectorized paid_price with EUR detection
    qty = pd.to_numeric(df["quantity"], errors="coerce").fillna(0).astype(float)
    price = pd.to_numeric(df["unit_price_clean"], errors="coerce").fillna(0.0).astype(float)
    eur_mask = pd.Series(False, index=df.index)
    eur_mask = eur_mask | df["currency"].astype(str).str.upper().str.contains("EUR", na=False)
    eur_mask = eur_mask | df["unit_price_raw"].astype(str).str.contains("€", na=False)
    df["paid_price"] = qty * price * np.where(eur_mask, EUR_TO_USD, 1.0)
    # parse timestamps
    if "timestamp_parsed" in df.columns:
        df["timestamp_parsed"] = pd.to_datetime(df["timestamp_parsed"], errors="coerce")
    else:
        # find timestamp-like column
        ts_col = None
        for cand in ("timestamp", "time", "created_at", "ts"):
            if cand in df.columns:
                ts_col = cand; break
        if ts_col is None:
            for c in df.columns:
                sample = df[c].dropna().astype(str).head(50).tolist()
                if any(re.search(r"\d{4}-\d{2}-\d{2}", s) or re.search(r"\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}", s) or re.search(r"[A-Za-z]{3,}", s) for s in sample):
                    ts_col = c; break
        if ts_col:
            df["timestamp_parsed"] = df[ts_col].apply(parse_timestamp_flexible)
        else:
            df["timestamp_parsed"] = pd.NaT
    df["timestamp_parsed"] = pd.to_datetime(df["timestamp_parsed"], errors="coerce")
    df["date_only"] = df["timestamp_parsed"].dt.date
    df["year"] = df["timestamp_parsed"].dt.year
    df["month"] = df["timestamp_parsed"].dt.month
    df["day"] = df["timestamp_parsed"].dt.day
    if DROP_EXACT_DUPLICATES:
        df = df.drop_duplicates()
    return df

def reconcile_users_df(users_df):
    if users_df is None or users_df.empty:
        return {}, 0
    df = users_df.copy()
    for c in ["name","address","phone","email"]:
        if c in df.columns:
            df[c] = df[c].astype(str).str.strip().replace({"": None})
    if "id" not in df.columns:
        df = df.reset_index().rename(columns={"index": "id"})
    ids = df["id"].astype(str).tolist()
    parent = {i:i for i in ids}
    size = {i:1 for i in ids}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(a,b):
        ra, rb = find(a), find(b)
        if ra == rb: return
        if size[ra] < size[rb]:
            ra, rb = rb, ra
        parent[rb] = ra
        size[ra] += size[rb]
    fields = [c for c in ["name","address","phone","email"] if c in df.columns]
    if fields:
        combo_size = max(1, len(fields)-1)
        key_map = defaultdict(list)
        for _, row in df.iterrows():
            uid = str(row["id"])
            for combo in combinations(fields, combo_size):
                key = tuple((row[c] if pd.notna(row[c]) else "__NONE__") for c in combo)
                key_map[(combo, key)].append(uid)
        for (combo, key), ulist in key_map.items():
            if len(ulist) > 1:
                base = ulist[0]
                for other in ulist[1:]:
                    union(base, other)
    clusters = defaultdict(list)
    for uid in ids:
        clusters[find(uid)].append(uid)
    return clusters, len(clusters)

def parse_author_sets(books_df):
    if books_df is None or books_df.empty:
        return pd.Series(dtype=object), 0
    author_col = next((c for c in books_df.columns if "author" in c.lower()), None)
    def parse_auth(s):
        if pd.isna(s): return frozenset()
        t = re.sub(r"\s+and\s+", ",", str(s), flags=re.IGNORECASE)
        parts = re.split(r',|;|\|', t)
        parts = [p.strip() for p in parts if p.strip()]
        return frozenset(parts)
    aset = books_df[author_col].apply(parse_auth) if author_col else pd.Series([frozenset()]*len(books_df), index=books_df.index)
    return aset, len(set(aset.tolist()))

def process_dataset(name: str):
    src = DATA_ROOT / name
    if not src.exists() or not src.is_dir():
        print("Skipping (not found):", src)
        return
    print("Processing", name, "from", src)
    # find files
    users = pd.DataFrame()
    if (src / "users_cleaned.csv").exists():
        users = pd.read_csv(src / "users_cleaned.csv", dtype=str)
    elif (src / "users.csv").exists():
        users = pd.read_csv(src / "users.csv", dtype=str)
    # books
    books = pd.DataFrame()
    if (src / "books_cleaned.csv").exists():
        books = pd.read_csv(src / "books_cleaned.csv", dtype=str)
    else:
        yaml_path = next(src.glob("*.yaml"), None) or next(src.glob("*.yml"), None)
        if yaml_path:
            try:
                books = read_books_yaml(yaml_path)
            except Exception as e:
                print("Failed read YAML:", e)
        elif (src / "books.csv").exists():
            books = pd.read_csv(src / "books.csv", dtype=str)
    # orders: prefer cleaned CSV, else csv with 'order', else parquet
    orders = pd.DataFrame()
    if (src / "orders_cleaned.csv").exists():
        orders = pd.read_csv(src / "orders_cleaned.csv", dtype=str)
    elif (src / "orders.csv").exists():
        orders = pd.read_csv(src / "orders.csv", dtype=str)
    else:
        # any csv with "order"
        for p in src.glob("*.csv"):
            if "order" in p.name.lower():
                try:
                    orders = pd.read_csv(p, dtype=str)
                    break
                except Exception:
                    continue
        if (orders is None) or (orders is None) or orders.empty:
            pq = next(src.glob("*.parquet"), None)
            if pq:
                df_try = duckdb_read_parquet_try(pq)
                if df_try is not None:
                    orders = df_try
                else:
                    df_try = try_fastparquet_read(pq)
                    if df_try is not None:
                        orders = df_try
                    else:
                        try:
                            orders = pd.read_parquet(pq)
                        except Exception as e:
                            print("Parquet read failed:", e)
    print("Loaded shapes (users, books, orders):", users.shape if not users.empty else users.shape, books.shape if not books.empty else books.shape, orders.shape if not orders.empty else orders.shape)
    # clean orders
    cleaned_orders = clean_orders_frame(orders)
    # daily revenue
    if not cleaned_orders.empty:
        daily = cleaned_orders.groupby("date_only", dropna=True)["paid_price"].sum().reset_index().sort_values("date_only")
    else:
        daily = pd.DataFrame(columns=["date_only","paid_price"])
    # reconcile users
    clusters, n_clusters = reconcile_users_df(users)
    # author sets
    aset_series, n_sets = parse_author_sets(books)
    # spend_by_root
    spend_by_root = pd.DataFrame()
    if not cleaned_orders.empty:
        sp = cleaned_orders.groupby("user_id")["paid_price"].sum().reset_index()
        sp["user_id"] = sp["user_id"].astype(str)
        root_map = {}
        for root, members in clusters.items():
            for m in members:
                root_map[str(m)] = root
        sp["root"] = sp["user_id"].map(lambda x: root_map.get(x, x))
        spend_by_root = sp.groupby("root")["paid_price"].sum().reset_index().sort_values("paid_price", ascending=False)
    # write outputs
    out = OUT_ROOT / name
    out.mkdir(parents=True, exist_ok=True)
    try:
        if not users.empty:
            users.to_csv(out / "users_cleaned.csv", index=False)
        if not books.empty:
            books.to_csv(out / "books_cleaned.csv", index=False)
        if not cleaned_orders.empty:
            cleaned_orders.to_csv(out / "orders_cleaned.csv", index=False)
        daily.to_csv(out / "daily_revenue.csv", index=False)
        if not spend_by_root.empty:
            spend_by_root.to_csv(out / "spend_by_root.csv", index=False)
        # save simple PNG for daily revenue
        if not daily.empty:
            fig, ax = plt.subplots(figsize=(10,3))
            ax.plot(pd.to_datetime(daily["date_only"]), daily["paid_price"], marker="o", linewidth=1)
            ax.set_title(f"Daily revenue — {name}")
            ax.set_ylabel("Revenue (USD)")
            fig.autofmt_xdate()
            fig.tight_layout()
            fig.savefig(out / "daily_revenue.png")
            plt.close(fig)
    except Exception as e:
        print("Write error:", e)
    print("Wrote cleaned outputs to:", out.resolve())

def main():
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    for ds in DATASETS:
        process_dataset(ds)
    print("All done. Check data_cleaned/<DATASET>/ folders.")

if __name__ == "__main__":
    main()
