"""
Karachi Housing Finder: Pure Pandas + NumPy + SQLite service
============================================================
ETL pipeline, SQL queries and the closest-home matcher.
Verify with:  pytest -v
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import numpy as np
import pandas as pd

# Use this mapping in Task 1 to standardize messy raw neighborhood strings
AREA_MAP = {
    "dha phase 6": "DHA Phase 6",
    "dha-6": "DHA Phase 6",
    "clifton": "Clifton",
    "pechs": "PECHS",
    "gulshan-e-iqbal": "Gulshan-e-Iqbal",
    "gulshan": "Gulshan-e-Iqbal",
    "north nazimabad": "North Nazimabad",
    "bahria town": "Bahria Town",
}

MATCH_FEATURE_COLS = ["bedrooms", "sqft", "price_crore"]


@contextmanager
def _read_conn(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection and always close it (a bare `with sqlite3.connect()` does not)."""
    conn = sqlite3.connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


def run_housing_etl(
    areas_df: pd.DataFrame,
    raw_listings_df: pd.DataFrame,
    db_path: Path,
) -> tuple[pd.DataFrame, dict]:
    """
    Task 1: Build a repeatable (idempotent) ETL pipeline.
      - Input:  untouched areas_df (6 rows) and raw_listings_df (23 rows)
      - Output: (clean_df with 20 rows, report dict) + SQLite DB + quality_report.json

    The inputs are never modified: we work on a copy, and `if_exists="replace"`
    means running this twice gives exactly the same database.
    """
    db_path = Path(db_path)
    clean = raw_listings_df.copy()
    report: dict = {"raw_listings": len(raw_listings_df)}

    # 1. Remove duplicate listing_id rows (keeps the first one).
    before = len(clean)
    clean = clean.drop_duplicates(subset=["listing_id"])
    report["duplicates_removed"] = before - len(clean)

    # 2. Standardize messy neighborhood text, then attach the area_id.
    clean["area_name"] = clean["area_raw"].astype(str).str.strip().str.lower().map(AREA_MAP)
    area_lookup = dict(zip(areas_df["area_name"], areas_df["area_id"]))
    clean["area_id"] = clean["area_name"].map(area_lookup)
    # Fail loudly instead of silently losing homes with an unknown neighborhood.
    unmapped = clean.loc[clean["area_id"].isna(), "area_raw"].unique().tolist()
    if unmapped:
        raise ValueError(f"Unmapped neighborhood spellings: {unmapped}")

    # 3. Drop impossible prices (<= 0).
    before = len(clean)
    clean = clean[clean["price_crore"] > 0]
    report["negative_prices_dropped"] = before - len(clean)

    # 4. Drop extreme outliers above Q3 + 1.5 * IQR (computed after the step above,
    #    so the broken negative price cannot distort the quartiles).
    q1 = clean["price_crore"].quantile(0.25)
    q3 = clean["price_crore"].quantile(0.75)
    upper = q3 + 1.5 * (q3 - q1)
    before = len(clean)
    clean = clean[clean["price_crore"] <= upper]
    report["outlier_prices_dropped"] = before - len(clean)
    report["outlier_upper_limit_crore"] = round(float(upper), 2)

    # 5. Do NOT call a blind dropna(): blank year_built is optional, so we keep those rows.
    report["missing_year_built_kept"] = int(clean["year_built"].isna().sum())
    report["clean_listings"] = len(clean)

    clean = clean[
        ["listing_id", "title", "area_id", "area_name", "bedrooms", "baths", "sqft", "price_crore", "year_built"]
    ].reset_index(drop=True)

    # 6. Save to SQLite (replace = repeatable) and write the quality report next to it.
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        areas_df.to_sql("areas", conn, if_exists="replace", index=False)
        clean.to_sql("listings", conn, if_exists="replace", index=False)
    finally:
        conn.close()
    (db_path.parent / "quality_report.json").write_text(json.dumps(report, indent=2))

    return clean, report


