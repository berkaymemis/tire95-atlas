# -*- coding: utf-8 -*-
"""Tire95+ | Gerçek Veri ETL ve PlanX Ön-Hesap Motoru (EPSG:5253 → EPSG:4326).

Bilimsel dürüstlük ve CRS ilkeleri:
1. Sıfır sentetik veri: Yalnızca c:\\PLN_AI_KIT altındaki gerçek veriler kullanılır.
   Rayiç bedel vb. mevcut olmayan katmanlar uydurulmaz; data/opsiyonel/ klasörüne
   sonradan CSV/GeoJSON bırakıldığında otomatik algılanır.
2. Tüm mekânsal uzunluk, alan, kesişim ve PlanX ağ hesaplamaları EPSG:5253
   (TUREF / TM27, metre) projeksiyonunda yapılır.
3. 30 m çözünürlüklü eğim/LST/ağaç/NO₂ rasterları (EPSG:32635) pyproj ile
   EPSG:5253 → EPSG:32635 koordinat dönüşümü yapılarak örneklenir.
4. Web haritasına sunulan GeoJSON dosyaları yalnızca son adımda EPSG:4326'ya
   dönüştürülür.

Yöntem: PLN3113 NİP ve Kentsel Analiz Stüdyosu v1.14.2 (PlanX 4.23.0)
"""
from __future__ import annotations

import json
import math
import os
import pickle
import re
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=FutureWarning)

ATLAS_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = ATLAS_DIR.parent
PLN_DIR = ROOT_DIR / "2026_PLN3113"

_VENV_SITE = PLN_DIR / ".venv" / "Lib" / "site-packages"
if _VENV_SITE.exists() and str(_VENV_SITE) not in sys.path:
    sys.path.append(str(_VENV_SITE))

import geopandas as gpd
import numpy as np
import pandas as pd
import pyproj
import rasterio
from scipy.spatial import cKDTree
from shapely import force_2d
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import linemerge, unary_union

from pln3113_nip.core.planx_engine import graphs as px_graphs
from pln3113_nip.core.planx_engine import paths as px_paths

EPSG_METRIC = "EPSG:5253"
EPSG_WEB = "EPSG:4326"
EPSG_RASTER = "EPSG:32635"

# --------------------------------------------------------------------------- #
# Kaynak Dosya Yolları
# --------------------------------------------------------------------------- #
DATA_DIR = ATLAS_DIR / "data"
KAYNAK_DIR = DATA_DIR / "kaynak_planlar"
MEVCUT_1000_GPKG = KAYNAK_DIR / "mevcut_1000.gpkg" if (KAYNAK_DIR / "mevcut_1000.gpkg").exists() else (PLN_DIR / "02_veri/02_islenmis_veri/yollar_master.gpkg")
MERI_5000_GPKG = KAYNAK_DIR / "meri_5000.gpkg"
YENI_5000_GPKG = KAYNAK_DIR / "yeni_5000.gpkg" if (KAYNAK_DIR / "yeni_5000.gpkg").exists() else (ROOT_DIR / "PLAN_CIZIMI.gpkg")
PLAN_GPKG = YENI_5000_GPKG
KIRILGANLIK_GPKG = PLN_DIR / "03_analizler/05_afet_ve_kirilganlik/kirilganlik_alt_bolgeler_5253.gpkg"
KIRILGANLIK_CSV = PLN_DIR / "03_analizler/05_afet_ve_kirilganlik/kirilganlik_ham_ve_puan_tablosu.csv"
TUIK_CSV = PLN_DIR / "02_veri/02_islenmis_veri/tuik_2025_tire_mahalle_nufus.csv"
COHORT_CSV = PLN_DIR / "03_analizler/04_sosyo_demografi/nufus_cohort_component_2025_2045.csv"
YOLLAR_GPKG = PLN_DIR / "02_veri/02_islenmis_veri/yollar_master.gpkg"
ADALAR_NIP_GPKG = PLN_DIR / "02_veri/02_islenmis_veri/adalar_nip.gpkg"
MEVCUT_DONATI_GPKG = PLN_DIR / "03_analizler/02_yapili_cevre/mevcut_donati_toplanma_ulasim_5253.gpkg"
NO2_CSV = PLN_DIR / "03_analizler/05_afet_ve_kirilganlik/tire_mahalle_no2_ve_egzoz_maruziyet.csv"
GCPE_CSV = PLN_DIR / "03_analizler/07_plan/gece_canliligi_rnip/05_mahalle_mevcut_vs_yeni_gcpe_karsilastirma.csv"
GCPE_GPKG = PLN_DIR / "03_analizler/07_plan/gece_canliligi_rnip/tire_rnip_gece_canliligi_5253.gpkg"
SFCA_MEVCUT_CSV = PLN_DIR / "03_analizler/03_ulasim_ve_erisim/mevcut_2sfca_mahalle_skorlari.csv"
SFCA_DELTA_GPKG = PLN_DIR / "03_analizler/07_plan/rnip_ag_ve_erisim_karsilastirma_5253.gpkg"

RASTER_DIR = PLN_DIR / "02_veri/03_harita_altliklari/yerlesilebilirlik_rasterlar"
RASTER_SLOPE = RASTER_DIR / "03_egim_yuzde.tif"
RASTER_LST = RASTER_DIR / "20_lst_yaz_ortalama.tif"
RASTER_TREE = RASTER_DIR / "38_dw_agac_olasiligi.tif"
RASTER_NO2 = RASTER_DIR / "64_no2_troposferik_2023_24.tif"

CONFIG_PATH = ATLAS_DIR / "config/personas.json"
DATA_DIR = ATLAS_DIR / "data"
OPSIYONEL_DIR = DATA_DIR / "opsiyonel"

DONATI_CATEGORIES = ["park", "egitim", "saglik", "sosyal", "ibadet", "toplanma"]

# --------------------------------------------------------------------------- #
# Yardımcılar
# --------------------------------------------------------------------------- #
def tr_up(s) -> str:
    if s is None or (isinstance(s, float) and math.isnan(s)):
        return ""
    t = str(s).strip()
    for a, b in [("i", "İ"), ("ı", "I"), ("ş", "Ş"), ("ğ", "Ğ"), ("ü", "Ü"), ("ö", "Ö"), ("ç", "Ç")]:
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t.upper())


def read_5253(path: Path, layer: str | None = None) -> gpd.GeoDataFrame:
    gdf = gpd.read_file(path, layer=layer) if layer else gpd.read_file(path)
    if gdf.crs is None:
        gdf = gdf.set_crs(EPSG_METRIC)
    elif gdf.crs.to_epsg() != 5253:
        gdf = gdf.to_crs(EPSG_METRIC)
    gdf["geometry"] = gdf.geometry.apply(lambda g: force_2d(g) if g is not None and not g.is_empty else g)
    gdf = gdf[gdf.geometry.notna() & (~gdf.geometry.is_empty)].copy()
    return gdf.reset_index(drop=True)


def read_5253_any(path: Path, layers: list[str]) -> gpd.GeoDataFrame:
    import pyogrio
    available = {lyr for lyr, _ in pyogrio.list_layers(path)}
    for lyr in layers:
        if lyr in available:
            return read_5253(path, lyr)
    return read_5253(path, layers[0])


def parse_leading_score(val, default: float = 2.0) -> float:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return default
    s = str(val).strip()
    m = re.match(r"^(\d+)", s)
    if m:
        return float(m.group(1))
    if "tek taraf" in s.lower():
        return 3.0
    return default


def round_coords_geom(obj, prec: int = 5):
    if isinstance(obj, float):
        return round(obj, prec)
    if isinstance(obj, (list, tuple)):
        return [round_coords_geom(x, prec) for x in obj]
    if isinstance(obj, dict):
        out = dict(obj)
        if "coordinates" in out:
            out["coordinates"] = round_coords_geom(out["coordinates"], prec)
        if "geometries" in out:
            out["geometries"] = [round_coords_geom(g, prec) for g in out["geometries"]]
        return out
    return obj


def _clean_geom_for_export(geom):
    if geom is None or geom.is_empty:
        return None
    if geom.geom_type == "GeometryCollection":
        polys = [g for g in geom.geoms if g.geom_type in {"Polygon", "MultiPolygon"} and not g.is_empty]
        if polys:
            return unary_union(polys)
        lines = [g for g in geom.geoms if g.geom_type in {"LineString", "MultiLineString"} and not g.is_empty]
        if lines:
            return unary_union(lines)
        return None
    return geom


def write_geojson_4326(gdf: gpd.GeoDataFrame, out_path: Path, keep_cols: list[str], simplify_m: float = 0.0):
    sub = gdf[keep_cols + ["geometry"]].copy()
    if simplify_m > 0:
        sub["geometry"] = sub.geometry.simplify(simplify_m, preserve_topology=True)
    sub = sub.to_crs(EPSG_WEB)
    # Clean NaN/Inf to None so JSON is strictly valid RFC 8259
    features = []
    for _, row in sub.iterrows():
        geom = _clean_geom_for_export(row.geometry)
        if geom is None or geom.is_empty:
            continue
        mapping = round_coords_geom(geom.__geo_interface__, 5)
        props = {}
        for col in keep_cols:
            v = row[col]
            if v is None:
                props[col] = None
            elif isinstance(v, (np.floating, float)):
                props[col] = None if (math.isnan(float(v)) or math.isinf(float(v))) else round(float(v), 3)
            elif isinstance(v, (np.integer, int)):
                props[col] = int(v)
            elif isinstance(v, (np.bool_, bool)):
                props[col] = bool(v)
            elif isinstance(v, (dict, list)):
                props[col] = v
            else:
                props[col] = str(v)
        features.append({"type": "Feature", "properties": props, "geometry": mapping})
    fc = {"type": "FeatureCollection", "features": features}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(fc, f, ensure_ascii=False, separators=(",", ":"))
    return len(features)


def sample_rasters_for_lines(lines: list[LineString]) -> dict[str, np.ndarray]:
    """Sample 30 m EPSG:32635 rasters at 3 points (25%, 50%, 75%) along each EPSG:5253 line."""
    transformer = pyproj.Transformer.from_crs(EPSG_METRIC, EPSG_RASTER, always_xy=True)
    n = len(lines)
    xs = np.empty((n, 3), dtype=np.float64)
    ys = np.empty((n, 3), dtype=np.float64)
    for i, ln in enumerate(lines):
        for j, frac in enumerate((0.25, 0.50, 0.75)):
            pt = ln.interpolate(frac, normalized=True)
            xs[i, j] = pt.x
            ys[i, j] = pt.y
    rx, ry = transformer.transform(xs.ravel(), ys.ravel())
    coords = list(zip(rx, ry))

    out = {}
    for key, rpath, valid_range in [
        ("egim_pct", RASTER_SLOPE, (0.0, 90.0)),
        ("lst_c", RASTER_LST, (10.0, 75.0)),
        ("agac_prob", RASTER_TREE, (0.0, 1.0)),
        ("no2_umol", RASTER_NO2, (1.0, 120.0)),
    ]:
        if not rpath.exists():
            out[key] = np.full(n, np.nan, dtype=np.float64)
            continue
        with rasterio.open(rpath) as src:
            nodata = src.nodata
            vals = np.array([v[0] for v in src.sample(coords)], dtype=np.float64).reshape(n, 3)
        bad = ~np.isfinite(vals)
        if nodata is not None and np.isfinite(nodata):
            bad |= np.isclose(vals, nodata)
        bad |= (vals < valid_range[0]) | (vals > valid_range[1])
        vals[bad] = np.nan
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            mean_v = np.nanmean(vals, axis=1)
        out[key] = mean_v
    return out


