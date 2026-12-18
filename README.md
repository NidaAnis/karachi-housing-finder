# Karachi Housing Finder

Cleans messy Karachi property listings, stores them in SQLite, finds the closest matching homes for a buyer, and shows honest charts in a Streamlit app.

## Install
```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Run
```bash
pytest -v            # 3 tests should pass
streamlit run app.py
```
The app builds `data/cleaned/karachi_housing.db` and `data/cleaned/quality_report.json` on first start. `data/raw/` is never modified.

## What it does
| Part | File | Summary |
|---|---|---|
| ETL | `housing_service.py` `run_housing_etl` | Removes duplicate `listing_id`, standardizes neighborhoods with `AREA_MAP`, drops prices <= 0 and prices above Q3 + 1.5 x IQR, keeps the 4 rows with blank `year_built`, saves SQLite and a quality report. Re-running gives the same result. |
| SQL | `query_all_listings`, `query_area_summary`, `query_empty_areas` | `INNER JOIN`, `GROUP BY` with a parameterized `HAVING COUNT(...) >= ?`, and `LEFT JOIN ... IS NULL` (returns Bahria Town). |
| Matcher | `find_similar_homes` | Min-max scales bedrooms, sqft and price (and the buyer's target with the same min and span), then ranks by Euclidean distance as a 0-100% match. |
| Charts | `app.py` | Median price by neighborhood and by bedrooms (y-axis starts at 0, value labels), and sqft vs price colored by neighborhood. Each has a "How to read" caption. |

## Results
- 23 raw rows -> 20 clean homes (1 duplicate, 1 negative price, 1 outlier removed; 4 blank `year_built` kept)
- Stretch: a **Price per Sq Ft** column (`price_crore * 10_000_000 / sqft`) in the matcher table
