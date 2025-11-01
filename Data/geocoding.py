import pandas as pd
from pathlib import Path

DATA_CSV = Path("C:\\Microburbs\\Data\\addresses.csv")
CACHE_CSV = Path("C:\\Microburbs\\Data\\geocode_cache.csv")

df = pd.read_csv(DATA_CSV)
df.columns = [c.strip().lower() for c in df.columns]

# Ensure required columns
if "address" not in df.columns:
    raise ValueError("addresses.csv must contain an 'address' column.")

# Normalize and split known/unknown coords
df["address"] = df["address"].astype(str).str.strip()
has_latlon = {"lat", "lon"}.issubset(df.columns)
if not has_latlon:
    df["lat"] = None
    df["lon"] = None

df_missing = df[df["lat"].isna() | df["lon"].isna()].copy()
df_have    = df[~(df["lat"].isna() | df["lon"].isna())].copy()

print(f"Total rows: {len(df)} | Need geocoding: {len(df_missing)}")

# Prepare a simple cache (address -> lat, lon)
if CACHE_CSV.exists():
    cache = pd.read_csv(CACHE_CSV)
    cache.columns = [c.strip().lower() for c in cache.columns]
    if not {"address","lat","lon"}.issubset(cache.columns):
        cache = pd.DataFrame(columns=["address","lat","lon"])
else:
    cache = pd.DataFrame(columns=["address","lat","lon"])

cache["address"] = cache["address"].astype(str)
cache = cache.drop_duplicates(subset=["address"]).reset_index(drop=True)
print(f"Cache rows: {len(cache)}")

import time
import sys
from geopy.geocoders import Nominatim
from geopy.extra.rate_limiter import RateLimiter
from geopy.exc import GeocoderQueryError

# Optional: make Windows console happier with UTF-8 (Python 3.7+)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass  # safe to ignore if not supported

# ---- Configure Nominatim ----
geolocator = Nominatim(
    user_agent="property_orientation_demo_yourname@example.com",
    timeout=10
)

# ✅ FIX: pass viewbox as two (lon, lat) pairs (SW, NE) — NOT a flat tuple
# Darwin CBD-ish bbox (tweak as needed)
DARWIN_VIEWBOX = ((130.82, -12.50), (130.90, -12.40))  # ((lon1, lat1), (lon2, lat2))

# polite rate limiter: ~1 req/s
geocode = RateLimiter(geolocator.geocode, min_delay_seconds=1, swallow_exceptions=False)

def geocode_address(addr, viewbox=None, bounded=False, country_codes="au"):
    """
    Returns (lat, lon) or (None, None), with robust fallbacks.
    """
    if not isinstance(addr, str) or not addr.strip():
        return (None, None)

    # Try with bbox bias + AU code
    try:
        location = geocode(
            addr,
            country_codes=country_codes,
            viewbox=viewbox,
            bounded=1 if bounded else 0,  # Nominatim expects 1/0
            addressdetails=False
        )
    except GeocoderQueryError:
        # If viewbox format is ever rejected, retry without it
        location = None
    except Exception:
        location = None

    # Fallback: AU only, no bbox
    if location is None:
        try:
            location = geocode(addr, country_codes=country_codes, addressdetails=False)
        except Exception:
            location = None

    if location:
        return (location.latitude, location.longitude)
    return (None, None)

# Build cache map if you ran 5.2 already
cache_map = dict(zip(cache["address"], zip(cache["lat"], cache["lon"])))

rows_to_geocode = []
for addr in df_missing["address"]:
    if addr in cache_map and pd.notna(cache_map[addr][0]) and pd.notna(cache_map[addr][1]):
        continue
    rows_to_geocode.append(addr)

print(f"Unique addresses to geocode now (after cache): {len(set(rows_to_geocode))}")

new_records = []
for i, addr in enumerate(sorted(set(rows_to_geocode)), 1):
    lat, lon = geocode_address(addr, viewbox=DARWIN_VIEWBOX, bounded=True)
    new_records.append({"address": addr, "lat": lat, "lon": lon})
    if i % 5 == 0:
        print(f"  -> {i} done")  # ✅ ASCII only to avoid Unicode issues
    time.sleep(0.05)  # tiny cushion on top of RateLimiter

new_df = pd.DataFrame(new_records)
print("Newly geocoded sample:")
new_df.head()

# Update cache
cache_updated = pd.concat([cache, new_df], ignore_index=True)
# Keep last non-null per address
cache_updated = (cache_updated
                 .sort_values(by=["address"])
                 .drop_duplicates(subset=["address"], keep="last"))
cache_updated.to_csv(CACHE_CSV, index=False)

# Merge lat/lon for missing rows
df_enriched = df.merge(cache_updated, on="address", how="left", suffixes=("","_cache"))

# Consolidate lat/lon columns: prefer original if present, else cache
def coalesce(a, b):
    return a if pd.notna(a) else b

df_enriched["lat"] = [coalesce(a, b) for a, b in zip(df_enriched["lat"], df_enriched["lat_cache"])]
df_enriched["lon"] = [coalesce(a, b) for a, b in zip(df_enriched["lon"], df_enriched["lon_cache"])]

# Drop helper columns
df_enriched = df_enriched.drop(columns=[c for c in df_enriched.columns if c.endswith("_cache")])

print("Rows still missing lat/lon after geocoding:",
      int(df_enriched["lat"].isna().sum() + df_enriched["lon"].isna().sum()))
df_enriched.head(10)