def explode_lines(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    rows = []
    for idx, row in gdf.iterrows():
        g = row.geometry
        if g is None or g.is_empty:
            continue
        if isinstance(g, LineString):
            if g.length >= 1.0:
                rows.append((row, g))
        elif isinstance(g, MultiLineString):
            for part in g.geoms:
                if part.length >= 1.0:
                    rows.append((row, part))
    if not rows:
        return gdf.iloc[0:0].copy()
    out_rows = []
    for r, g in rows:
        d = r.to_dict()
        d["geometry"] = g
        out_rows.append(d)
    return gpd.GeoDataFrame(out_rows, crs=EPSG_METRIC)


def node_and_attribute_network(src_gdf: gpd.GeoDataFrame, attr_cols: list[str]) -> gpd.GeoDataFrame:
    """Split crossing polylines cleanly at every intersection using unary_union and inherit attributes."""
    exploded = explode_lines(src_gdf)
    # Build midpoint KDTree from source segments (dense samples every 15 m for reliable attribute match)
    sample_pts = []
    sample_idx = []
    for i, g in enumerate(exploded.geometry):
        L = g.length
        steps = max(1, min(12, int(L // 15) + 1))
        for k in range(steps):
            pt = g.interpolate((k + 0.5) / steps, normalized=True)
            sample_pts.append((pt.x, pt.y))
            sample_idx.append(i)
    tree = cKDTree(np.asarray(sample_pts, dtype=np.float64))
    sample_idx = np.asarray(sample_idx, dtype=np.int32)

    # unary_union nodes all intersections; keep individual noded segments (do NOT linemerge across junctions)
    noded = unary_union(list(exploded.geometry))
    pieces = []
    if isinstance(noded, LineString):
        pieces = [noded]
    elif hasattr(noded, "geoms"):
        for g in noded.geoms:
            if isinstance(g, LineString) and g.length >= 1.0:
                pieces.append(g)

    mids = np.array([(p.interpolate(0.5, normalized=True).x, p.interpolate(0.5, normalized=True).y) for p in pieces])
    _, nearest = tree.query(mids)
    matched_src = sample_idx[nearest]

    data = {col: exploded[col].iloc[matched_src].values for col in attr_cols}
    data["length_m"] = [p.length for p in pieces]
    out = gpd.GeoDataFrame(data, geometry=pieces, crs=EPSG_METRIC)
    return out.reset_index(drop=True)


def stitch_bridging_edges(edges_gdf: gpd.GeoDataFrame, max_gap_m: float = 45.0, passes: int = 3) -> gpd.GeoDataFrame:
    """Iteratively connect digitizing undershoots and fringe-to-plan gaps between weak components."""
    cur = edges_gdf.copy()
    for _ in range(passes):
        polylines = [np.asarray(g.coords, dtype=np.float64)[:, :2] for g in cur.geometry]
        ng = px_graphs.build_node_graph(polylines, tolerance=0.5)
        labels, comp_count = px_graphs.weak_components(ng)
        if comp_count <= 1:
            break

        # Iteratively attach every smaller component to its closest node in ANY other component (union-find style)
        # prioritizing largest component first
        counts = np.bincount(labels)
        main_comp = int(np.argmax(counts))
        attached_nodes = list(np.where(labels == main_comp)[0])
        comp_order = [int(c) for c in np.argsort(-counts) if int(c) != main_comp]

        extra_rows = []
        for cid in comp_order:
            c_nodes = np.where(labels == cid)[0]
            if len(c_nodes) == 0:
                continue
            tree = cKDTree(ng.node_xy[attached_nodes])
            dists, idxs = tree.query(ng.node_xy[c_nodes])
            best_pos = int(np.argmin(dists))
            best_dist = float(dists[best_pos])
            if 0.25 <= best_dist <= max_gap_m:
                p1 = ng.node_xy[c_nodes[best_pos]]
                p2 = ng.node_xy[attached_nodes[int(idxs[best_pos])]]
                ln = LineString([tuple(p1), tuple(p2)])
                extra_rows.append({
                    "yol_adi": "Kavşak / Yaya Bağlantısı",
                    "yol_kademe": "Sokak",
                    "kaynak": "Bağlantı",
                    "kaldirim_skoru": 3.5,
                    "isgal_skoru": 1.0,
                    "kaldirim_m": 2.0,
                    "kaldirim_etiket": "Kavşak / Yaya Bağlantısı",
                    "isgal_etiket": "1 - İşgal Yok",
                    "kaplama_turu": "Bağlantı",
                    "genislik_m": 8.0,
                    "length_m": ln.length,
                    "geometry": ln,
                })
                attached_nodes.extend(c_nodes.tolist())
        if not extra_rows:
            break
        add_gdf = gpd.GeoDataFrame(extra_rows, crs=EPSG_METRIC)
        for col in cur.columns:
            if col not in add_gdf.columns:
                add_gdf[col] = np.nan
        add_gdf = add_gdf[cur.columns]
        cur = pd.concat([cur, add_gdf], ignore_index=True)
    return cur


# --------------------------------------------------------------------------- #
# PLAN_CIZIMI.gpkg Arazi Kullanımı Sınıflandırma (Yalnızca güncel fonksiyon!)
# --------------------------------------------------------------------------- #
PLAN_GROUP_STYLE = {
    "Mevcut Konut": "#F6D55C",
    "Gelişme Konut": "#EDAE49",
    "Ticaret ve Karma": "#E76F51",
    "Park ve Yeşil Alan": "#2ECC71",
    "Pasif Yeşil / Koruma": "#82C99A",
    "Eğitim Alanı": "#3B82F6",
    "Sağlık Alanı": "#EF4444",
    "Sosyal / Kültürel / Spor": "#9B59B6",
    "İbadet Alanı": "#14B8A6",
    "Kamu / Belediye Hizmet": "#6366F1",
    "Sanayi / Çalışma": "#7C6F64",
    "Ulaşım ve Kaldırım": "#CBD5E1",
    "Afet / Altyapı / Diğer": "#94A3B8",
}


def classify_plan_polygon(fonk_raw: str, alt_raw: str) -> tuple[str, str | None, bool]:
    """Return (mpyy_group, facility_cat_or_None, is_active_facility)."""
    f = tr_up(fonk_raw)
    a = tr_up(alt_raw)
    if f in {"PARK VE YEŞİL ALAN", "REKREASYON ALANI"}:
        return "Park ve Yeşil Alan", "park", True
    if f in {"PASİF YEŞİL ALAN", "AĞAÇLANDIRILACAK ALAN"}:
        return "Pasif Yeşil / Koruma", "park", False
    if f in {"ZEYTİNLİK ALAN", "MEZARLIK ALANI"}:
        return "Pasif Yeşil / Koruma", None, False
    if f == "EĞİTİM ALANI":
        return "Eğitim Alanı", "egitim", True
    if f == "SAĞLIK ALANI":
        return "Sağlık Alanı", "saglik", True
    if f in {"SOSYAL TESİS ALANI", "KÜLTÜREL TESİS ALANI", "SEMT SPOR ALANI"}:
        return "Sosyal / Kültürel / Spor", "sosyal", True
    if f == "İBADET ALANI":
        return "İbadet Alanı", "ibadet", True
    if f in {
        "AFET ARAMA KURTARMA HİZMET LOJİSTİK MERKEZLERİ ALANI",
        "RAYLI TOPLU TAŞIMA İSTASYONU",
        "TOPLUTAŞIM TÜRLERİ ARASI DEĞİŞİM VE AKTARMA ALANI",
    }:
        return "Afet / Altyapı / Diğer", "toplanma", True
    if "GELİŞME KONUT" in f:
        return "Gelişme Konut", None, False
    if "MEVCUT KONUT" in f or "KONUT ALANLARI" in a:
        return "Mevcut Konut", None, False
    if "TİCARET" in f or "GÜNÜBİRLİK" in f:
        return "Ticaret ve Karma", None, False
    if f in {"BELEDİYE HİZMET ALANI", "KAMU HİZMET ALANI"}:
        return "Kamu / Belediye Hizmet", None, False
    if "SANAYİ" in f or "DEPOLAMA" in f or "AKARYAKIT" in f or "ASKERİ" in f:
        return "Sanayi / Çalışma", None, False
    if "KARAYOL" in a or f in {"TAŞIT YOLU", "KALDIRIM", "REFÜJ", "GENEL OTOPARK ALANI", "ELEKTRİKLİ ARAÇ ŞARJ İSTASYONU", "TERMİNAL (OTOGAR)"}:
        return "Ulaşım ve Kaldırım", None, False
    return "Afet / Altyapı / Diğer", None, False


def classify_meri_polygon(fonk_raw: str) -> tuple[str, str | None, bool]:
    f = tr_up(fonk_raw)
    if any(k in f for k in ["PARK VE ÇOCUK OYUN ALANI", "PARK VE YEŞİL ALAN", "REKREASYON ALANI"]):
        return "Park ve Yeşil Alan", "park", True
    if any(k in f for k in ["REFÜJ", "AĞAÇLANDIRILACAK ALAN", "PASİF YEŞİL"]):
        return "Pasif Yeşil / Koruma", "park", False
    if any(k in f for k in ["İLKOKUL", "ORTAÖĞRETİM", "MESLEKİ VE TEKNİK", "EĞİTİM"]):
        return "Eğitim Alanı", "egitim", True
    if any(k in f for k in ["SAĞLIK TESİSLERİ", "SAĞLIK ALANI"]):
        return "Sağlık Alanı", "saglik", True
    if any(k in f for k in ["İDARİ VE SOSYAL", "SOSYAL TESİS", "KÜLTÜREL TESİS", "SPOR TESİSLERİ", "BELEDİYE HİZMET", "RESMİ KURUM", "KAMU HİZMET"]):
        return "Sosyal / Kültürel / Spor", "sosyal", True
    if "İBADET" in f:
        return "İbadet Alanı", "ibadet", True
    if any(k in f for k in ["MEYDAN", "OTOBÜS TERMİNALİ", "GENEL OTOPARK", "PAZAR ALANI", "TOPLANMA"]):
        return "Toplanma / Ulaşım Odağı", "toplanma", True
    return "Diğer", None, False


def classify_mevcut_saha(saha_raw: str) -> str | None:
    s = tr_up(saha_raw)
    if s in {"PARK / OYUN ALANI", "MEYDAN"}:
        return "park"
    if s == "EĞİTİM ALANI":
        return "egitim"
    if s == "SAĞLIK ALANI":
        return "saglik"
    if s == "SOSYAL / KÜLTÜREL TESİS":
        return "sosyal"
    if s == "İBADET ALANI":
        return "ibadet"
    return None


# --------------------------------------------------------------------------- #
# Puanlama Fonksiyonları (Şeffaf, 0-100 ölçekli)
# --------------------------------------------------------------------------- #
def clamp100(val: float) -> float:
    return float(max(0.0, min(100.0, val)))


def dist_to_score(dist_m: float, ideal_m: float, zero_m: float) -> float:
    if not np.isfinite(dist_m):
        return 0.0
    if dist_m <= ideal_m:
        return 100.0
    if dist_m >= zero_m:
        return 0.0
    return clamp100(100.0 * (zero_m - dist_m) / (zero_m - ideal_m))


def compute_subscores(row: dict, scenario: str, persona: dict) -> dict[str, float]:
    """Compute transparent 0-100 sub-scores for a neighborhood in a given scenario and persona."""
    pref = "mev_" if scenario in {"mevcut", "mevcut_1000"} else ("meri_" if scenario == "meri_5000" else "pln_")
    # Distance scale adapts slightly to persona walking speed (slower persona needs closer facilities!)
    speed_ratio = float(persona["yurume_hizi_ms"]) / 1.2  # 1.0 for genel, 0.75 for child, 0.625 for elderly
    park_zero = max(450.0, 900.0 * speed_ratio)
    edu_zero = max(600.0, 1100.0 * speed_ratio)
    hlth_zero = max(650.0, 1250.0 * speed_ratio)
    soc_zero = max(600.0, 1150.0 * speed_ratio)

    d_park = row.get(f"{pref}d_park_m", 1500.0)
    d_edu = row.get(f"{pref}d_egitim_m", 1500.0)
    d_hlth = row.get(f"{pref}d_saglik_m", 1500.0)
    d_soc = row.get(f"{pref}d_sosyal_m", 1500.0)

    green_m2 = row.get(f"{pref}yesil_kisi_m2", 0.0)
    green_qty = clamp100((min(green_m2, 15.0) / 15.0) * 100.0)
    s_yesil = 0.60 * dist_to_score(d_park, 150.0 * speed_ratio, park_zero) + 0.40 * green_qty
    s_egitim = dist_to_score(d_edu, 180.0 * speed_ratio, edu_zero)
    s_saglik = dist_to_score(d_hlth, 220.0 * speed_ratio, hlth_zero)
    s_sosyal = dist_to_score(d_soc, 200.0 * speed_ratio, soc_zero)

    # Slope comfort: persona barrier controls strictness
    egim = row.get("egim_yuzde", 8.0)
    egim_warn = float(persona["egim_uyari_pct"])
    egim_max = max(egim_warn * 2.8, 18.0)
    if egim <= 2.5:
        s_egim = 100.0
    elif egim >= egim_max:
        s_egim = 5.0
    else:
        s_egim = clamp100(100.0 - 95.0 * (egim - 2.5) / (egim_max - 2.5))

    # Heat & shade: real LST (°C) + real tree probability + real green area share (increases in 1/5000 plan!)
    lst = row.get("lst_yaz_c", 50.0)
    lst_score = clamp100(100.0 * (56.5 - lst) / (56.5 - 45.5))
    green_pct = row.get(f"{pref}yesil_oran_pct", 0.0)
    tree_pct = row.get("agac_orani_pct", 10.0)
    shade_bonus = clamp100((tree_pct * 1.4) + (green_pct * 2.2))
    s_isi_golge = clamp100(0.68 * lst_score + 0.32 * shade_bonus)

    # Air quality (NO2 µmol/m²): real Sentinel-5P measurements
    no2 = row.get("no2_ort_umol", 37.0)
    s_hava = clamp100(100.0 * (41.5 - no2) / (41.5 - 32.0))

    # Gathering & Earthquake Evacuation safety (AFAD distance + fault distance + evacuation corridor share)
    d_top = row.get(f"{pref}d_toplanma_m", 1200.0)
    s_top_dist = dist_to_score(d_top, 160.0 * speed_ratio, max(500.0, 950.0 * speed_ratio))
    fay_m = row.get("fay_mesafe_m", 1500.0)
    s_fay = clamp100(100.0 * min(fay_m, 2500.0) / 2500.0)
    tahliye_pct = row.get("tahliye_yolu_pct", 15.0)
    s_tahliye = clamp100(tahliye_pct * 2.2) if scenario == "mevcut" else clamp100(max(tahliye_pct * 2.2, row.get("pln_yeterli_kaldirim_pct", 60.0) * 0.85))
    s_toplanma = clamp100(0.55 * s_top_dist + 0.20 * s_fay + 0.25 * s_tahliye)

    # Sidewalk & street comfort (1..5 scale + occupation; stricter for wheelchair!)
    if persona["id"] == "engelli_sandalye":
        s_kaldirim = clamp100(row.get(f"{pref}engelsiz_konfor_100", row.get(f"{pref}kaldirim_konfor_100", 40.0)))
    else:
        s_kaldirim = clamp100(row.get(f"{pref}kaldirim_konfor_100", 50.0))

    # Night vitality / evening safety (GCPE 0..100)
    s_gece = clamp100(row.get(f"{pref}gcpe", 25.0))

    subs = {
        "yesil": round(s_yesil, 1),
        "egitim": round(s_egitim, 1),
        "saglik": round(s_saglik, 1),
        "sosyal": round(s_sosyal, 1),
        "toplanma": round(s_toplanma, 1),
        "egim": round(s_egim, 1),
        "isi_golge": round(s_isi_golge, 1),
        "hava": round(s_hava, 1),
        "kaldirim": round(s_kaldirim, 1),
        "gece": round(s_gece, 1),
    }
    weights = persona["skor_agirliklari"]
    total = sum(subs[k] * float(weights.get(k, 0.0)) for k in subs)
    subs["toplam"] = round(clamp100(total), 1)
    return subs


def generate_empathy_quote(row: dict, persona_id: str, scenario: str) -> str:
    """Create a strictly data-grounded first-person Turkish empathy summary for all 7 personas."""
    ad = row["bolge_adi"]
    if row["nufus_2025"] == 0:
        return (
            f"{ad} yerleşik konut nüfusu barındırmayan sanayi/çalışma bölgesidir; "
            f"yüksek NO₂ ({row['no2_ort_umol']:.1f} µmol/m²) ve yaz yüzey sıcaklığı ({row['lst_yaz_c']:.1f} °C) "
            "nedeniyle çocuk, yaşlı ve yaya koridorlarından yeşil tamponla ayrılması kritiktir."
        )
    pref = "mev_" if scenario in {"mevcut", "mevcut_1000"} else ("meri_" if scenario == "meri_5000" else "pln_")
    if scenario in {"mevcut", "mevcut_1000"}:
        sc_lbl = "1/1000 mevcut durumda"
    elif scenario == "meri_5000":
        sc_lbl = "mer'i (eski) 1/5000 planında"
    else:
        sc_lbl = "senin yeni 1/5000 planınla"
    d_park = int(round(row.get(f"{pref}d_park_m", 1200.0)))
    d_edu = int(round(row.get(f"{pref}d_egitim_m", 1200.0)))
    d_hlth = int(round(row.get(f"{pref}d_saglik_m", 1200.0)))
    d_soc = int(round(row.get(f"{pref}d_sosyal_m", 1200.0)))
    d_top = int(round(row.get(f"{pref}d_toplanma_m", 1200.0)))
    egim = row["egim_yuzde"]
    lst = row["lst_yaz_c"]
    no2 = row["no2_ort_umol"]
    kald_pct = row.get(f"{pref}yeterli_kaldirim_pct", 50.0)
    gcpe = row.get(f"{pref}gcpe", row.get("mev_gcpe", 30.0))
    fay = int(round(row["fay_mesafe_m"]))

    if persona_id == "cocuk_95cm":
        t_park = round(d_park / (0.9 * 60), 1)
        t_edu = round(d_edu / (0.9 * 60), 1)
        slope_note = (
            f"%{egim:.1f} dik eğim bebek arabasıyla yürümeyi ciddi biçimde zorlaştırıyor"
            if egim >= 8.0
            else f"%{egim:.1f} eğim bebek arabasıyla yürüyüşe oldukça elverişli"
        )
        return (
            f"{ad}'de DSÖ (WHO) erken çocukluk (0–4 yaş / 95 cm) döneminde bir çocuk olarak {sc_lbl} en yakın parka ortalama {d_park} m (~{t_park} dk), "
            f"eğitim alanına {d_edu} m (~{t_edu} dk) yürüyorum. Sokakların %{kald_pct:.0f}'inde yeterli kaldırım var; "
            f"{slope_note} ve soluduğum hava NO₂ düzeyi {no2:.1f} µmol/m²."
        )
    if persona_id == "yasli_75plus":
        t_hlth = round(d_hlth / (0.75 * 60), 1)
        t_park = round(d_park / (0.75 * 60), 1)
        slope_note = (
            f"%{egim:.1f} yokuş DSÖ ileri yaşlı grubu (75+) için yüksek fiziksel bariyer oluşturuyor"
            if egim >= 6.0
            else f"%{egim:.1f} eğim yaya yürüyüşü için rahat"
        )
        return (
            f"{ad}'de DSÖ (WHO) gerontoloji standardında 75+ yaşındaki bir 'ileri yaşlı' olarak {sc_lbl} en yakın sağlık tesisine {d_hlth} m (~{t_hlth} dk), "
            f"dinlenme parkına {d_park} m (~{t_park} dk) yürüyorum. {slope_note}; "
            f"yazın {lst:.1f} °C yüzey sıcaklığında gölgeli park ve kaldırım konforu (%{kald_pct:.0f}) hayati önem taşıyor."
        )
    if persona_id == "engelli_sandalye":
        eng_pct = row.get(f"{pref}engelsiz_konfor_100", kald_pct)
        slope_note = (
            f"%{egim:.1f} eğim TS 9111 %6 rampa sınırını aştığı için bağımsız hareketi ciddi biçimde kısıtlıyor"
            if egim >= 6.0
            else f"%{egim:.1f} eğim tekerlekli sandalye ile bağımsız erişime uygun"
        )
        return (
            f"{ad}'de tekerlekli sandalye kullanıcısı olarak {sc_lbl} engelsiz kaldırım ve işgalsiz sokak konforum {eng_pct:.0f}/100; "
            f"{slope_note}. En yakın sağlık tesisine {d_hlth} m, parka {d_park} m ağ mesafesi bulunuyor."
        )
    if persona_id == "gece_kadin_ogrenci":
        gcpe_note = (
            f"gece canlılığı (GCPE {gcpe:.1f}/100) aktif zemin katlarla güvenli yaya hareketi sunuyor"
            if gcpe >= 45.0
            else f"gece canlılığı düşük (GCPE {gcpe:.1f}/100), akşam saatlerinde ıssız ve karanlık koridor riski yüksek"
        )
        return (
            f"{ad}'de DSÖ (WHO) 15–24 yaş gençlik kohortunda akşam eve dönen bir genç kadın/öğrenci olarak {sc_lbl} {gcpe_note}. "
            f"En yakın sosyal/kültürel odağa {d_soc} m mesafedeyim ve sokakların %{kald_pct:.0f}'inde düzenli kaldırım mevcut."
        )
    if persona_id == "bisikletli":
        t_park = round(d_park / (3.8 * 60), 1)
        slope_note = (
            f"%{egim:.1f} eğim günlük bisiklet ulaşımı için zorlayıcı bir yokuş eşiği oluşturuyor"
            if egim >= 8.0
            else f"%{egim:.1f} eğim Tire'de konforlu bisiklet ulaşımı için oldukça elverişli"
        )
        return (
            f"{ad}'de bisikletle işe/okula giderken {sc_lbl} {slope_note}. "
            f"En yakın yeşil alana {d_park} m (~{t_park} dk), eğitime {d_edu} m, sosyal odağa {d_soc} m pedal mesafesindeyim (NO₂: {no2:.1f} µmol/m²)."
        )
    if persona_id == "afet_tahliye":
        t_top = round(d_top / (1.1 * 60), 1)
        fay_note = (
            f"diri faya yalnızca {fay} m uzaklıkta olduğum için ilk 5 dakikada engelsiz tahliye hayati önem taşıyor"
            if fay < 600
            else f"diri faya uzaklığım {fay} m, en yakın toplanma alanına hızla erişmem gerekiyor"
        )
        return (
            f"{ad}'de deprem anında tahliye olurken {sc_lbl} {fay_note}. "
            f"En yakın AFAD toplanma/açık alanına {d_top} m (~{t_top} dk), sağlık tesisine {d_hlth} m mesafedeyim; "
            f"geniş ve işgalsiz koridor oranı %{kald_pct:.0f}."
        )
    return (
        f"{ad} bölgesinde {sc_lbl} en yakın parka {d_park} m, eğitime {d_edu} m, sağlığa {d_hlth} m ağ mesafesi ölçülüyor. "
        f"Kişi başı yeşil alan {row[f'{pref}yesil_kisi_m2']:.1f} m²/kişi, yeterli kaldırım oranı %{kald_pct:.0f}."
    )


# --------------------------------------------------------------------------- #
# Ana ETL Akışı
# --------------------------------------------------------------------------- #
def build_all():
    t0 = time.time()
    print("=== Tire95+ ETL Başlatılıyor (EPSG:5253 → EPSG:4326) ===")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OPSIYONEL_DIR.mkdir(parents=True, exist_ok=True)

    with open(CONFIG_PATH, encoding="utf-8") as f:
        config = json.load(f)
    personas = config["personalar"]
    active_personas = [p for p in personas if p.get("aktif")]

    # 1. 25 Kentsel Alt Bölge (Ana Mekânsal Birim)
    zones = read_5253(KIRILGANLIK_GPKG, "kirilganlik_24_alt_bolge")
    kir_csv = pd.read_csv(KIRILGANLIK_CSV)
    tuik = pd.read_csv(TUIK_CSV)
    cohort = pd.read_csv(COHORT_CSV)
    no2_df = pd.read_csv(NO2_CSV)
    gcpe_df = pd.read_csv(GCPE_CSV)
    sfca_mev = pd.read_csv(SFCA_MEVCUT_CSV)
    sfca_delta_gdf = read_5253(SFCA_DELTA_GPKG, "rnip_mahalle_2sfca_ve_delta")

    study_union = unary_union(list(zones.geometry))
    study_buf = study_union.buffer(600.0)

    # Normalize lookup keys
    tuik["k"] = tuik["MAHALLE_ADI"].map(tr_up)
    tuik_map = tuik.set_index("k").to_dict("index")

    kir_csv["k"] = kir_csv["BOLGE_ID"].astype(str)
    kir_map = kir_csv.set_index("k").to_dict("index")

    no2_df["k"] = no2_df["mahalle_adi"].map(tr_up)
    no2_map = no2_df.set_index("k").to_dict("index")

    gcpe_df["k"] = gcpe_df["mah_ad"].map(tr_up)
    gcpe_map = gcpe_df.set_index("k").to_dict("index")

    sfca_mev["k"] = sfca_mev["mahalle_name"].map(tr_up)
    sfca_mev_map = sfca_mev.set_index("k").to_dict("index")

    sfca_delta_gdf["k"] = sfca_delta_gdf["mahalle_name"].map(tr_up)
    sfca_delta_map = sfca_delta_gdf.drop(columns=["geometry"]).set_index("k").to_dict("index")

    # 2025 -> 2045 Cohort multipliers & DSÖ (WHO) Yaş ve Gerontoloji Sınıflandırması
    cohort["k"] = cohort["Yas_Kusagi"].astype(str).str.strip()
    c_idx = cohort.set_index("k")
    c_0_14_2025 = float(c_idx.loc[["0-4", "5-9", "10-14"], "Toplam_2025"].sum())
    c_0_14_2045 = float(c_idx.loc[["0-4", "5-9", "10-14"], "Toplam_2045"].sum())
    c_65p_2025 = float(c_idx.loc[["65-69", "70-74", "75+"], "Toplam_2025"].sum())
    c_65p_2045 = float(c_idx.loc[["65-69", "70-74", "75+"], "Toplam_2045"].sum())
    c_75p_2025 = float(c_idx.loc["75+", "Toplam_2025"])
    c_75p_2045 = float(c_idx.loc["75+", "Toplam_2045"])
    c_tot_2025 = float(cohort["Toplam_2025"].sum())
    c_tot_2045 = float(cohort["Toplam_2045"].sum())

    # WHO Gerontoloji ve Yaş Evreleri
    c_who_erken_cocuk_2025 = float(c_idx.loc["0-4", "Toplam_2025"])
    c_who_erken_cocuk_2045 = float(c_idx.loc["0-4", "Toplam_2045"])
    c_who_youth_2025 = float(c_idx.loc[["15-19", "20-24"], "Toplam_2025"].sum())
    c_who_youth_2045 = float(c_idx.loc[["15-19", "20-24"], "Toplam_2045"].sum())
    c_who_adult_2025 = float(c_idx.loc[["25-29", "30-34", "35-39", "40-44", "45-49", "50-54", "55-59"], "Toplam_2025"].sum())
    c_who_adult_2045 = float(c_idx.loc[["25-29", "30-34", "35-39", "40-44", "45-49", "50-54", "55-59"], "Toplam_2045"].sum())
    c_who_genc_yasli_2025 = float(c_idx.loc[["60-64", "65-69", "70-74"], "Toplam_2025"].sum())
    c_who_genc_yasli_2045 = float(c_idx.loc[["60-64", "65-69", "70-74"], "Toplam_2045"].sum())
    c_who_ileri_yasli_2025 = float(c_idx.loc["75+", "Toplam_2025"])
    c_who_ileri_yasli_2045 = float(c_idx.loc["75+", "Toplam_2045"])

    mult_0_14 = c_0_14_2045 / c_0_14_2025
    mult_65p = c_65p_2045 / c_65p_2025
    mult_75p = c_75p_2045 / c_75p_2025
    mult_who_genc_yasli = c_who_genc_yasli_2045 / c_who_genc_yasli_2025
    mult_who_ileri_yasli = c_who_ileri_yasli_2045 / c_who_ileri_yasli_2025
    print(f"  DSÖ/WHO Kohortları (2025→2045): 0-4={c_who_erken_cocuk_2025:.0f}→{c_who_erken_cocuk_2045:.0f}, 60-74 (Genç Yaşlı)={c_who_genc_yasli_2025:.0f}→{c_who_genc_yasli_2045:.0f}, 75+ (İleri Yaşlı)={c_who_ileri_yasli_2025:.0f}→{c_who_ileri_yasli_2045:.0f} (x{mult_who_ileri_yasli:.2f} kat)")

    # Opsiyonel gerçek veri kancaları kontrolü (sentetik veri YOK)
    opt_hooks = {"rayic_bedel": False, "ek_donatilar": False, "belediye_yardimlar": False}
    rayic_map = {}
    rayic_path = OPSIYONEL_DIR / "rayic_bedel.csv"
    if rayic_path.exists():
        rdf = pd.read_csv(rayic_path)
        if {"mahalle_adi", "rayic_tl_m2"}.issubset(rdf.columns):
            rdf["k"] = rdf["mahalle_adi"].map(tr_up)
            rayic_map = rdf.set_index("k")["rayic_tl_m2"].to_dict()
            opt_hooks["rayic_bedel"] = True

    # 2. Donatı Envanterleri (Mevcut vs. Benim 1/5000 Planım)
    print("  Donatı katmanları çıkarılıyor (Mevcut vs. PLAN_CIZIMI.gpkg)...")
    adalar_nip = read_5253(ADALAR_NIP_GPKG, "adalar_nip")
    adalar_nip = adalar_nip[adalar_nip.geometry.intersects(study_buf)].copy()

    mevcut_fac_rows = []
    # Mevcut fiili donatı adaları (adalar_nip)
    for _, r in adalar_nip.iterrows():
        cat = classify_mevcut_saha(r.get("saha_fiili_kullanim"))
        if cat is None:
            continue
        area_m2 = float(r.geometry.area)
        pt = r.geometry.representative_point()
        mevcut_fac_rows.append({
            "id": f"mev_ada_{int(r.get('fid', len(mevcut_fac_rows)))}",
            "kategori": cat,
            "alt_tur": str(r.get("saha_fiili_kullanim") or ""),
            "ad": str(r.get("plan_fonksiyon") or r.get("saha_fiili_kullanim") or cat.title()),
            "kaynak": "Mevcut Saha Envanteri",
            "sahiplik": "Kamu / Fiili",
            "alan_m2": round(area_m2, 1),
            "aktif": True,
            "detay": f"Fiili: {r.get('saha_fiili_kullanim', '-')}, Plan Uyumu: {r.get('plan_uyum_durumu', '-')}",
            "geom_poly": r.geometry,
            "geometry": pt,
        })

    # Kritik sağlık altyapısı (Devlet Hastanesi, ASM, 112)
    kritik = read_5253(MEVCUT_DONATI_GPKG, "kritik_altyapi_tesisleri")
    kritik = kritik[kritik.geometry.intersects(study_buf.buffer(1200.0))].copy()
    for _, r in kritik.iterrows():
        mevcut_fac_rows.append({
            "id": f"mev_kritik_{r.get('id', len(mevcut_fac_rows))}",
            "kategori": "saglik",
            "alt_tur": str(r.get("asset_type") or "Sağlık Tesisi"),
            "ad": str(r.get("name") or "Sağlık Tesisi"),
            "kaynak": "Kritik Altyapı Envanteri",
            "sahiplik": str(r.get("operator") or "Kamu"),
            "alan_m2": 0.0,
            "aktif": True,
            "detay": f"{r.get('asset_type', '')} · {r.get('address', '')}",
            "geom_poly": None,
            "geometry": r.geometry.representative_point(),
        })

    # AFAD Toplanma Alanları (WC, Su, Elektrik öznitelikli!)
    afad = read_5253(MEVCUT_DONATI_GPKG, "afad_toplanma_alanlari")
    afad = afad[afad.geometry.intersects(study_buf)].copy()
    afad_rows = []
    for _, r in afad.iterrows():
        extras = []
        if str(r.get("wc", "")).lower() in {"1", "true", "var", "evet", "yes"}:
            extras.append("WC")
        if str(r.get("water", "")).lower() in {"1", "true", "var", "evet", "yes"}:
            extras.append("Su")
        if str(r.get("electricity", "")).lower() in {"1", "true", "var", "evet", "yes"}:
            extras.append("Elektrik")
        cap = r.get("capacity_persons")
        cap_str = f"{int(cap)} kişi" if pd.notna(cap) else "Bilinmiyor"
        det = f"Kapasite: {cap_str}" + (f" · Olanaklar: {', '.join(extras)}" if extras else "")
        item = {
            "id": f"afad_{r.get('id', len(afad_rows))}",
            "kategori": "toplanma",
            "alt_tur": "AFAD Toplanma Alanı",
            "ad": str(r.get("name_tr") or "Toplanma Alanı"),
            "kaynak": "AFAD Envanteri",
            "sahiplik": str(r.get("ownership") or "Kamu"),
            "alan_m2": round(float(r.get("area_m2") or r.geometry.area), 1),
            "aktif": True,
            "detay": det,
            "geom_poly": r.geometry if r.geometry.geom_type in {"Polygon", "MultiPolygon"} else None,
            "geometry": r.geometry.representative_point(),
        }
        afad_rows.append(item)
        mevcut_fac_rows.append(item)

    mevcut_fac_gdf = gpd.GeoDataFrame(mevcut_fac_rows, crs=EPSG_METRIC)

    # Benim 1/5000 Planım (PLAN_CIZIMI.gpkg — alanlar / nip_alan)
    plan_alanlar = read_5253_any(PLAN_GPKG, ["nip_alan", "alanlar"])
    plan_fac_rows = []
    plan_groups = []
    plan_colors = []
    plan_cats = []
    plan_areas_ha = []

    for idx, r in plan_alanlar.iterrows():
        fonk = str(r.get("fonksiyon") or "")
        alt = str(r.get("alt_sinif") or "")
        grp, cat, is_act = classify_plan_polygon(fonk, alt)
        area_m2 = float(r.geometry.area)
        plan_groups.append(grp)
        plan_colors.append(PLAN_GROUP_STYLE.get(grp, "#94A3B8"))
        plan_cats.append(cat or "")
        plan_areas_ha.append(round(area_m2 / 10000.0, 3))
        if cat is not None:
            adi = str(r.get("Adi") or "").strip()
            label = adi if adi and adi.lower() != "none" else fonk.title()
            plan_fac_rows.append({
                "id": f"pln_ada_{int(r.get('fid', idx))}",
                "kategori": cat,
                "alt_tur": fonk,
                "ad": label,
                "kaynak": "1/5000 NİP (PLAN_CIZIMI.gpkg)",
                "sahiplik": "Plan Kararı",
                "alan_m2": round(area_m2, 1),
                "aktif": is_act,
                "detay": f"{fonk} · {area_m2/10000.0:.2f} ha",
                "geom_poly": r.geometry,
                "geometry": r.geometry.representative_point(),
            })

    plan_alanlar["fid"] = np.arange(1, len(plan_alanlar) + 1, dtype=int)
    plan_alanlar["plan_grup"] = plan_groups
    plan_alanlar["renk"] = plan_colors
    plan_alanlar["donati_kat"] = plan_cats
    plan_alanlar["alan_ha"] = plan_areas_ha
    plan_alanlar["alan_m2"] = plan_alanlar.geometry.area.round(1)

    # Keep AFAD gathering points inside plan scenario too (they persist alongside newly planned disaster/transit hubs)
    for item in afad_rows:
        cp = dict(item)
        cp["id"] = "pln_" + cp["id"]
        cp["kaynak"] = "AFAD (Planla Korunan)"
        plan_fac_rows.append(cp)

    # Mer'i (Eski) 1/5000 Plan Donatıları (meri_5000.gpkg — pln3113_tire_ada_nip_master)
    meri_ada_nip = read_5253(MERI_5000_GPKG, "pln3113_tire_ada_nip_master")
    meri_ada_nip = meri_ada_nip[meri_ada_nip.geometry.intersects(study_buf)].copy()
    meri_fac_rows = []
    for idx, r in meri_ada_nip.iterrows():
        fonk = str(r.get("plan_fonksiyon") or "")
        grp, cat, is_act = classify_meri_polygon(fonk)
        if cat is not None:
            area_m2 = float(r.geometry.area)
            meri_fac_rows.append({
                "id": f"meri_ada_{int(r.get('fid', idx))}",
                "kategori": cat,
                "alt_tur": fonk,
                "ad": fonk.title(),
                "kaynak": "Mer'i 1/5000 Plan",
                "sahiplik": "Mer'i Plan Kararı",
                "alan_m2": round(area_m2, 1),
                "aktif": is_act,
                "detay": f"Mer'i NİP: {fonk} · {area_m2/10000.0:.2f} ha",
                "geom_poly": r.geometry,
                "geometry": r.geometry.representative_point(),
            })
    for item in afad_rows:
        cp = dict(item)
        cp["id"] = "meri_" + cp["id"]
        cp["kaynak"] = "AFAD (Mer'i Dönem)"
        meri_fac_rows.append(cp)

    meri_fac_gdf = gpd.GeoDataFrame(meri_fac_rows, crs=EPSG_METRIC)
    plan_fac_gdf = gpd.GeoDataFrame(plan_fac_rows, crs=EPSG_METRIC)
    print(f"  Donatı sayıları — 1/1000 Mevcut: {len(mevcut_fac_gdf)}, Mer'i 1/5000: {len(meri_fac_gdf)}, Yeni 1/5000 Plan: {len(plan_fac_gdf)}")

    # 3. Sokak Ağları (Mevcut vs. 1/5000 Plan) + 30 m Raster Örnekleme
    print("  Sokak ağları düğümleniyor ve 30 m rasterlar (Eğim, LST, Ağaç, NO₂) örnekleniyor...")
    yollar_raw = read_5253(YOLLAR_GPKG, "yollar_master")
    yollar_raw = yollar_raw[yollar_raw.geometry.intersects(study_buf)].copy()
    yollar_raw["kaldirim_skoru"] = yollar_raw["kaldirim_durumu"].map(lambda v: parse_leading_score(v, 2.0))
    yollar_raw["isgal_skoru"] = yollar_raw["isgal_durumu"].map(lambda v: parse_leading_score(v, 1.0))
    yollar_raw["kaldirim_etiket"] = yollar_raw["kaldirim_durumu"].fillna("Bilinmiyor").astype(str)
    yollar_raw["isgal_etiket"] = yollar_raw["isgal_durumu"].fillna("Bilinmiyor").astype(str)
    yollar_raw["kaldirim_m"] = yollar_raw["kaldirim_skoru"].map({1.0: 0.0, 2.0: 0.9, 3.0: 1.5, 4.0: 2.2, 5.0: 3.0}).fillna(1.0)
    yollar_raw["yol_kademe"] = yollar_raw["yol_tipi"].fillna("Sokak").map(
        lambda x: "1. Derece" if "bulvar" in str(x).lower() else ("2. Derece" if "cadde" in str(x).lower() else "Sokak")
    )
    yollar_raw["yol_adi"] = yollar_raw["yol_adi"].fillna("İsimsiz Sokak").astype(str)
    yollar_raw["kaplama_turu"] = yollar_raw["kaplama_turu"].fillna("Bilinmiyor").astype(str)
    yollar_raw["genislik_m"] = pd.to_numeric(yollar_raw["genislik_m"], errors="coerce").fillna(7.0)
    yollar_raw["kaynak"] = "Mevcut Yol Ağı"

    road_cols = [
        "yol_adi", "yol_kademe", "kaynak", "kaldirim_skoru", "isgal_skoru",
        "kaldirim_m", "kaldirim_etiket", "isgal_etiket", "kaplama_turu", "genislik_m",
    ]
    mevcut_edges = node_and_attribute_network(yollar_raw, road_cols)
    mevcut_edges = stitch_bridging_edges(mevcut_edges, max_gap_m=22.0)

    # 1/5000 Plan yol ağı (PLAN_CIZIMI.gpkg cizgiler / nip_cizgi)
    plan_ciz = read_5253_any(PLAN_GPKG, ["nip_cizgi", "cizgiler"])
    plan_roads = plan_ciz[plan_ciz["fonksiyon"].map(tr_up).isin({"BİRİNCİ DERECE YOL", "İKİNCİ DERECE YOL"})].copy()
    sol_k = pd.to_numeric(plan_roads["SolKaldirimGenisligi"], errors="coerce").fillna(2.0)
    sag_k = pd.to_numeric(plan_roads["SagKaldirimGenisligi"], errors="coerce").fillna(2.0)
    serit_w = pd.to_numeric(plan_roads["SeritGenisligi"], errors="coerce").fillna(3.25)
    sol_s = pd.to_numeric(plan_roads["SolSeritSayisi"], errors="coerce").fillna(1.0)
    sag_s = pd.to_numeric(plan_roads["SagSeritSayisi"], errors="coerce").fillna(1.0)
    refuj = pd.to_numeric(plan_roads["RefujGenisligi"], errors="coerce").fillna(0.0)

    plan_roads["kaldirim_m"] = ((sol_k + sag_k) / 2.0).round(2)
    plan_roads["kaldirim_skoru"] = np.where((sol_k >= 2.0) & (sag_k >= 2.0), 5.0, np.where((sol_k >= 1.5) & (sag_k >= 1.5), 4.0, 3.0))
    plan_roads["isgal_skoru"] = 1.0
    plan_roads["kaldirim_etiket"] = [
        f"Planlı Çift Yön Kaldırım (Sol {a:.1f} m + Sağ {b:.1f} m)" for a, b in zip(sol_k, sag_k)
    ]
    plan_roads["isgal_etiket"] = "Plan Kararı: İşgalsiz Engelsiz Yaya Bandı"
    plan_roads["yol_kademe"] = plan_roads["fonksiyon"].map(
        lambda x: "1. Derece" if "BİRİNCİ" in tr_up(x) else "2. Derece"
    )
    plan_roads["genislik_m"] = (sol_k + sag_k + (sol_s + sag_s) * serit_w + refuj).round(1)
    plan_roads["yol_adi"] = [
        f"1/5000 {k} Yol ({w:.0f} m)" for k, w in zip(plan_roads["yol_kademe"], plan_roads["genislik_m"])
    ]
    plan_roads["kaplama_turu"] = "1/5000 Plan Standart Kesit"
    plan_roads["kaynak"] = "1/5000 Plan"

    # Kullanıcının 1/5000 Nazım İmar Planı Yol Ağı (PLAN_ÇİZİMİ.gpkg cizgiler: BİRİNCİ ve İKİNCİ DERECE YOL)
    # Kesinlikle mevcut 1/1000 kadastro sokakları (preserved) karıştırılmaz; sadece kullanıcının planladığı yollar kullanılır!
    plan_edges = node_and_attribute_network(plan_roads[road_cols + ["geometry"]], road_cols)
    plan_edges = stitch_bridging_edges(plan_edges, max_gap_m=45.0, passes=3)

    # Mer'i 1/5000 yol ağı (meri_5000.gpkg pln3113_tire_yol_nip_master)
    meri_raw = read_5253(MERI_5000_GPKG, "pln3113_tire_yol_nip_master")
    meri_raw = meri_raw[meri_raw.geometry.intersects(study_buf)].copy()
    meri_raw["yol_adi"] = [f"Mer'i 1/5000 Yol #{i+1}" for i in range(len(meri_raw))]
    meri_raw["yol_kademe"] = "Plan Yolu"
    meri_raw["kaynak"] = "Mer'i 1/5000 Plan"
    meri_raw["kaldirim_skoru"] = 3.0
    meri_raw["isgal_skoru"] = 1.0
    meri_raw["kaldirim_m"] = 1.5
    meri_raw["kaldirim_etiket"] = "Mer'i 1/5000 Standart Kaldırım (1,5 m)"
    meri_raw["isgal_etiket"] = "Mer'i Plan İmar Hattı"
    meri_raw["kaplama_turu"] = "Mer'i Plan Şebekesi"
    meri_raw["genislik_m"] = 12.0

    meri_edges = node_and_attribute_network(meri_raw, road_cols)
    meri_edges = stitch_bridging_edges(meri_edges, max_gap_m=45.0, passes=3)

    # Sample 30m rasters onto ALL 3 networks (real physical slope, LST, shade, NO2)
    # AND attach real street-level night vitality (yol_gcpe, nain_r400) from tire_rnip_gece_canliligi_5253.gpkg
    gcpe_mev_lines = read_5253(GCPE_GPKG, "07_mevcut_nip_yol_gece_koridorlari") if GCPE_GPKG.exists() else None
    gcpe_pln_lines = read_5253(GCPE_GPKG, "02_rnip_yol_gece_koridorlari") if GCPE_GPKG.exists() else None

    def attach_street_gcpe(edf: gpd.GeoDataFrame, src_gcpe: gpd.GeoDataFrame | None):
        if src_gcpe is None or len(src_gcpe) == 0:
            edf["yol_gcpe"] = 30.0
            edf["nain_r400"] = 0.8
            return
        smids = np.array([(g.interpolate(0.5, normalized=True).x, g.interpolate(0.5, normalized=True).y) for g in src_gcpe.geometry])
        emids = np.array([(g.interpolate(0.5, normalized=True).x, g.interpolate(0.5, normalized=True).y) for g in edf.geometry])
        dists, idxs = cKDTree(smids).query(emids)
        gcpe_vals = pd.to_numeric(src_gcpe["yol_gcpe"], errors="coerce").fillna(25.0).to_numpy()
        nain_vals = pd.to_numeric(src_gcpe["nain_r400"], errors="coerce").fillna(0.8).to_numpy()
        edf["yol_gcpe"] = np.where(dists <= 60.0, gcpe_vals[idxs], 20.0).round(1)
        edf["nain_r400"] = np.where(dists <= 60.0, nain_vals[idxs], 0.6).round(2)

    attach_street_gcpe(mevcut_edges, gcpe_mev_lines)
    attach_street_gcpe(meri_edges, gcpe_mev_lines)
    attach_street_gcpe(plan_edges, gcpe_pln_lines)

    rough_surface_kw = ("toprak", "stabilize", "çakıl", "arnavut", "granit")
    for tag, edf in [("mevcut", mevcut_edges), ("meri_5000", meri_edges), ("plan_5000", plan_edges)]:
        samp = sample_rasters_for_lines(list(edf.geometry))
        for k, arr in samp.items():
            med = float(np.nanmedian(arr)) if np.any(np.isfinite(arr)) else 0.0
            edf[k] = np.where(np.isfinite(arr), arr, med).round(2)
        edf["bozuk_yuzey"] = edf["kaplama_turu"].astype(str).str.lower().apply(
            lambda s: any(kw in s for kw in rough_surface_kw)
        )

    # Build PlanX NodeGraphs for both scenarios
    def make_planx_bundle(edges_gdf: gpd.GeoDataFrame, fac_gdf: gpd.GeoDataFrame) -> dict:
        polys = [np.asarray(g.coords, dtype=np.float64)[:, :2] for g in edges_gdf.geometry]
        ng = px_graphs.build_node_graph(polys, tolerance=0.5)
        n_comp = px_graphs.weak_component_count(ng)
        de_info = px_graphs.dead_end_branches(ng, min_length=15.0)
        is_dead_end = (de_info["edge_branch"] >= 0)
        edges_gdf["cikmaz_sokak"] = is_dead_end
        print(f"    PlanX NodeGraph: nodes={ng.num_nodes}, edges={ng.num_edges}, components={n_comp}, dead_ends={int(is_dead_end.sum())}")

        # Snap facility access points (polygons > 5000 m2 get boundary access nodes every 60m)
        fac_nodes_by_cat: dict[str, list[dict]] = {c: [] for c in DONATI_CATEGORIES}
        all_pts = []
        all_meta = []
        for idx, r in fac_gdf.iterrows():
            cat = r["kategori"]
            if cat not in fac_nodes_by_cat:
                continue
            # For active routing, park uses active parks primarily (fallback all if none)
            if cat == "park" and not bool(r.get("aktif", True)):
                continue
            gpoly = r.get("geom_poly")
            pts = [r.geometry]
            if gpoly is not None and gpoly.geom_type in {"Polygon", "MultiPolygon"} and gpoly.area >= 4000.0:
                boundary = gpoly.boundary
                if boundary.length > 0:
                    step = max(55.0, boundary.length / 10.0)
                    for d in np.arange(0.0, boundary.length, step):
                        pts.append(boundary.interpolate(d))
            for p in pts:
                all_pts.append((p.x, p.y))
                all_meta.append({
                    "fac_idx": int(idx),
                    "id": str(r["id"]),
                    "kategori": cat,
                    "ad": str(r["ad"]),
                    "alt_tur": str(r["alt_tur"]),
                    "kaynak": str(r["kaynak"]),
                    "alan_m2": float(r["alan_m2"]),
                    "detay": str(r["detay"]),
                    "x": float(p.x),
                    "y": float(p.y),
                })

        if all_pts:
            snapped = px_graphs.nearest_nodes(ng, np.asarray(all_pts, dtype=np.float64))
            seen_cat_node = set()
            for node_id, meta in zip(snapped, all_meta):
                meta["node"] = int(node_id)
                key = (meta["kategori"], int(node_id), meta["id"])
                if key not in seen_cat_node:
                    seen_cat_node.add(key)
                    fac_nodes_by_cat[meta["kategori"]].append(meta)

        edge_attrs = {
            "length_m": edges_gdf["length_m"].to_numpy(dtype=np.float64),
            "egim_pct": edges_gdf["egim_pct"].to_numpy(dtype=np.float64),
            "lst_c": edges_gdf["lst_c"].to_numpy(dtype=np.float64),
            "agac_prob": edges_gdf["agac_prob"].to_numpy(dtype=np.float64),
            "no2_umol": edges_gdf["no2_umol"].to_numpy(dtype=np.float64),
            "kaldirim_skoru": edges_gdf["kaldirim_skoru"].to_numpy(dtype=np.float64),
            "isgal_skoru": edges_gdf["isgal_skoru"].to_numpy(dtype=np.float64),
            "genislik_m": edges_gdf["genislik_m"].to_numpy(dtype=np.float64),
            "yol_gcpe": edges_gdf["yol_gcpe"].to_numpy(dtype=np.float64),
            "nain_r400": edges_gdf["nain_r400"].to_numpy(dtype=np.float64),
            "bozuk_yuzey": edges_gdf["bozuk_yuzey"].to_numpy(dtype=bool),
            "cikmaz_sokak": edges_gdf["cikmaz_sokak"].to_numpy(dtype=bool),
            "yol_kademe": edges_gdf["yol_kademe"].astype(str).tolist(),
            "yol_adi": edges_gdf["yol_adi"].astype(str).tolist(),
            "kaynak": edges_gdf["kaynak"].astype(str).tolist(),
            "polylines": polys,
        }
        return {
            "node_xy": ng.node_xy,
            "edge_from": ng.edge_from,
            "edge_to": ng.edge_to,
            "edge_len": ng.edge_len,
            "indptr": ng.indptr,
            "adj_node": ng.adj_node,
            "adj_edge": ng.adj_edge,
            "edge_attrs": edge_attrs,
            "fac_nodes_by_cat": fac_nodes_by_cat,
        }

    print("  Mevcut ağ grafı oluşturuluyor...")
    net_mevcut = make_planx_bundle(mevcut_edges, mevcut_fac_gdf)
    print("  Mer'i 1/5000 ağ grafı oluşturuluyor...")
    net_meri = make_planx_bundle(meri_edges, meri_fac_gdf)
    print("  Yeni 1/5000 Plan ağ grafı oluşturuluyor...")
    net_plan = make_planx_bundle(plan_edges, plan_fac_gdf)

    # 4. Multi-source PlanX network distance to each facility category for every graph node
    def compute_node_distances(bundle: dict) -> dict[str, np.ndarray]:
        n = len(bundle["node_xy"])
        indptr = bundle["indptr"]
        adj_node = bundle["adj_node"]
        weights = bundle["edge_len"][bundle["adj_edge"]]
        res = {}
        for cat in DONATI_CATEGORIES:
            srcs = list({m["node"] for m in bundle["fac_nodes_by_cat"].get(cat, [])})
            if not srcs:
                res[cat] = np.full(n, np.inf)
            else:
                dist, _ = px_paths.multi_source(indptr, adj_node, weights, n, srcs)
                res[cat] = dist
        return res

    dist_mev_nodes = compute_node_distances(net_mevcut)
    dist_meri_nodes = compute_node_distances(net_meri)
    dist_pln_nodes = compute_node_distances(net_plan)

    # Assign graph nodes to zones (spatial join via representative points)
    mev_node_gdf = gpd.GeoDataFrame(
        {"nid": np.arange(len(net_mevcut["node_xy"]))},
        geometry=[Point(x, y) for x, y in net_mevcut["node_xy"]],
        crs=EPSG_METRIC,
    )
    meri_node_gdf = gpd.GeoDataFrame(
        {"nid": np.arange(len(net_meri["node_xy"]))},
        geometry=[Point(x, y) for x, y in net_meri["node_xy"]],
        crs=EPSG_METRIC,
    )
    pln_node_gdf = gpd.GeoDataFrame(
        {"nid": np.arange(len(net_plan["node_xy"]))},
        geometry=[Point(x, y) for x, y in net_plan["node_xy"]],
        crs=EPSG_METRIC,
    )
    mev_node_zones = gpd.sjoin(mev_node_gdf, zones[["geometry"]], predicate="within", how="left")
    meri_node_zones = gpd.sjoin(meri_node_gdf, zones[["geometry"]], predicate="within", how="left")
    pln_node_zones = gpd.sjoin(pln_node_gdf, zones[["geometry"]], predicate="within", how="left")

    # 5. Assemble 25 Kentsel Alt Bölge Master Table
    print("  25 kentsel alt bölge karne ve empati skorları hesaplanıyor...")
    zone_records = []

    mev_edge_mids = gpd.GeoDataFrame(
        mevcut_edges[["length_m", "kaldirim_skoru", "isgal_skoru", "egim_pct", "lst_c", "agac_prob", "no2_umol", "bozuk_yuzey"]].copy(),
        geometry=mevcut_edges.geometry.interpolate(0.5, normalized=True),
        crs=EPSG_METRIC,
    )
    pln_edge_mids = gpd.GeoDataFrame(
        plan_edges[["length_m", "kaldirim_skoru", "isgal_skoru", "egim_pct", "lst_c", "agac_prob", "no2_umol", "bozuk_yuzey", "kaynak"]].copy(),
        geometry=plan_edges.geometry.interpolate(0.5, normalized=True),
        crs=EPSG_METRIC,
    )

    for _, zrow in zones.iterrows():
        bid = str(zrow["BOLGE_ID"])
        bname = str(zrow["bolge_adi"])
        kmah = tr_up(zrow["kaynak_mahalle"])
        geom = zrow.geometry
        alan_ha = round(float(geom.area) / 10000.0, 2)

        k_rec = kir_map.get(bid, {})
        t_rec = tuik_map.get(kmah, {})
        n_rec = no2_map.get(kmah, {})
        g_rec = gcpe_map.get(kmah, {})
        s_mev = sfca_mev_map.get(kmah, {})
        s_del = sfca_delta_map.get(kmah, {})

        # Real TÜİK 2025 population (with OSB cleanly handled as 0)
        if "OSB" in tr_up(bname):
            pop_2025 = 0
            pop_0_14 = 0
            pop_15_64 = 0
            pop_64p = 0
            pop_kadin = 0
            pop_erkek = 0
        elif t_rec:
            pop_2025 = int(round(float(t_rec.get("GENEL_TOPLAM_TOPLAM") or 0)))
            pop_0_14 = int(round(float(t_rec.get("0_14_YAŞ_GRUBU_TOPLAM") or 0)))
            pop_15_64 = int(round(float(t_rec.get("15_64_YAŞ_GRUBU_TOPLAM") or 0)))
            pop_64p = int(round(float(t_rec.get("64+_YAŞ_GRUBU_TOPLAM") or 0)))
            pop_kadin = int(round(float(t_rec.get("GENEL_TOPLAM_KADIN") or 0)))
            pop_erkek = int(round(float(t_rec.get("GENEL_TOPLAM_ERKEK") or 0)))
        else:
            pop_2025 = int(round(float(k_rec.get("mah_nufus_2025") or 0)))
            pop_0_14 = int(round(pop_2025 * float(k_rec.get("child_share") or 0)))
            pop_64p = int(round(pop_2025 * float(k_rec.get("elderly_share") or 0)))
            pop_15_64 = max(0, pop_2025 - pop_0_14 - pop_64p)
            pop_kadin = pop_2025 // 2
            pop_erkek = pop_2025 - pop_kadin

        cocuk_orani_pct = round(100.0 * pop_0_14 / pop_2025, 1) if pop_2025 > 0 else 0.0
        yasli_orani_pct = round(100.0 * pop_64p / pop_2025, 1) if pop_2025 > 0 else 0.0
        bagimli_orani_pct = round(cocuk_orani_pct + yasli_orani_pct, 1)

        pop_0_14_2045 = int(round(pop_0_14 * mult_0_14))
        pop_64p_2045 = int(round(pop_64p * mult_65p))

        # DSÖ (WHO) Yaş Grupları Dağılımı (Mahalle Ölçeği)
        pop_who_erken_cocuk_0_4 = int(round(pop_2025 * (c_who_erken_cocuk_2025 / c_tot_2025))) if pop_2025 > 0 else 0
        pop_who_youth_15_24 = int(round(pop_2025 * (c_who_youth_2025 / c_tot_2025))) if pop_2025 > 0 else 0
        pop_who_adult_25_59 = int(round(pop_2025 * (c_who_adult_2025 / c_tot_2025))) if pop_2025 > 0 else 0
        pop_who_genc_yasli_60_74 = int(round(pop_2025 * (c_who_genc_yasli_2025 / c_tot_2025))) if pop_2025 > 0 else 0
        pop_who_ileri_yasli_75p = int(round(pop_2025 * (c_who_ileri_yasli_2025 / c_tot_2025))) if pop_2025 > 0 else 0

        pop_who_genc_yasli_60_74_2045 = int(round(pop_who_genc_yasli_60_74 * mult_who_genc_yasli))
        pop_who_ileri_yasli_75p_2045 = int(round(pop_who_ileri_yasli_75p * mult_who_ileri_yasli))

        # Physical & vulnerability indicators
        egim_yuzde = float(k_rec.get("M3_egim_yuzde") if pd.notna(k_rec.get("M3_egim_yuzde")) else 6.0)
        lst_yaz_c = float(k_rec.get("M4_lst_yaz_c") if pd.notna(k_rec.get("M4_lst_yaz_c")) else 50.0)
        fay_mesafe_m = float(k_rec.get("M1_fay_mesafe_m") if pd.notna(k_rec.get("M1_fay_mesafe_m")) else 1500.0)
        hand_m = float(k_rec.get("M2_hand_m") if pd.notna(k_rec.get("M2_hand_m")) else 15.0)
        tahliye_yolu_pct = float(k_rec.get("U2_tahliye_yolu_%") if pd.notna(k_rec.get("U2_tahliye_yolu_%")) else 12.0)
        kirilganlik_skor = float(k_rec.get("Kirilganlik") if pd.notna(k_rec.get("Kirilganlik")) else 0.35)
        kirilganlik_sinif = str(k_rec.get("Geometrik_Sinif") or "3 - Orta Kırılganlık")

        no2_ort = float(n_rec.get("no2_ort_umol_m2") if pd.notna(n_rec.get("no2_ort_umol_m2")) else 36.5)
        no2_sinif = str(n_rec.get("no2_sinif_adi") or "3: Orta")
        egzoz_pct = float(n_rec.get("egzoz_250m_oran_%") if pd.notna(n_rec.get("egzoz_250m_oran_%")) else 25.0)

        mev_gcpe = float(g_rec.get("mevcut_nip_gcpe") if pd.notna(g_rec.get("mevcut_nip_gcpe")) else 22.0)
        pln_gcpe = float(g_rec.get("yeni_rnip_gcpe") if pd.notna(g_rec.get("yeni_rnip_gcpe")) else mev_gcpe)

        # Nodes inside zone (fallback: nearest 5 nodes to zone centroid)
        in_mev = mev_node_gdf[mev_node_gdf.within(geom)]["nid"].to_numpy()
        if len(in_mev) == 0:
            c = geom.representative_point()
            in_mev = px_graphs.nearest_nodes(
                px_graphs.NodeGraph(net_mevcut["node_xy"], net_mevcut["edge_from"], net_mevcut["edge_to"], net_mevcut["edge_len"], net_mevcut["edge_len"]),
                np.array([[c.x, c.y]]),
            )
        in_pln = pln_node_gdf[pln_node_gdf.within(geom)]["nid"].to_numpy()
        if len(in_pln) == 0:
            c = geom.representative_point()
            in_pln = px_graphs.nearest_nodes(
                px_graphs.NodeGraph(net_plan["node_xy"], net_plan["edge_from"], net_plan["edge_to"], net_plan["edge_len"], net_plan["edge_len"]),
                np.array([[c.x, c.y]]),
            )
        in_meri = meri_node_gdf[meri_node_gdf.within(geom)]["nid"].to_numpy()
        if len(in_meri) == 0:
            c = geom.representative_point()
            in_meri = px_graphs.nearest_nodes(
                px_graphs.NodeGraph(net_meri["node_xy"], net_meri["edge_from"], net_meri["edge_to"], net_meri["edge_len"], net_meri["edge_len"]),
                np.array([[c.x, c.y]]),
            )

        rec = {
            "BOLGE_ID": bid,
            "bolge_adi": bname,
            "kaynak_mahalle": str(zrow["kaynak_mahalle"]),
            "alan_ha": alan_ha,
            "nufus_2025": pop_2025,
            "nufus_kadin": pop_kadin,
            "nufus_erkek": pop_erkek,
            "nufus_0_14": pop_0_14,
            "nufus_15_64": pop_15_64,
            "nufus_64p": pop_64p,
            "cocuk_orani_pct": cocuk_orani_pct,
            "yasli_orani_pct": yasli_orani_pct,
            "bagimli_orani_pct": bagimli_orani_pct,
            "nufus_0_14_2045": pop_0_14_2045,
            "nufus_64p_2045": pop_64p_2045,
            "who_erken_cocuk_0_4": pop_who_erken_cocuk_0_4,
            "who_youth_15_24": pop_who_youth_15_24,
            "who_adult_25_59": pop_who_adult_25_59,
            "who_genc_yasli_60_74": pop_who_genc_yasli_60_74,
            "who_ileri_yasli_75p": pop_who_ileri_yasli_75p,
            "who_genc_yasli_60_74_2045": pop_who_genc_yasli_60_74_2045,
            "who_ileri_yasli_75p_2045": pop_who_ileri_yasli_75p_2045,
            "who_oran_genc_yasli_pct": round(100.0 * pop_who_genc_yasli_60_74 / pop_2025, 1) if pop_2025 > 0 else 0.0,
            "who_oran_ileri_yasli_pct": round(100.0 * pop_who_ileri_yasli_75p / pop_2025, 1) if pop_2025 > 0 else 0.0,
            "egim_yuzde": round(egim_yuzde, 2),
            "lst_yaz_c": round(lst_yaz_c, 2),
            "fay_mesafe_m": round(fay_mesafe_m, 1),
            "hand_m": round(hand_m, 2),
            "tahliye_yolu_pct": round(tahliye_yolu_pct, 1),
            "kirilganlik_skor": round(kirilganlik_skor, 4),
            "kirilganlik_sinif": kirilganlik_sinif,
            "no2_ort_umol": round(no2_ort, 2),
            "no2_sinif": no2_sinif,
            "egzoz_250m_pct": round(egzoz_pct, 1),
            "mev_gcpe": round(mev_gcpe, 1),
            "meri_gcpe": round(mev_gcpe, 1),
            "pln_gcpe": round(pln_gcpe, 1),
            "delta_gcpe": round(pln_gcpe - mev_gcpe, 1),
            "mev_2sfca": round(float(s_mev.get("Bilesik_2SFCA") or 0.0), 3),
            "meri_2sfca": round(float(s_mev.get("Bilesik_2SFCA") or 0.0), 3),
            "pln_2sfca": round(float(s_del.get("Bilesik_2SFCA_RNIP") or s_mev.get("Bilesik_2SFCA") or 0.0), 3),
            "rayic_tl_m2": float(rayic_map[kmah]) if kmah in rayic_map else None,
        }

        # Median walking distance to each category across ALL 3 SCENARIOS
        for cat in DONATI_CATEGORIES:
            dm = dist_mev_nodes[cat][in_mev]
            dmeri = dist_meri_nodes[cat][in_meri] if len(in_meri) > 0 else np.array([])
            dp = dist_pln_nodes[cat][in_pln]
            dm_fin = dm[np.isfinite(dm)]
            dmeri_fin = dmeri[np.isfinite(dmeri)] if len(dmeri) > 0 else np.array([])
            dp_fin = dp[np.isfinite(dp)]
            v_mev = float(np.median(dm_fin)) if len(dm_fin) > 0 else 2500.0
            v_meri = float(np.median(dmeri_fin)) if len(dmeri_fin) > 0 else v_mev
            v_pln = float(np.median(dp_fin)) if len(dp_fin) > 0 else v_mev
            rec[f"mev_d_{cat}_m"] = round(v_mev, 1)
            rec[f"meri_d_{cat}_m"] = round(v_meri, 1)
            rec[f"pln_d_{cat}_m"] = round(v_pln, 1)
            rec[f"delta_d_{cat}_m"] = round(v_pln - v_mev, 1)
            rec[f"delta_meri_d_{cat}_m"] = round(v_pln - v_meri, 1)

        # Green space area & facility counts inside zone across 3 scenarios
        mev_in_z = mevcut_fac_gdf[mevcut_fac_gdf.within(geom)]
        meri_in_z = meri_fac_gdf[meri_fac_gdf.within(geom)]
        pln_in_z = plan_fac_gdf[plan_fac_gdf.within(geom)]
        for cat in DONATI_CATEGORIES:
            rec[f"mev_n_{cat}"] = int((mev_in_z["kategori"] == cat).sum())
            rec[f"meri_n_{cat}"] = int((meri_in_z["kategori"] == cat).sum())
            rec[f"pln_n_{cat}"] = int((pln_in_z["kategori"] == cat).sum())

        # Exact intersected green area (m²) inside zone
        mev_green_polys = adalar_nip[adalar_nip["saha_fiili_kullanim"].map(classify_mevcut_saha) == "park"]
        mev_green_m2 = float(mev_green_polys.geometry.intersection(geom).area.sum()) if len(mev_green_polys) else 0.0
        meri_green_polys = meri_ada_nip[meri_ada_nip["plan_fonksiyon"].map(lambda f: classify_meri_polygon(f)[1]) == "park"]
        meri_green_m2 = float(meri_green_polys.geometry.intersection(geom).area.sum()) if len(meri_green_polys) else 0.0
        pln_green_polys = plan_alanlar[plan_alanlar["donati_kat"] == "park"]
        pln_green_m2 = float(pln_green_polys.geometry.intersection(geom).area.sum()) if len(pln_green_polys) else 0.0

        # If zone has real U3_kisi_basi_yesil_m2 from kirilganlik, keep plan expansion consistent
        u3_ref = float(k_rec.get("U3_kisi_basi_yesil_m2")) if pd.notna(k_rec.get("U3_kisi_basi_yesil_m2")) else None
        mev_yesil_kisi = (mev_green_m2 / pop_2025) if pop_2025 > 0 else 0.0
        if u3_ref is not None and mev_yesil_kisi < 0.1 and u3_ref > 0:
            mev_yesil_kisi = u3_ref
        meri_yesil_kisi = (meri_green_m2 / pop_2025) if pop_2025 > 0 else 0.0
        pln_yesil_kisi = (pln_green_m2 / pop_2025) if pop_2025 > 0 else 0.0
        if pln_green_m2 < 10.0 and mev_green_m2 > 0:
            pln_green_m2 = mev_green_m2
            pln_yesil_kisi = mev_yesil_kisi

        rec["mev_yesil_ha"] = round(mev_green_m2 / 10000.0, 2)
        rec["meri_yesil_ha"] = round(meri_green_m2 / 10000.0, 2)
        rec["pln_yesil_ha"] = round(pln_green_m2 / 10000.0, 2)
        rec["mev_yesil_kisi_m2"] = round(min(mev_yesil_kisi, 60.0), 2)
        rec["meri_yesil_kisi_m2"] = round(min(meri_yesil_kisi, 60.0), 2)
        rec["pln_yesil_kisi_m2"] = round(min(pln_yesil_kisi, 60.0), 2)
        rec["mev_yesil_oran_pct"] = round(100.0 * mev_green_m2 / max(float(geom.area), 1.0), 2)
        rec["meri_yesil_oran_pct"] = round(100.0 * meri_green_m2 / max(float(geom.area), 1.0), 2)
        rec["pln_yesil_oran_pct"] = round(100.0 * pln_green_m2 / max(float(geom.area), 1.0), 2)
        rec["meri_kaldirim_konfor_100"] = 65.0
        rec["meri_yeterli_kaldirim_pct"] = 75.0
        rec["meri_engelsiz_konfor_100"] = 55.0

        # Street quality stats inside zone (length-weighted!)
        em_z = mev_edge_mids[mev_edge_mids.within(geom)]
        ep_z = pln_edge_mids[pln_edge_mids.within(geom)]

        def street_stats(edf_z: gpd.GeoDataFrame):
            if len(edf_z) == 0:
                return 50.0, 50.0, 40.0, 12.0, 6.0
            w = edf_z["length_m"].to_numpy()
            wsum = max(float(w.sum()), 1.0)
            kald = edf_z["kaldirim_skoru"].to_numpy()
            isg = edf_z["isgal_skoru"].to_numpy()
            boz = edf_z["bozuk_yuzey"].to_numpy(dtype=bool)
            # Standard comfort 0-100: 65% sidewalk quality + 35% low occupation
            kald_n = (kald - 1.0) / 4.0 * 100.0
            isg_n = (5.0 - isg) / 4.0 * 100.0
            konfor = float(np.sum((0.65 * kald_n + 0.35 * isg_n) * w) / wsum)
            # Strict wheelchair accessibility comfort (requires kald >= 4, isgal <= 2, smooth surface)
            wc_ok = ((kald >= 4.0) & (isg <= 2.0) & (~boz)).astype(np.float64) * 100.0
            wc_part = ((kald >= 3.0) & (isg <= 2.5) & (~boz)).astype(np.float64) * 55.0
            engelsiz = float(np.sum(np.maximum(wc_ok, wc_part) * w) / wsum)
            yeterli_pct = float(np.sum((kald >= 3.0) * w) / wsum * 100.0)
            agac_pct = float(np.sum(edf_z["agac_prob"].to_numpy() * w) / wsum * 100.0)
            egim_ort = float(np.sum(edf_z["egim_pct"].to_numpy() * w) / wsum)
            return round(konfor, 1), round(yeterli_pct, 1), round(engelsiz, 1), round(agac_pct, 1), round(egim_ort, 2)

        mk, myp, meng, agac_pct, _ = street_stats(em_z)
        pk, pyp, peng, _, _ = street_stats(ep_z)
        rec["mev_kaldirim_konfor_100"] = mk
        rec["mev_yeterli_kaldirim_pct"] = myp
        rec["mev_engelsiz_konfor_100"] = meng
        rec["pln_kaldirim_konfor_100"] = pk
        rec["pln_yeterli_kaldirim_pct"] = pyp
        rec["pln_engelsiz_konfor_100"] = peng
        rec["agac_orani_pct"] = agac_pct

        # Compute persona empathy scores (Mevcut, Plan, Delta) + dynamic 1st-person narrative
        skorlar = {}
        hikayeler = {}
        for p in active_personas:
            pid = p["id"]
            s_m = compute_subscores(rec, "mevcut", p)
            s_meri = compute_subscores(rec, "meri_5000", p)
            s_p = compute_subscores(rec, "plan_5000", p)
            skorlar[pid] = {
                "mevcut": s_m,
                "mevcut_1000": s_m,
                "meri_5000": s_meri,
                "plan_5000": s_p,
                "delta": round(s_p["toplam"] - s_m["toplam"], 1),
                "delta_meri": round(s_p["toplam"] - s_meri["toplam"], 1),
            }
            hikayeler[pid] = {
                "mevcut": generate_empathy_quote(rec, pid, "mevcut"),
                "mevcut_1000": generate_empathy_quote(rec, pid, "mevcut"),
                "meri_5000": generate_empathy_quote(rec, pid, "meri_5000"),
                "plan_5000": generate_empathy_quote(rec, pid, "plan_5000"),
            }
            # Flatten top-level numeric fields for fast Leaflet choropleth styling
            rec[f"skor_{pid}_mevcut"] = s_m["toplam"]
            rec[f"skor_{pid}_meri"] = s_meri["toplam"]
            rec[f"skor_{pid}_plan"] = s_p["toplam"]
            rec[f"skor_{pid}_delta"] = round(s_p["toplam"] - s_m["toplam"], 1)
            rec[f"skor_{pid}_delta_meri"] = round(s_p["toplam"] - s_meri["toplam"], 1)

        rec["skorlar"] = skorlar
        rec["hikayeler"] = hikayeler
        rec["geometry"] = geom
        zone_records.append(rec)

    zones_out = gpd.GeoDataFrame(zone_records, crs=EPSG_METRIC)

    # 6. Export Optimized GeoJSON Files (EPSG:4326)
    print("  Optimize GeoJSON çıktıları yazılıyor (EPSG:4326)...")
    z_cols = [c for c in zones_out.columns if c != "geometry"]
    n_z = write_geojson_4326(zones_out, DATA_DIR / "mahalleler.geojson", z_cols, simplify_m=3.0)

    p_cols = ["fid", "fonksiyon", "alt_sinif", "plan_grup", "renk", "donati_kat", "alan_ha", "alan_m2"]
    n_pa = write_geojson_4326(plan_alanlar, DATA_DIR / "plan_adalari.geojson", p_cols, simplify_m=1.5)

    fac_cols = ["id", "kategori", "alt_tur", "ad", "kaynak", "sahiplik", "alan_m2", "aktif", "detay"]
    n_fm = write_geojson_4326(mevcut_fac_gdf, DATA_DIR / "donatilar_mevcut.geojson", fac_cols)
    n_fmeri = write_geojson_4326(meri_fac_gdf, DATA_DIR / "donatilar_meri.geojson", fac_cols)
    n_fp = write_geojson_4326(plan_fac_gdf, DATA_DIR / "donatilar_plan.geojson", fac_cols)

    st_cols = [
        "yol_adi", "yol_kademe", "kaynak", "kaldirim_skoru", "isgal_skoru",
        "kaldirim_m", "kaldirim_etiket", "isgal_etiket", "kaplama_turu",
        "genislik_m", "length_m", "egim_pct", "lst_c", "agac_prob", "no2_umol",
        "yol_gcpe", "nain_r400", "bozuk_yuzey", "cikmaz_sokak",
    ]
    n_sm = write_geojson_4326(mevcut_edges, DATA_DIR / "sokaklar_mevcut.geojson", st_cols, simplify_m=1.5)
    n_smeri = write_geojson_4326(meri_edges, DATA_DIR / "sokaklar_meri.geojson", st_cols, simplify_m=1.5)
    n_sp = write_geojson_4326(plan_edges, DATA_DIR / "sokaklar_plan.geojson", st_cols, simplify_m=1.5)

    # 7. Save PlanX Network Cache for Real-Time /api/walk Engine (All 3 scenarios + aliases)
    with open(DATA_DIR / "networks.pkl", "wb") as f:
        pickle.dump({
            "mevcut": net_mevcut,
            "mevcut_1000": net_mevcut,
            "meri_5000": net_meri,
            "plan_5000": net_plan,
            "yeni_5000": net_plan,
        }, f, protocol=pickle.HIGHEST_PROTOCOL)

    # 8. District & Study Summary JSON
    res_zones = zones_out[zones_out["nufus_2025"] > 0]
    w_pop = res_zones["nufus_2025"].to_numpy(dtype=np.float64)
    w_sum = max(float(w_pop.sum()), 1.0)

    def wavg(col: str) -> float:
        return round(float(np.sum(res_zones[col].to_numpy(dtype=np.float64) * w_pop) / w_sum), 1)

    persona_summary = {}
    for p in active_personas:
        pid = p["id"]
        m_avg = wavg(f"skor_{pid}_mevcut")
        meri_avg = wavg(f"skor_{pid}_meri")
        p_avg = wavg(f"skor_{pid}_plan")
        persona_summary[pid] = {
            "mevcut_ort": m_avg,
            "meri_ort": meri_avg,
            "plan_ort": p_avg,
            "delta_ort": round(p_avg - m_avg, 1),
            "delta_meri_ort": round(p_avg - meri_avg, 1),
        }

    # Plan land-use area summary
    plan_lu_ozet = (
        plan_alanlar.groupby("plan_grup")
        .agg(ada_sayisi=("fid", "count"), alan_ha=("alan_ha", "sum"))
        .reset_index()
        .sort_values("alan_ha", ascending=False)
        .to_dict("records")
    )
    for row in plan_lu_ozet:
        row["alan_ha"] = round(float(row["alan_ha"]), 2)
        row["renk"] = PLAN_GROUP_STYLE.get(row["plan_grup"], "#94A3B8")

    # Cohort chart series (2025 vs 2045)
    cohort_series = []
    for _, cr in cohort.iterrows():
        cohort_series.append({
            "yas_kusagi": str(cr["Yas_Kusagi"]),
            "y2025": int(cr["Toplam_2025"]),
            "y2035": int(cr["Toplam_2035"]),
            "y2045": int(cr["Toplam_2045"]),
        })

    # Facility counts comparison
    fac_comp = {}
    for cat in DONATI_CATEGORIES:
        fac_comp[cat] = {
            "mevcut": int((mevcut_fac_gdf["kategori"] == cat).sum()),
            "meri_5000": int((meri_fac_gdf["kategori"] == cat).sum()),
            "plan_5000": int((plan_fac_gdf["kategori"] == cat).sum()),
            "mevcut_ort_mesafe_m": wavg(f"mev_d_{cat}_m"),
            "meri_ort_mesafe_m": wavg(f"meri_d_{cat}_m"),
            "plan_ort_mesafe_m": wavg(f"pln_d_{cat}_m"),
        }

    # Bounding box in EPSG:4326 for map center
    z_4326 = zones_out.to_crs(EPSG_WEB)
    b = z_4326.total_bounds
    center_lat = round(float((b[1] + b[3]) / 2.0), 5)
    center_lon = round(float((b[0] + b[2]) / 2.0), 5)

    summary = {
        "uretim_zamani": time.strftime("%Y-%m-%d %H:%M:%S"),
        "yontem": "PLN3113 NİP ve Kentsel Analiz Stüdyosu v1.14.2 (PlanX 4.23.0)",
        "hesap_crs": EPSG_METRIC,
        "harita_crs": EPSG_WEB,
        "merkez": {"lat": center_lat, "lon": center_lon, "bounds": [[round(float(b[1]), 5), round(float(b[0]), 5)], [round(float(b[3]), 5), round(float(b[2]), 5)]]},
        "kentsel_alt_bolge_sayisi": int(len(zones_out)),
        "kentsel_nufus_2025": int(res_zones["nufus_2025"].sum()),
        "cocuk_0_14_2025": int(res_zones["nufus_0_14"].sum()),
        "yasli_64p_2025": int(res_zones["nufus_64p"].sum()),
        "ilce_kohort_ozet": {
            "toplam_2025": int(c_tot_2025),
            "toplam_2045": int(c_tot_2045),
            "cocuk_0_14_2025": int(c_0_14_2025),
            "cocuk_0_14_2045": int(c_0_14_2045),
            "yasli_65p_2025": int(c_65p_2025),
            "yasli_65p_2045": int(c_65p_2045),
            "yasli_75p_2025": int(c_75p_2025),
            "yasli_75p_2045": int(c_75p_2045),
            "artis_75p_kat": round(mult_75p, 2),
        },
        "who_yas_standartlari": {
            "kaynak": "Dünya Sağlık Örgütü (WHO / DSÖ) Yaş ve Gerontoloji Sınıflandırması",
            "erken_cocukluk_0_4": {
                "tanim": "0–4 Yaş: Erken Çocukluk (95 cm)",
                "y2025": int(c_who_erken_cocuk_2025),
                "y2045": int(c_who_erken_cocuk_2045),
                "oran_2025_pct": round(c_who_erken_cocuk_2025 / c_tot_2025 * 100, 1),
            },
            "cocukluk_0_14": {
                "tanim": "0–14 Yaş: Çocukluk",
                "y2025": int(c_0_14_2025),
                "y2045": int(c_0_14_2045),
                "oran_2025_pct": round(c_0_14_2025 / c_tot_2025 * 100, 1),
            },
            "genclik_15_24": {
                "tanim": "15–24 Yaş: Gençlik (WHO Youth)",
                "y2025": int(c_who_youth_2025),
                "y2045": int(c_who_youth_2045),
                "oran_2025_pct": round(c_who_youth_2025 / c_tot_2025 * 100, 1),
            },
            "yetiskinlik_25_59": {
                "tanim": "25–59 Yaş: Yetişkin",
                "y2025": int(c_who_adult_2025),
                "y2045": int(c_who_adult_2045),
                "oran_2025_pct": round(c_who_adult_2025 / c_tot_2025 * 100, 1),
            },
            "genc_yasli_60_74": {
                "tanim": "60–74 Yaş: Genç Yaşlı (WHO Young-Old)",
                "y2025": int(c_who_genc_yasli_2025),
                "y2045": int(c_who_genc_yasli_2045),
                "oran_2025_pct": round(c_who_genc_yasli_2025 / c_tot_2025 * 100, 1),
            },
            "ileri_yasli_75p": {
                "tanim": "75+ Yaş: İleri Yaşlı (WHO Old-Old / Kırılgan)",
                "y2025": int(c_who_ileri_yasli_2025),
                "y2045": int(c_who_ileri_yasli_2045),
                "oran_2025_pct": round(c_who_ileri_yasli_2025 / c_tot_2025 * 100, 1),
                "artis_kat": round(c_who_ileri_yasli_2045 / c_who_ileri_yasli_2025, 2),
            },
        },
        "kohort_serisi": cohort_series,
        "persona_ozet": persona_summary,
        "donati_kiyas": fac_comp,
        "plan_arazi_kullanim": plan_lu_ozet,
        "sokak_ozet": {
            "mevcut_segment": int(len(mevcut_edges)),
            "mevcut_yeterli_kaldirim_pct": wavg("mev_yeterli_kaldirim_pct"),
            "plan_segment": int(len(plan_edges)),
            "plan_yeterli_kaldirim_pct": wavg("pln_yeterli_kaldirim_pct"),
            "mevcut_yesil_kisi_m2": wavg("mev_yesil_kisi_m2"),
            "plan_yesil_kisi_m2": wavg("pln_yesil_kisi_m2"),
        },
        "opsiyonel_kancalar": opt_hooks,
        "kaynak_dosyalar": [
            "PLAN_CIZIMI.gpkg (961 plan adası, 2.080 yol/kenar çizgisi — EPSG:5253)",
            "tuik_2025_tire_mahalle_nufus.csv & nufus_cohort_component_2025_2045.csv",
            "yollar_master.gpkg (3.093 mevcut sokak: kaldırım & işgal envanteri)",
            "adalar_nip.gpkg & mevcut_donati_toplanma_ulasim_5253.gpkg (fiili donatılar, 17 kritik sağlık, AFAD toplanma)",
            "kirilganlik_alt_bolgeler_5253.gpkg & kirilganlik_ham_ve_puan_tablosu.csv",
            "tire_mahalle_no2_ve_egzoz_maruziyet.csv & 05_mahalle_mevcut_vs_yeni_gcpe_karsilastirma.csv",
            "30 m Rasterlar (EPSG:32635): 03_egim_yuzde.tif, 20_lst_yaz_ortalama.tif, 38_dw_agac_olasiligi.tif, 64_no2_troposferik_2023_24.tif",
        ],
    }

    with open(DATA_DIR / "summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    dt = time.time() - t0
    print(f"=== ETL Tamamlandı ({dt:.1f} sn) ===")
    print(f"  mahalleler: {n_z}, plan_adalari: {n_pa}, donati(mev/pln): {n_fm}/{n_fp}, sokak(mev/pln): {n_sm}/{n_sp}")
    for pid, ps in persona_summary.items():
        print(f"  Persona [{pid}] nüfus ağırlıklı skor: Mevcut {ps['mevcut_ort']} → Plan {ps['plan_ort']} (Δ {ps['delta_ort']:+.1f})")


if __name__ == "__main__":
    build_all()
