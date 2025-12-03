#!/usr/bin/env python3
"""
dashboard.py

Streamlit dashboard reading cleaned outputs from data_cleaned/<DATASET>/.

This version forces join keys to string to avoid pandas merge dtype errors
(e.g. Int64 vs object).
"""
import re
from pathlib import Path
from collections import defaultdict, Counter
from itertools import combinations

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px

DATA_CLEANED_ROOT = Path("data_cleaned")
st.set_page_config(page_title="Book Sales Dashboard (cleaned)", layout="wide")
st.title("Book Sales — Dashboard (reads data_cleaned)")

def list_datasets(root=DATA_CLEANED_ROOT):
    if not root.exists():
        return []
    return sorted([p.name for p in root.iterdir() if p.is_dir() and p.name.upper().startswith("DATA")])

def safe_read_csv(p: Path):
    try:
        return pd.read_csv(p, dtype=str)
    except Exception:
        return pd.DataFrame()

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

def reconcile_users_df(users_df):
    """Cluster users assuming at most one field changed (name/address/phone/email)."""
    if users_df is None or users_df.empty:
        return {}, 0
    df = users_df.copy()
    for c in ["name","address","phone","email"]:
        if c in df.columns:
            df[c] = df[c].astype(str).str.strip().replace({"": None})
    if "id" not in df.columns:
        df = df.reset_index().rename(columns={"index":"id"})
    # cast ids to strings (important)
    df["id"] = df["id"].astype(str)
    ids = df["id"].tolist()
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
        for (combo,key), ulist in key_map.items():
            if len(ulist) > 1:
                base = ulist[0]
                for other in ulist[1:]:
                    union(base, other)
    clusters = defaultdict(list)
    for uid in ids:
        clusters[find(uid)].append(uid)
    return clusters, len(clusters)

# --- UI and data loading ---
datasets = list_datasets()
if not datasets:
    st.error("No cleaned datasets found in data_cleaned/. Run create_data.py first.")
    st.stop()

dataset = st.sidebar.selectbox("Choose dataset (from data_cleaned)", options=datasets, index=0)
base = DATA_CLEANED_ROOT / dataset
st.sidebar.write(f"Reading from: {base}")

users = safe_read_csv(base / "users_cleaned.csv") if (base / "users_cleaned.csv").exists() else pd.DataFrame()
books = safe_read_csv(base / "books_cleaned.csv") if (base / "books_cleaned.csv").exists() else pd.DataFrame()
orders = safe_read_csv(base / "orders_cleaned.csv") if (base / "orders_cleaned.csv").exists() else pd.DataFrame()
daily = safe_read_csv(base / "daily_revenue.csv") if (base / "daily_revenue.csv").exists() else pd.DataFrame()
spend_by_root = safe_read_csv(base / "spend_by_root.csv") if (base / "spend_by_root.csv").exists() else pd.DataFrame()

# Normalize types for join keys (force strings) — AVOID merge dtype errors
if not orders.empty:
    if "book_id" in orders.columns:
        orders["book_id"] = orders["book_id"].astype(str)
    if "user_id" in orders.columns:
        orders["user_id"] = orders["user_id"].astype(str)
    if "quantity" in orders.columns:
        orders["quantity"] = pd.to_numeric(orders["quantity"], errors="coerce").fillna(0).astype(int)
    if "paid_price" in orders.columns:
        orders["paid_price"] = pd.to_numeric(orders["paid_price"], errors="coerce").fillna(0.0)
if not books.empty:
    # find id column - standardize to 'id' and make it string
    books_cols = [c for c in books.columns]
    id_col = next((c for c in books_cols if c.lower().strip(":").strip()=="id" or c.lower()=="id"), books_cols[0] if books_cols else None)
    if id_col:
        books = books.rename(columns={id_col: "id"})
    if "id" in books.columns:
        books["id"] = books["id"].astype(str)

# daily numeric conversion
if not daily.empty and "paid_price" in daily.columns:
    daily["paid_price"] = pd.to_numeric(daily["paid_price"], errors="coerce").fillna(0.0)

# reconcile users (force id strings)
clusters, n_clusters = reconcile_users_df(users)
aset_series, n_sets = parse_author_sets(books)

# --- compute top5, most popular authors and best buyer ---
# Top 5 days
top5 = pd.DataFrame()
if not daily.empty:
    top5 = daily.sort_values("paid_price", ascending=False).head(5)
    top5["date_str"] = top5["date_only"].apply(lambda x: pd.to_datetime(str(x)).strftime("%Y-%m-%d") if str(x).strip()!="" else "")

