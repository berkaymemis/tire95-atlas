# -*- coding: utf-8 -*-
"""Tire95+ | Canlı 'Buradan Yürü' Ağ İzokron ve Rota Motoru (PlanX 4.23.0).

Kullanıcının haritada tıkladığı herhangi bir (lat, lon) noktası için:
- EPSG:4326 -> EPSG:5253 dönüşümü yapar,
- Seçili personanın yürüme hızı, eğim eşiği ve kaldırım/işgal direncine göre
  hem 'Mevcut Durum' hem 'Benim 1/5000 Planım' ağları üzerinde 5 dk ve 10 dk
  gerçek sokak izokronlarını (cut_polyline) ve en yakın donatı rotalarını
  (shortest_path_tree + reconstruct_path) hesaplar,
- Bariyer segmentlerini (dik eğim, kaldırımsız/işgalli sokak, 1. derece yol,
  yüksek LST/NO2) tespit edip iki senaryoyu anında kıyaslar.
"""
from __future__ import annotations

import json
import math
import pickle
import sys
from pathlib import Path

ATLAS_DIR = Path(__file__).resolve().parents[1]
PLN_DIR = ATLAS_DIR.parent / "2026_PLN3113"
_VENV_SITE = PLN_DIR / ".venv" / "Lib" / "site-packages"
if _VENV_SITE.exists() and str(_VENV_SITE) not in sys.path:
    sys.path.append(str(_VENV_SITE))

import numpy as np
import pyproj
from scipy.spatial import cKDTree
from shapely.geometry import LineString, mapping
from shapely.ops import unary_union

try:
    from planx_engine import isochrone as px_iso
    from planx_engine import paths as px_paths
except ImportError:
    try:
        from pln3113_nip.core.planx_engine import isochrone as px_iso
        from pln3113_nip.core.planx_engine import paths as px_paths
    except ImportError:
        from .planx_engine import isochrone as px_iso
        from .planx_engine import paths as px_paths

DONATI_LABELS = {
    "park": "Park ve Yeşil Alan",
    "egitim": "Eğitim Alanı",
    "saglik": "Sağlık Tesisi",
    "sosyal": "Sosyal / Kültürel / Spor",
    "ibadet": "İbadet Alanı",
    "toplanma": "Toplanma / Ulaşım Odağı",
}


def _round_coords(obj, prec: int = 5):
    if isinstance(obj, float):
        return round(obj, prec)
    if isinstance(obj, list):
        return [_round_coords(x, prec) for x in obj]
    return obj


