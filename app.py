"""
Karachi Housing Finder (Streamlit UI)
=====================================
Run: streamlit run app.py

REAL-WORLD PROBLEM STATEMENT:
- A Karachi property portal receives messy housing listings with inconsistent neighborhood
  names (" dha phase 6 ", "DHA-6", "gulshan"), duplicate listings, and typo prices (-2.5 Cr,
  999 Cr). Homebuyers want to pick their preferred bedrooms, sq ft, and budget and instantly
  see the closest matching homes, plus honest neighborhood and bedroom price charts.
"""

from pathlib import Path
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
import streamlit as st

from housing_service import (
    find_similar_homes,
    query_all_listings,
    query_area_summary,
    query_empty_areas,
    run_housing_etl,
)

BASE_DIR = Path(__file__).parent
RAW_DIR = BASE_DIR / "data" / "raw"
DB_PATH = BASE_DIR / "data" / "cleaned" / "karachi_housing.db"

st.set_page_config(page_title="Karachi Housing Finder", layout="wide")
st.title("Karachi Housing Finder")
st.caption(
    "Cleans 23 messy Karachi property listings into SQLite (20 clean homes), "
    "matches homes by Bedrooms + Sq Ft + Budget, and shows 3 honest charts with 'How to read' captions."
)

areas_raw_df = pd.read_csv(RAW_DIR / "areas.csv")
listings_raw_df = pd.read_csv(RAW_DIR / "listings_raw.csv")

# Step 1: Run student's ETL (shows a friendly TODO reminder until Task 1 is implemented)
try:
    if "housing_report" not in st.session_state or not DB_PATH.exists():
        _, initial_report = run_housing_etl(areas_raw_df, listings_raw_df, DB_PATH)
        st.session_state["housing_report"] = initial_report
    report = st.session_state["housing_report"]
    listings_df = query_all_listings(DB_PATH)
    # Stretch: Price per Sq Ft in PKR (1 Crore = 10,000,000).
    listings_df["price_per_sqft"] = (listings_df["price_crore"] * 10_000_000 / listings_df["sqft"]).round(0)
except NotImplementedError as todo_err:
    st.warning(f"**Starter TODO:** {todo_err}")
    st.info("Open `week2/day2/04_takehome_karachi_housing/housing_service.py` and follow the `# TODO` hints.")
    with st.expander("Preview Untouched Raw Data (`data/raw/`)", expanded=True):
        st.dataframe(listings_raw_df, width="stretch", hide_index=True)
    st.stop()

col1, col2, col3, col4 = st.columns(4)
col1.metric("Raw Listings", report["raw_listings"])
col2.metric("Duplicates Removed", report["duplicates_removed"])
col3.metric("Bad / Outlier Prices Dropped", report["negative_prices_dropped"] + report["outlier_prices_dropped"])
col4.metric("Clean Karachi Homes", report["clean_listings"])

st.divider()

active_view = st.radio(
    "Select View:",
    options=[
        "1. Find Similar Homes (Matcher)",
        "2. Neighborhood SQL Explorer",
        "3. Honest EDA Charts (Task 4)",
        "4. Raw vs Clean ETL Audit",
    ],
    horizontal=True,
    key="takehome_housing_view",
)

if active_view == "1. Find Similar Homes (Matcher)":
    st.subheader("Pick Your Ideal Home Specs")
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        target_bedrooms = st.radio("Bedrooms", options=[2, 3, 4, 5], index=1, horizontal=True, key="bed_choice")
    with c2:
        target_sqft = st.slider("Area (Sq Ft)", min_value=900, max_value=4500, value=1800, step=100, key="sqft_choice")
    with c3:
        target_price = st.slider(
            "Target Budget (PKR Crore)", min_value=1.0, max_value=12.0, value=3.8, step=0.2, key="price_choice"
        )
    with c4:
        area_options = ["All Areas"] + sorted(listings_df["area_name"].unique().tolist())
        selected_area = st.selectbox("Area Filter (optional)", area_options, key="area_filter")

    candidate_df = listings_df if selected_area == "All Areas" else listings_df[listings_df["area_name"] == selected_area]
    try:
        matches_df = find_similar_homes(
            candidate_df,
            target_bedrooms=target_bedrooms,
            target_sqft=target_sqft,
            target_price_crore=target_price,
            top_n=5,
        )
        if matches_df.empty:
            st.info("No homes in this area.")
        else:
            st.dataframe(
                matches_df,
                width="stretch",
                hide_index=True,
                column_config={
                    "match_pct": st.column_config.NumberColumn("Match %", format="%.1f%%"),
                    "price_crore": st.column_config.NumberColumn("Price (Cr)", format="%.2f"),
                    "price_per_sqft": st.column_config.NumberColumn("Price / Sq Ft (PKR)", format="%d"),
                },
            )
    except NotImplementedError as todo_err:
        st.warning(f"**Starter TODO:** {todo_err}")