# Most popular authors (sold count)
most_popular = []
most_popular_count = 0
popular_error = None
if (not books.empty) and (not orders.empty):
    try:
        # ensure book ids are strings in both frames
        if "book_id" in orders.columns:
            orders["book_id"] = orders["book_id"].astype(str)
        if "id" in books.columns:
            books["id"] = books["id"].astype(str)
        sold = orders.groupby("book_id")["quantity"].sum().reset_index().rename(columns={"quantity":"sold_count"})
        # merge on string keys
        merged = books.merge(sold, how="left", left_on="id", right_on="book_id")
        merged["sold_count"] = merged["sold_count"].fillna(0).astype(int)
        aset_local, _ = parse_author_sets(books)
        merged["author_set"] = aset_local.values
        indiv = Counter()
        for _, rr in merged.iterrows():
            for a in rr["author_set"]:
                indiv[a] += int(rr["sold_count"])
        if len(indiv) > 0:
            topcount = indiv.most_common(1)[0][1]
            most_popular = [a for a,s in indiv.items() if s==topcount]
            most_popular_count = topcount
    except Exception as e:
        popular_error = str(e)

# Best buyer (aliases)
best_buyers = []
best_spend = 0.0
if not spend_by_root.empty and "paid_price" in spend_by_root.columns:
    try:
        spend_by_root["paid_price"] = pd.to_numeric(spend_by_root["paid_price"], errors="coerce").fillna(0.0)
        spend_by_root = spend_by_root.sort_values("paid_price", ascending=False)
        if not spend_by_root.empty:
            top = spend_by_root.iloc[0]
            root = str(top["root"])
            best_spend = float(top["paid_price"])
            best_buyers = clusters.get(root, [root])
    except Exception:
        # fallback: compute from cleaned orders
        try:
            if not orders.empty:
                sp = orders.groupby("user_id")["paid_price"].sum().reset_index()
                sp["user_id"] = sp["user_id"].astype(str)
                # map to clusters: ensure cluster keys are strings
                root_map = {}
                for root, members in clusters.items():
                    for m in members:
                        root_map[str(m)] = root
                sp["root"] = sp["user_id"].map(lambda x: root_map.get(x, x))
                sproot = sp.groupby("root")["paid_price"].sum().reset_index().sort_values("paid_price", ascending=False)
                if not sproot.empty:
                    best_spend = float(sproot.iloc[0]["paid_price"])
                    root = str(sproot.iloc[0]["root"])
                    best_buyers = clusters.get(root, [root])
        except Exception:
            pass

# --- UI layout ---
tabs = st.tabs(["Overview","Authors","Customers"])
with tabs[0]:
    st.header("Overview")
    c1, c2, c3, c4 = st.columns([3,1,1,2])
    with c1:
        st.subheader("Top 5 days by revenue (YYYY-MM-dd)")
        if top5.empty:
            st.write("No daily revenue data.")
        else:
            for _, r in top5.iterrows():
                st.write(f"**{r['date_str']}** — ${float(r['paid_price']):,.2f}")
    with c2:
        st.subheader("Unique users")
        st.metric("Estimated real users", f"{n_clusters}")
    with c3:
        st.subheader("Unique author sets")
        st.metric("Author sets", f"{n_sets}")
    with c4:
        st.subheader("Most popular author(s)")
        if popular_error:
            st.error(f"Failed to compute most popular authors: {popular_error}")
        elif most_popular:
            st.write(", ".join(most_popular))
            st.write(f"Sold count: {most_popular_count}")
        else:
            st.write("No data")
    st.subheader("Daily revenue")
    if not daily.empty:
        fig = px.line(daily.sort_values("date_only"), x="date_only", y="paid_price", labels={"date_only":"Date","paid_price":"Revenue (USD)"})
        fig.update_traces(mode="lines+markers")
        st.plotly_chart(fig, use_container_width=True)
        st.download_button("Download daily revenue CSV", data=daily.to_csv(index=False), file_name=f"{dataset}_daily_revenue.csv")
    else:
        st.info("No daily revenue data to plot")

with tabs[1]:
    st.header("Authors")
    if books.empty:
        st.warning("No books data")
    else:
        aset_series, n_sets = parse_author_sets(books)
        st.subheader("Unique author sets")
        st.write(n_sets)
        st.subheader("Sample author sets")
        s = aset_series.apply(lambda x: " | ".join(sorted(list(x))))
        counts = s.value_counts().reset_index().rename(columns={"index":"author_set", 0:"count"})
        st.dataframe(counts.head(200))

with tabs[2]:
    st.header("Customers")
    st.subheader("Reconciled unique users (clusters)")
    st.write("Estimated real users:", n_clusters)
    st.subheader("Top customer (aliases list)")
    if best_buyers:
        st.write(best_buyers)
        st.write(f"Total spend: ${best_spend:,.2f}")
    else:
        st.write("No spend data")

st.sidebar.markdown("---")
st.sidebar.write("Reading cleaned data from: data_cleaned")
st.sidebar.write("Run create_data.py first to populate data_cleaned/")