def query_all_listings(db_path: Path) -> pd.DataFrame:
    """Task 2a: Return all clean listings joined with neighborhood `zone` from SQLite."""
    sql = """
        SELECT l.listing_id, l.title, a.area_name, a.zone,
               l.bedrooms, l.baths, l.sqft, l.price_crore, l.year_built
        FROM listings l
        INNER JOIN areas a ON l.area_id = a.area_id
        ORDER BY l.listing_id ASC
    """
    with _read_conn(db_path) as conn:
        return pd.read_sql_query(sql, conn)


def query_area_summary(db_path: Path, min_listings: int = 1) -> pd.DataFrame:
    """Task 2b: INNER JOIN + GROUP BY + parameterized HAVING COUNT(l.listing_id) >= ?."""
    sql = """
        SELECT a.area_name, a.zone,
               COUNT(l.listing_id)        AS listing_count,
               ROUND(AVG(l.price_crore), 2) AS avg_price_crore,
               ROUND(AVG(l.sqft), 0)        AS avg_sqft
        FROM listings l
        INNER JOIN areas a ON l.area_id = a.area_id
        GROUP BY a.area_name, a.zone
        HAVING COUNT(l.listing_id) >= ?
        ORDER BY avg_price_crore DESC
    """
    # The value goes in as a parameter (never an f-string) so it cannot change the SQL.
    with _read_conn(db_path) as conn:
        return pd.read_sql_query(sql, conn, params=(min_listings,))


def query_empty_areas(db_path: Path) -> pd.DataFrame:
    """Task 2c: LEFT JOIN + WHERE l.listing_id IS NULL to find areas with zero listings."""
    sql = """
        SELECT a.area_id, a.area_name, a.zone
        FROM areas a
        LEFT JOIN listings l ON a.area_id = l.area_id
        WHERE l.listing_id IS NULL
        ORDER BY a.area_id
    """
    with _read_conn(db_path) as conn:
        return pd.read_sql_query(sql, conn)


def find_similar_homes(
    listings_df: pd.DataFrame,
    target_bedrooms: int,
    target_sqft: int,
    target_price_crore: float,
    top_n: int = 5,
) -> pd.DataFrame:
    """
    Task 3: Rank the closest matching Karachi homes by [bedrooms, sqft, price_crore].
    Uses min-max scaling (0..1) + Euclidean distance (`np.linalg.norm(home_vec - target_vec)`).
    """
    if listings_df.empty:
        return listings_df.assign(match_pct=pd.Series(dtype=float))

    # Min-max scale every column to 0..1 so Sq Ft (thousands) cannot drown out Bedrooms (single digits).
    raw_matrix = listings_df[MATCH_FEATURE_COLS].to_numpy(dtype=np.float64)
    col_min = raw_matrix.min(axis=0)
    col_max = raw_matrix.max(axis=0)
    safe_span = np.where(col_max - col_min == 0, 1.0, col_max - col_min)  # avoid divide-by-zero
    norm_matrix = (raw_matrix - col_min) / safe_span

    # The buyer's target must use the SAME ruler (same min and span) as the homes.
    target_raw = np.array([float(target_bedrooms), float(target_sqft), float(target_price_crore)])
    target_norm = (target_raw - col_min) / safe_span

    distances = np.linalg.norm(norm_matrix - target_norm, axis=1)
    # The farthest two points on the 0..1 ruler are sqrt(3) apart -> 0% match.
    max_dist = float(np.sqrt(len(MATCH_FEATURE_COLS)))
    match_pct = np.round(np.clip(1.0 - distances / max_dist, 0.0, 1.0) * 100, 1)

    ranked = listings_df.copy()
    ranked["match_pct"] = match_pct
    ranked["_distance"] = distances
    ranked = ranked.sort_values(["_distance", "listing_id"]).drop(columns="_distance")
    return ranked.head(top_n).reset_index(drop=True)
