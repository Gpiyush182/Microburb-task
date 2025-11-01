# processing.py
import io
import math
import time
import tempfile
import pandas as pd
import geopandas as gpd
from shapely.geometry import Point, LineString, Polygon
from shapely.ops import nearest_points
from geopy.geocoders import Nominatim
from geopy.extra.rate_limiter import RateLimiter
import osmnx as ox

# -------------------------
# Utilities
# -------------------------
def _bearing(line: LineString) -> float:
    (x1, y1) = line.coords[0]
    (x2, y2) = line.coords[-1]
    return (90 - math.degrees(math.atan2(y2 - y1, x2 - x1))) % 360  # 0=N, 90=E

def _outward_normal(façade: LineString, poly) -> float:
    az = _bearing(façade)
    candidates = [(az + 90) % 360, (az - 90) % 360]
    mid = façade.interpolate(0.5, normalized=True)
    c = poly.centroid

    def step(pt, azimuth, d=2.0):
        rad = math.radians((90 - azimuth) % 360)
        return Point(pt.x + d * math.cos(rad), pt.y + d * math.sin(rad))

    scores = [step(mid, a).distance(c) for a in candidates]
    return candidates[scores.index(max(scores))]

def _to_compass8(az):
    dirs = ["N","NE","E","SE","S","SW","W","NW"]
    return dirs[int(((az + 22.5) % 360) // 45)]

def _utm_epsg_for_lon(lon):
    # GDA2020 / MGA Zone codes: EPSG 7843..7862 for zones 43..62
    zone = int((lon + 180) // 6) + 1
    return f"EPSG:{7800 + zone}"

# -------------------------
# Geocoding
# -------------------------
def geocode_missing(df: pd.DataFrame, country_codes="au", viewbox=None, bounded=True):
    df = df.copy()
    if "lat" not in df.columns: df["lat"] = None
    if "lon" not in df.columns: df["lon"] = None

    need = df[df["lat"].isna() | df["lon"].isna()]
    if need.empty:
        return df

    geolocator = Nominatim(user_agent="orientation_app_demo", timeout=10)
    geocode = RateLimiter(geolocator.geocode, min_delay_seconds=1, swallow_exceptions=False)

    def _gc(addr):
        if not isinstance(addr, str) or not addr.strip():
            return (None, None)
        loc = None
        try:
            if viewbox:
                loc = geocode(addr, country_codes=country_codes, viewbox=viewbox, bounded=1 if bounded else 0, addressdetails=False)
            if loc is None:
                loc = geocode(addr, country_codes=country_codes, addressdetails=False)
        except Exception:
            loc = None
        if loc:
            return (loc.latitude, loc.longitude)
        return (None, None)

    for idx, row in need.iterrows():
        lat, lon = _gc(row["address"])
        df.at[idx, "lat"] = lat
        df.at[idx, "lon"] = lon
        time.sleep(0.05)  # tiny cushion

    return df

# -------------------------
# OSM data fetch
# -------------------------
def fetch_osm_layers(points_gdf: gpd.GeoDataFrame):
    # Tight bbox around points, padded a bit
    pts_wgs = points_gdf.to_crs(4326)
    lat_min, lat_max = pts_wgs.geometry.y.min(), pts_wgs.geometry.y.max()
    lon_min, lon_max = pts_wgs.geometry.x.min(), pts_wgs.geometry.x.max()
    pad = 0.01
    N, S, E, W = lat_max + pad, lat_min - pad, lon_max + pad, lon_min - pad
    bbox_poly = Polygon([(W, S), (E, S), (E, N), (W, N)])

    bld = ox.features.features_from_polygon(bbox_poly, tags={"building": True})
    bld = bld[bld.geom_type.isin(["Polygon","MultiPolygon"])].copy()
    rd  = ox.features.features_from_polygon(bbox_poly, tags={"highway": True})
    rd  = rd[rd.geom_type.isin(["LineString","MultiLineString"])].copy()

    return bld.set_crs(4326), rd.set_crs(4326)

# -------------------------
# Orientation core
# -------------------------
def compute_orientations(csv_bytes: bytes):
    # 1) Load CSV
    df = pd.read_csv(io.BytesIO(csv_bytes))
    df.columns = [c.strip().lower() for c in df.columns]
    if "address" not in df.columns:
        raise ValueError("Input CSV must include an 'address' column.")
    df["address"] = df["address"].astype(str).str.strip()

    # 2) Geocode missing coords (Darwin-ish bbox bias)
    viewbox = ((130.82, -12.50), (130.90, -12.40))  # (lon1, lat1), (lon2, lat2)
    df = geocode_missing(df, viewbox=viewbox, bounded=True)

    # 3) Build points GeoDataFrame
    df2 = df.dropna(subset=["lat","lon"]).copy().reset_index(drop=True)
    if df2.empty:
        raise ValueError("No rows with coordinates after geocoding. Please check addresses.")
    gdf_pts = gpd.GeoDataFrame(df2, geometry=gpd.points_from_xy(df2["lon"], df2["lat"]), crs=4326)

    # 4) Pick a local metric CRS based on mean lon
    mean_lon = float(gdf_pts.geometry.x.mean())
    TARGET_CRS = _utm_epsg_for_lon(mean_lon)

    # 5) Fetch OSM layers & project
    bld_wgs, rd_wgs = fetch_osm_layers(gdf_pts)
    bld = bld_wgs.to_crs(TARGET_CRS)
    rd  = rd_wgs.to_crs(TARGET_CRS)
    gdf_pts = gdf_pts.to_crs(TARGET_CRS)

    # Light cleaning
    bld = bld[~bld.geometry.is_empty].copy()
    rd  = rd[~rd.geometry.is_empty].copy()
    if "area" not in bld.columns:
        bld["area"] = bld.geometry.area
    bld = bld[bld["area"] > 5].explode(index_parts=False, ignore_index=True)
    rd  = rd.explode(index_parts=False, ignore_index=True)

    # 6) Spatial join: point -> nearest building
    bld["bld_id"] = bld.index
    joined = gpd.sjoin_nearest(gdf_pts, bld[["bld_id","geometry"]], how="left", distance_col="dist_to_bld")
    joined = joined.merge(bld[["bld_id","geometry"]].rename(columns={"geometry":"bld_geom"}), on="bld_id", how="left")

    # 7) Road buffer zone
    road_buf_m = 8
    road_zone_union = rd.buffer(road_buf_m).unary_union

    def façade_segments(poly, road_union):
        if poly is None or poly.is_empty: return []
        exterior = LineString(poly.exterior.coords)
        overlap = exterior.intersection(road_union)
        if overlap.is_empty: return []
        if overlap.geom_type == "LineString": segs = [overlap]
        elif overlap.geom_type == "MultiLineString": segs = list(overlap.geoms)
        else: segs = []
        return [s for s in segs if s.length > 0.5]

    def nearest_road_line(geom, roads_gdf):
        centroid = geom.centroid if geom.geom_type != "Point" else geom
        idx = roads_gdf.distance(centroid).sort_values().index[0]
        return roads_gdf.loc[idx].geometry

    def street_perp_fallback(poly, roads_gdf, ref_point):
        rgeom = nearest_road_line(poly, roads_gdf)
        npt_on_road = nearest_points(ref_point, rgeom)[1]
        try:
            seg = LineString([npt_on_road, rgeom.interpolate(rgeom.project(npt_on_road) + 1.0)])
        except Exception:
            seg = LineString([npt_on_road, rgeom.interpolate(0.01, normalized=True)])
        road_brg = _bearing(seg)
        return (road_brg + 90) % 360

    records = []
    for _, row in joined.iterrows():
        addr = row["address"]
        pt   = row.geometry
        bpoly = row["bld_geom"]

        if bpoly is None or (hasattr(bpoly,"is_empty") and bpoly.is_empty):
            records.append((addr, None, None, "no_building", 0.2))
            continue

        segs = façade_segments(bpoly, road_zone_union)
        if segs:
            seg = min(segs, key=lambda s: s.distance(pt))
            face_az = _outward_normal(seg, bpoly)
            orientation = _to_compass8(face_az)
            conf = float(max(0.6, min(0.95, seg.length / bpoly.length)))
            method = "façade_from_building"
        else:
            face_az = street_perp_fallback(bpoly, rd, pt)
            orientation = _to_compass8(face_az)
            conf = 0.6
            method = "street_perp_fallback"

        records.append((addr, orientation, round(face_az, 1), method, conf))

    out = pd.DataFrame(records, columns=["address","orientation","azimuth_deg","method","confidence"])
    out = (out.dropna(subset=["orientation"])
              .drop_duplicates(subset=["address"])
              .sort_values("address")
              .reset_index(drop=True))

    # 8) Return as CSV bytes
    buf = io.BytesIO()
    out.to_csv(buf, index=False)
    buf.seek(0)
    return buf