elif active_view == "2. Neighborhood SQL Explorer":
    st.subheader("SQLite Joins & `HAVING`")
    min_listings = st.radio("Minimum Listings (`HAVING COUNT(*) >= ?`)", options=[1, 3, 4], index=0, horizontal=True)
    try:
        st.markdown("**Active Neighborhoods (`INNER JOIN + HAVING`):**")
        st.dataframe(query_area_summary(DB_PATH, min_listings=min_listings), width="stretch", hide_index=True)
        st.markdown("**Neighborhoods With ZERO Listings (`LEFT JOIN + IS NULL`):**")
        st.dataframe(query_empty_areas(DB_PATH), width="stretch", hide_index=True)
    except NotImplementedError as todo_err:
        st.warning(f"**Starter TODO:** {todo_err}")

elif active_view == "3. Honest EDA Charts (Task 4)":
    st.subheader("Karachi Housing Market Charts")
    sns.set_theme(style="whitegrid")

    # --- Chart 1: median price by neighborhood (bars start at 0, labelled) ---
    st.markdown("#### 1. Median price by neighborhood")
    median_by_area = (
        listings_df.groupby("area_name", as_index=False)["price_crore"].median()
        .sort_values("price_crore", ascending=False)
    )
    fig, ax = plt.subplots(figsize=(8, 4))
    sns.barplot(data=median_by_area, x="area_name", y="price_crore", hue="area_name", legend=False, ax=ax)
    for container in ax.containers:
        ax.bar_label(container, fmt="%.1f", padding=3)
    ax.set_ylim(0, median_by_area["price_crore"].max() * 1.2)
    ax.set_xlabel("Neighborhood")
    ax.set_ylabel("Median price (PKR Crore)")
    fig.tight_layout()
    st.pyplot(fig, width="content")
    plt.close(fig)
    st.info(
        "**How to read:** Each bar is the middle price of the homes in one neighborhood. "
        "A taller bar means homes there usually cost more. The axis starts at 0, so bar heights "
        "can be compared fairly. Bahria Town is missing because it has no listings."
    )

    # --- Chart 2: median price by bedrooms (bars start at 0) ---
    st.markdown("#### 2. Median price by number of bedrooms")
    median_by_bed = listings_df.groupby("bedrooms", as_index=False)["price_crore"].median()
    median_by_bed["bed_label"] = median_by_bed["bedrooms"].astype(str) + " Bed"
    fig, ax = plt.subplots(figsize=(8, 4))
    sns.barplot(
        data=median_by_bed.sort_values("bedrooms"),
        x="bed_label", y="price_crore", hue="bed_label", legend=False, ax=ax,
    )
    for container in ax.containers:
        ax.bar_label(container, fmt="%.1f", padding=3)
    ax.set_ylim(0, median_by_bed["price_crore"].max() * 1.2)
    ax.set_xlabel("Bedrooms")
    ax.set_ylabel("Median price (PKR Crore)")
    fig.tight_layout()
    st.pyplot(fig, width="content")
    plt.close(fig)
    st.info(
        "**How to read:** Each bar is the middle price for homes with that many bedrooms. "
        "Prices generally rise with more bedrooms. The axis starts at 0, so a bar twice as tall "
        "really is about twice as expensive."
    )

    # --- Chart 3: size vs price, one dot per home ---
    st.markdown("#### 3. Size vs price")
    fig, ax = plt.subplots(figsize=(10, 4.5))
    sns.scatterplot(data=listings_df, x="sqft", y="price_crore", hue="area_name", s=110, ax=ax)
    ax.set_xlabel("Area (Sq Ft)")
    ax.set_ylabel("Price (PKR Crore)")
    ax.legend(title="Neighborhood", loc="upper left")
    fig.tight_layout()
    st.pyplot(fig, width="content")
    plt.close(fig)
    st.info(
        "**How to read:** Every dot is one home. Further right = bigger; higher up = pricier. "
        "Dots of the same color are in the same neighborhood, so a dot that sits high for its size "
        "is expensive for what you get."
    )

else:
    st.subheader("Raw vs Clean ETL Audit")
    if st.button("Re-Run Repeatable ETL Pipeline", type="primary"):
        _, fresh_report = run_housing_etl(areas_raw_df, listings_raw_df, DB_PATH)
        st.session_state["housing_report"] = fresh_report
        st.success("ETL re-ran cleanly! Row counts remain identical.")
    left_col, right_col = st.columns([2, 1])
    with left_col:
        st.dataframe(listings_raw_df, width="stretch", hide_index=True)
    with right_col:
        st.json(report)