class WalkEngine:
    def __init__(self, data_dir: Path | None = None, config_path: Path | None = None):
        self.data_dir = data_dir or (ATLAS_DIR / "data")
        self.config_path = config_path or (ATLAS_DIR / "config/personas.json")
        self._config_mtime = 0.0
        self._config: dict = {}
        self._personas_by_id: dict[str, dict] = {}

        self.to_5253 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:5253", always_xy=True)
        self.to_4326 = pyproj.Transformer.from_crs("EPSG:5253", "EPSG:4326", always_xy=True)

        with open(self.data_dir / "networks.pkl", "rb") as f:
            self.networks: dict[str, dict] = pickle.load(f)

        self.kdtrees: dict[str, cKDTree] = {
            sc: cKDTree(net["node_xy"]) for sc, net in self.networks.items()
        }
        self._reload_config()

    def _reload_config(self):
        mtime = self.config_path.stat().st_mtime
        if mtime != self._config_mtime:
            with open(self.config_path, encoding="utf-8") as f:
                self._config = json.load(f)
            self._personas_by_id = {p["id"]: p for p in self._config.get("personalar", [])}
            self._config_mtime = mtime

    def get_config(self) -> dict:
        self._reload_config()
        return self._config

    def _line_5253_to_4326_coords(self, coords_5253: np.ndarray) -> list[list[float]]:
        xs, ys = self.to_4326.transform(coords_5253[:, 0], coords_5253[:, 1])
        return [[round(float(lon), 5), round(float(lat), 5)] for lon, lat in zip(xs, ys)]

    def _geom_5253_to_4326_geojson(self, geom_5253) -> dict | None:
        if geom_5253 is None or geom_5253.is_empty:
            return None

        def tx(coords):
            arr = np.asarray(coords, dtype=np.float64)
            lons, lats = self.to_4326.transform(arr[:, 0], arr[:, 1])
            return [[round(float(lo), 5), round(float(la), 5)] for lo, la in zip(lons, lats)]

        gtype = geom_5253.geom_type
        if gtype == "Polygon":
            rings = [tx(geom_5253.exterior.coords)]
            for interior in geom_5253.interiors:
                rings.append(tx(interior.coords))
            return {"type": "Polygon", "coordinates": rings}
        if gtype == "MultiPolygon":
            polys = []
            for p in geom_5253.geoms:
                rings = [tx(p.exterior.coords)]
                for interior in p.interiors:
                    rings.append(tx(interior.coords))
                polys.append(rings)
            return {"type": "MultiPolygon", "coordinates": polys}
        return _round_coords(mapping(geom_5253), 5)

    def _edge_walk_seconds(self, net: dict, persona: dict) -> np.ndarray:
        ea = net["edge_attrs"]
        length = ea["length_m"]
        egim = ea["egim_pct"]
        kald = ea["kaldirim_skoru"]
        isg = ea["isgal_skoru"]

        v0 = max(float(persona.get("yurume_hizi_ms", 1.0)), 0.3)
        warn_slope = float(persona.get("egim_uyari_pct", 8.0))

        # Transparent physical slope slowdown: gentle below warn_slope, steeper above
        mild = np.clip(egim - 2.0, 0.0, max(warn_slope - 2.0, 0.0))
        steep = np.maximum(egim - warn_slope, 0.0)
        slope_mult = 1.0 + 0.015 * mild + 0.065 * steep

        # Missing sidewalk, heavy occupation, or persona-specific friction
        bk = persona.get("bariyer_kurallari", {})
        k_max = float(bk.get("kaldirim_max", 1.5))
        i_min = float(bk.get("isgal_min", 4.0))
        pen = np.ones(len(length), dtype=np.float64)
        if k_max > 0:
            pen = np.where(kald <= k_max, pen * 1.15, pen)
        if i_min > 0:
            pen = np.where(isg >= i_min, pen * 1.14, pen)
        if bk.get("bozuk_yuzey") and "bozuk_yuzey" in ea:
            pen = np.where(ea["bozuk_yuzey"], pen * 1.25, pen)
        if float(bk.get("karanlik_gcpe_max", 0)) > 0 and "yol_gcpe" in ea:
            pen = np.where(ea["yol_gcpe"] < float(bk["karanlik_gcpe_max"]), pen * 1.12, pen)
        if float(bk.get("dar_tahliye_m", 0)) > 0 and "genislik_m" in ea:
            pen = np.where(ea["genislik_m"] < float(bk["dar_tahliye_m"]), pen * 1.18, pen)
        return (length / v0) * slope_mult * pen

    def _edge_barriers(self, ea: dict, eidx: int, persona: dict) -> list[str]:
        bk = persona.get("bariyer_kurallari", {})
        flags = []
        if ea["egim_pct"][eidx] >= float(persona.get("egim_bariyer_pct", 8.0)):
            flags.append("dik_egim")
        k_max = float(bk.get("kaldirim_max", 1.5))
        if k_max > 0 and ea["kaldirim_skoru"][eidx] <= k_max:
            flags.append("kaldirim_yok")
        i_min = float(bk.get("isgal_min", 4.0))
        if i_min > 0 and ea["isgal_skoru"][eidx] >= i_min:
            flags.append("yogun_isgal")
        if ea["yol_kademe"][eidx] == "1. Derece":
            flags.append("birinci_derece_yol")
        if ea["lst_c"][eidx] >= float(persona.get("lst_uyari_c", 50.0)):
            flags.append("yuksek_isi")
        if ea["no2_umol"][eidx] >= float(persona.get("no2_uyari", 38.5)):
            flags.append("yuksek_no2")
        if bk.get("bozuk_yuzey") and "bozuk_yuzey" in ea and bool(ea["bozuk_yuzey"][eidx]):
            flags.append("bozuk_yuzey")
        dark_max = float(bk.get("karanlik_gcpe_max", 0))
        if dark_max > 0 and "yol_gcpe" in ea and float(ea["yol_gcpe"][eidx]) < dark_max:
            flags.append("karanlik_sokak")
        if bk.get("cikmaz_uyari") and "cikmaz_sokak" in ea and bool(ea["cikmaz_sokak"][eidx]):
            flags.append("cikmaz_sokak")
        dar_m = float(bk.get("dar_tahliye_m", 0))
        if dar_m > 0 and "genislik_m" in ea and float(ea["genislik_m"][eidx]) < dar_m:
            flags.append("dar_tahliye")
        return flags

    def _run_scenario(self, x5253: float, y5253: float, scenario: str, persona: dict) -> dict:
        net = self.networks[scenario]
        ea = net["edge_attrs"]
        snap_dist, src_node = self.kdtrees[scenario].query([x5253, y5253])
        src_node = int(src_node)
        snap_dist = float(snap_dist)

        edge_sec = self._edge_walk_seconds(net, persona)
        adj_sec = edge_sec[net["adj_edge"]]
        n = len(net["node_xy"])

        # 30-minute search cap so nearest facilities are found even on urban fringe
        dist_sec, pred_node, pred_edge = px_paths.shortest_path_tree(
            net["indptr"], net["adj_node"], net["adj_edge"], adj_sec, n, src_node, cutoff=1800.0
        )

        # Build 5 dk and 10 dk network isochrones
        mins = persona.get("izokron_dk", [5, 10])
        t_inner = float(mins[0]) * 60.0
        t_outer = float(mins[-1]) * 60.0

        iv_5 = px_iso.reach_intervals(dist_sec, net["edge_from"], net["edge_to"], edge_sec, t_inner)
        iv_10 = px_iso.reach_intervals(dist_sec, net["edge_from"], net["edge_to"], edge_sec, t_outer)

        iso_features = []
        lines_5_5253 = []
        lines_10_5253 = []
        barrier_totals = {
            "toplam_10dk_m": 0.0,
            "dik_egim_m": 0.0,
            "kaldirim_yok_m": 0.0,
            "yogun_isgal_m": 0.0,
            "birinci_derece_m": 0.0,
            "yuksek_isi_m": 0.0,
            "yuksek_no2_m": 0.0,
            "bozuk_yuzey_m": 0.0,
            "karanlik_sokak_m": 0.0,
            "cikmaz_sokak_m": 0.0,
            "dar_tahliye_m": 0.0,
        }

        for eidx, intervals in iv_10.items():
            poly = ea["polylines"][eidx]
            flags = self._edge_barriers(ea, eidx, persona)
            in_5 = eidx in iv_5
            for lo, hi in intervals:
                piece = px_iso.cut_polyline(poly, lo, hi)
                if piece is None or len(piece) < 2:
                    continue
                ln = LineString(piece)
                L = float(ln.length)
                lines_10_5253.append(ln)
                barrier_totals["toplam_10dk_m"] += L
                if "dik_egim" in flags:
                    barrier_totals["dik_egim_m"] += L
                if "kaldirim_yok" in flags:
                    barrier_totals["kaldirim_yok_m"] += L
                if "yogun_isgal" in flags:
                    barrier_totals["yogun_isgal_m"] += L
                if "birinci_derece_yol" in flags:
                    barrier_totals["birinci_derece_m"] += L
                if "yuksek_isi" in flags:
                    barrier_totals["yuksek_isi_m"] += L
                if "yuksek_no2" in flags:
                    barrier_totals["yuksek_no2_m"] += L
                if "bozuk_yuzey" in flags:
                    barrier_totals["bozuk_yuzey_m"] += L
                if "karanlik_sokak" in flags:
                    barrier_totals["karanlik_sokak_m"] += L
                if "cikmaz_sokak" in flags:
                    barrier_totals["cikmaz_sokak_m"] += L
                if "dar_tahliye" in flags:
                    barrier_totals["dar_tahliye_m"] += L

                iso_features.append({
                    "type": "Feature",
                    "properties": {
                        "band": 5 if in_5 else 10,
                        "bariyer": len(flags) > 0,
                        "bariyer_list": flags,
                        "egim_pct": round(float(ea["egim_pct"][eidx]), 1),
                        "kaldirim_skoru": round(float(ea["kaldirim_skoru"][eidx]), 1),
                        "isgal_skoru": round(float(ea["isgal_skoru"][eidx]), 1),
                        "lst_c": round(float(ea["lst_c"][eidx]), 1),
                        "no2_umol": round(float(ea["no2_umol"][eidx]), 1),
                        "yol_adi": ea["yol_adi"][eidx],
                        "yol_kademe": ea["yol_kademe"][eidx],
                        "kaynak": ea["kaynak"][eidx],
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": self._line_5253_to_4326_coords(piece),
                    },
                })

        for eidx, intervals in iv_5.items():
            poly = ea["polylines"][eidx]
            for lo, hi in intervals:
                piece = px_iso.cut_polyline(poly, lo, hi)
                if piece is not None and len(piece) >= 2:
                    lines_5_5253.append(LineString(piece))

        # Light visual reach hulls (5 dk & 10 dk)
        hull_5 = None
        hull_10 = None
        if lines_5_5253:
            u5 = unary_union(lines_5_5253).buffer(26.0, cap_style=1, join_style=1).simplify(5.0)
            hull_5 = self._geom_5253_to_4326_geojson(u5)
        if lines_10_5253:
            u10 = unary_union(lines_10_5253).buffer(28.0, cap_style=1, join_style=1).simplify(6.0)
            hull_10 = self._geom_5253_to_4326_geojson(u10)

        # Nearest facility & reachable count (5 dk / 10 dk) per category
        categories = ["park", "egitim", "saglik", "sosyal", "ibadet", "toplanma"]
        nearest_routes = {}
        reachable_counts = {}

        for cat in categories:
            entries = net["fac_nodes_by_cat"].get(cat, [])
            best_sec = math.inf
            best_entry = None
            seen_5 = set()
            seen_10 = set()
            for ent in entries:
                nid = ent["node"]
                d_s = float(dist_sec[nid])
                if not math.isfinite(d_s):
                    continue
                if d_s <= t_inner:
                    seen_5.add(ent["id"])
                if d_s <= t_outer:
                    seen_10.add(ent["id"])
                if d_s < best_sec:
                    best_sec = d_s
                    best_entry = ent

            reachable_counts[cat] = {"dk5": len(seen_5), "dk10": len(seen_10)}

            if best_entry is None or not math.isfinite(best_sec):
                nearest_routes[cat] = {
                    "kategori": cat,
                    "etiket": DONATI_LABELS.get(cat, cat),
                    "ulasildi": False,
                }
                continue

            nodes, edges = px_paths.reconstruct_path(pred_node, pred_edge, src_node, best_entry["node"])
            route_coords_5253 = []
            route_len_m = 0.0
            r_dik_egim = 0.0
            r_kald_yok = 0.0
            r_isgal = 0.0
            r_ana_yol = 0.0
            r_bozuk = 0.0
            r_karanlik = 0.0
            r_cikmaz = 0.0
            r_dar = 0.0
            max_egim = 0.0
            lst_vals = []
            no2_vals = []

            for step_i, eidx in enumerate(edges):
                u_n = nodes[step_i]
                poly = ea["polylines"][eidx]
                # Ensure polyline flows from u_n -> v_n
                if int(net["edge_from"][eidx]) != u_n:
                    poly = poly[::-1]
                if not route_coords_5253:
                    route_coords_5253.extend(poly.tolist())
                else:
                    route_coords_5253.extend(poly[1:].tolist())
                L = float(ea["length_m"][eidx])
                route_len_m += L
                eg = float(ea["egim_pct"][eidx])
                max_egim = max(max_egim, eg)
                lst_vals.append(float(ea["lst_c"][eidx]))
                no2_vals.append(float(ea["no2_umol"][eidx]))
                flags = self._edge_barriers(ea, eidx, persona)
                if "dik_egim" in flags:
                    r_dik_egim += L
                if "kaldirim_yok" in flags:
                    r_kald_yok += L
                if "yogun_isgal" in flags:
                    r_isgal += L
                if "birinci_derece_yol" in flags:
                    r_ana_yol += L
                if "bozuk_yuzey" in flags:
                    r_bozuk += L
                if "karanlik_sokak" in flags:
                    r_karanlik += L
                if "cikmaz_sokak" in flags:
                    r_cikmaz += L
                if "dar_tahliye" in flags:
                    r_dar += L

            if len(route_coords_5253) < 2:
                p0 = net["node_xy"][src_node]
                route_coords_5253 = [p0.tolist(), [best_entry["x"], best_entry["y"]]]

            target_lon, target_lat = self.to_4326.transform(best_entry["x"], best_entry["y"])
            route_geojson = {
                "type": "Feature",
                "properties": {"kategori": cat, "senaryo": scenario, "ad": best_entry["ad"]},
                "geometry": {
                    "type": "LineString",
                    "coordinates": self._line_5253_to_4326_coords(np.asarray(route_coords_5253, dtype=np.float64)),
                },
            }
            nearest_routes[cat] = {
                "kategori": cat,
                "etiket": DONATI_LABELS.get(cat, cat),
                "ulasildi": True,
                "hedef_ad": best_entry["ad"],
                "hedef_alt_tur": best_entry["alt_tur"],
                "hedef_kaynak": best_entry["kaynak"],
                "hedef_alan_m2": round(best_entry["alan_m2"], 1),
                "hedef_detay": best_entry["detay"],
                "hedef_lat": round(float(target_lat), 5),
                "hedef_lon": round(float(target_lon), 5),
                "mesafe_m": int(round(route_len_m)),
                "sure_dk": round(best_sec / 60.0, 1),
                "icinde_5dk": best_sec <= t_inner,
                "icinde_10dk": best_sec <= t_outer,
                "bariyerler": {
                    "dik_egim_m": int(round(r_dik_egim)),
                    "kaldirim_yok_m": int(round(r_kald_yok)),
                    "yogun_isgal_m": int(round(r_isgal)),
                    "birinci_derece_m": int(round(r_ana_yol)),
                    "bozuk_yuzey_m": int(round(r_bozuk)),
                    "karanlik_sokak_m": int(round(r_karanlik)),
                    "cikmaz_sokak_m": int(round(r_cikmaz)),
                    "dar_tahliye_m": int(round(r_dar)),
                    "max_egim_pct": round(max_egim, 1),
                    "ort_lst_c": round(float(np.mean(lst_vals)), 1) if lst_vals else 0.0,
                    "ort_no2": round(float(np.mean(no2_vals)), 1) if no2_vals else 0.0,
                },
                "rota": route_geojson,
            }

        # Point walkability comfort score (0-100) for clicked location
        tot_m = max(barrier_totals["toplam_10dk_m"], 1.0)
        bar_ratio = (
            0.28 * (barrier_totals["kaldirim_yok_m"] / tot_m)
            + 0.22 * (barrier_totals["dik_egim_m"] / tot_m)
            + 0.16 * (barrier_totals["yogun_isgal_m"] / tot_m)
            + 0.12 * (barrier_totals["yuksek_isi_m"] / tot_m)
            + 0.12 * (barrier_totals["karanlik_sokak_m"] / tot_m)
            + 0.10 * ((barrier_totals["bozuk_yuzey_m"] + barrier_totals["dar_tahliye_m"]) / tot_m)
        )
        street_comfort = max(0.0, min(100.0, 100.0 * (1.0 - min(bar_ratio, 1.0))))

        target_cats = persona.get("hedef_donatilar", ["park", "egitim", "saglik", "sosyal"])
        access_scores = []
        for c in target_cats:
            r = nearest_routes.get(c, {})
            if r.get("ulasildi"):
                # 0 dk -> 100, 15 dk -> 0
                access_scores.append(max(0.0, min(100.0, 100.0 * (15.0 - r["sure_dk"]) / 13.0)))
            else:
                access_scores.append(0.0)
        access_avg = float(np.mean(access_scores)) if access_scores else 50.0
        point_score = round(0.65 * access_avg + 0.35 * street_comfort, 1)

        snap_lon, snap_lat = self.to_4326.transform(net["node_xy"][src_node][0], net["node_xy"][src_node][1])
        return {
            "senaryo": scenario,
            "snap_mesafe_m": round(snap_dist, 1),
            "snap_lat": round(float(snap_lat), 5),
            "snap_lon": round(float(snap_lon), 5),
            "nokta_skoru": point_score,
            "erisilen_ag_10dk_m": int(round(barrier_totals["toplam_10dk_m"])),
            "bariyer_ozet": {k: int(round(v)) for k, v in barrier_totals.items()},
            "erisim_sayilari": reachable_counts,
            "rotalar": nearest_routes,
            "izokron_cizgiler": {"type": "FeatureCollection", "features": iso_features},
            "izokron_poligon_5dk": hull_5,
            "izokron_poligon_10dk": hull_10,
        }

    def compute_walk(self, lat: float, lon: float, persona_id: str = "cocuk_95cm") -> dict:
        self._reload_config()
        persona = self._personas_by_id.get(persona_id) or self._personas_by_id.get("cocuk_95cm")
        x5253, y5253 = self.to_5253.transform(float(lon), float(lat))

        mev = self._run_scenario(x5253, y5253, "mevcut", persona)
        meri = self._run_scenario(x5253, y5253, "meri_5000", persona) if "meri_5000" in self.networks else mev
        pln = self._run_scenario(x5253, y5253, "plan_5000", persona)

        # Build instant Mevcut -> 1/5000 Plan and Meri -> 1/5000 Plan delta insights
        kazanimlar = []
        for c in persona.get("hedef_donatilar", ["park", "egitim", "saglik", "sosyal"]):
            rm = mev["rotalar"].get(c, {})
            rmeri = meri["rotalar"].get(c, {})
            rp = pln["rotalar"].get(c, {})
            if rm.get("ulasildi") and rp.get("ulasildi"):
                dm = rp["mesafe_m"] - rm["mesafe_m"]
                dt = round(rp["sure_dk"] - rm["sure_dk"], 1)
                dmeri_m = rp["mesafe_m"] - (rmeri.get("mesafe_m", rm["mesafe_m"]))
                dmeri_t = round(rp["sure_dk"] - (rmeri.get("sure_dk", rm["sure_dk"])), 1)
                kazanimlar.append({
                    "kategori": c,
                    "etiket": DONATI_LABELS.get(c, c),
                    "mevcut_m": rm["mesafe_m"],
                    "meri_m": rmeri.get("mesafe_m", rm["mesafe_m"]),
                    "plan_m": rp["mesafe_m"],
                    "delta_m": dm,
                    "delta_meri_m": dmeri_m,
                    "mevcut_dk": rm["sure_dk"],
                    "meri_dk": rmeri.get("sure_dk", rm["sure_dk"]),
                    "plan_dk": rp["sure_dk"],
                    "delta_dk": dt,
                    "delta_meri_dk": dmeri_t,
                    "mevcut_10dk_sayi": mev["erisim_sayilari"][c]["dk10"],
                    "meri_10dk_sayi": meri["erisim_sayilari"].get(c, {}).get("dk10", 0),
                    "plan_10dk_sayi": pln["erisim_sayilari"][c]["dk10"],
                })

        return {
            "tiklanan": {"lat": round(float(lat), 5), "lon": round(float(lon), 5)},
            "persona": {
                "id": persona["id"],
                "ad": persona["ad"],
                "kisa_ad": persona["kisa_ad"],
                "yurume_hizi_ms": persona["yurume_hizi_ms"],
                "egim_uyari_pct": persona["egim_uyari_pct"],
                "egim_bariyer_pct": persona["egim_bariyer_pct"],
                "renk_ana": persona["renk_ana"],
            },
            "delta_skor": round(pln["nokta_skoru"] - mev["nokta_skoru"], 1),
            "delta_skor_meri": round(pln["nokta_skoru"] - meri["nokta_skoru"], 1),
            "kazanimlar": kazanimlar,
            "mevcut": mev,
            "mevcut_1000": mev,
            "meri_5000": meri,
            "plan_5000": pln,
            "yeni_5000": pln,
        }
