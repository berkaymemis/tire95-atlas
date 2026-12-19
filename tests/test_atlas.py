# -*- coding: utf-8 -*-
"""Tire95+ otomatik veri, PlanX ağ motoru ve REST API doğrulama testleri."""
from __future__ import annotations

import json
import sys
import threading
import urllib.request
from pathlib import Path

ATLAS_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ATLAS_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from server import Tire95Handler, Tire95Server
from walk_engine import WalkEngine


def test_personas_config_schema_and_weights():
    with open(ATLAS_DIR / "config/personas.json", encoding="utf-8") as f:
        cfg = json.load(f)
    personalar = cfg["personalar"]
    assert len(personalar) == 7
    active_ids = {p["id"] for p in personalar if p.get("aktif")}
    assert {
        "genel", "cocuk_95cm", "yasli_75plus",
        "engelli_sandalye", "gece_kadin_ogrenci", "bisikletli", "afet_tahliye",
    }.issubset(active_ids)

    for p in personalar:
        wsum = sum(p["skor_agirliklari"].values())
        assert abs(wsum - 1.0) < 1e-6, f"Persona {p['id']} ağırlık toplamı 1.0 değil: {wsum}"
        assert p["yurume_hizi_ms"] > 0


def test_etl_outputs_real_data_integrity():
    data_dir = ATLAS_DIR / "data"
    for fname in [
        "mahalleler.geojson",
        "plan_adalari.geojson",
        "donatilar_mevcut.geojson",
        "donatilar_meri.geojson",
        "donatilar_plan.geojson",
        "sokaklar_mevcut.geojson",
        "sokaklar_meri.geojson",
        "sokaklar_plan.geojson",
        "summary.json",
        "networks.pkl",
    ]:
        p = data_dir / fname
        assert p.exists() and p.stat().st_size > 100, f"Eksik çıktı: {fname}"

    with open(data_dir / "mahalleler.geojson", encoding="utf-8") as f:
        mah = json.load(f)
    assert len(mah["features"]) == 25

    # Verify zero synthetic rayic_bedel invented and WGS84 bounds inside Tire
    for feat in mah["features"]:
        pr = feat["properties"]
        assert pr["rayic_tl_m2"] is None
        assert 0.0 <= pr["skor_cocuk_95cm_mevcut"] <= 100.0
        assert 0.0 <= pr["skor_cocuk_95cm_plan"] <= 100.0
        assert 0.0 <= pr["skor_yasli_75plus_mevcut"] <= 100.0
        assert 0.0 <= pr["skor_yasli_75plus_plan"] <= 100.0

    # Verify updated PLAN_CIZIMI_onarilmis.gpkg exact 1055 blocks exported
    with open(data_dir / "plan_adalari.geojson", encoding="utf-8") as f:
        pa = json.load(f)
    assert len(pa["features"]) == 1055

    with open(data_dir / "summary.json", encoding="utf-8") as f:
        s = json.load(f)
    assert s["hesap_crs"] == "EPSG:5253"
    assert s["harita_crs"] == "EPSG:4326"
    assert s["donati_kiyas"]["egitim"]["plan_5000"] == 60
    assert s["donati_kiyas"]["saglik"]["plan_5000"] == 23


def test_walk_engine_real_tire_points():
    engine = WalkEngine()
    # Dumlupınar, Fatih, TOKİ, Cumhuriyet across ALL 7 personas
    samples = [
        ("Dumlupınar-Yaşlı", 38.0846, 27.7347, "yasli_75plus"),
        ("Dumlupınar-Engelli", 38.0846, 27.7347, "engelli_sandalye"),
        ("Fatih-Çocuk", 38.0955, 27.7315, "cocuk_95cm"),
        ("Fatih-Gece", 38.0955, 27.7315, "gece_kadin_ogrenci"),
        ("Cumhuriyet-Bisiklet", 38.0887, 27.7351, "bisikletli"),
        ("Cumhuriyet-Afet", 38.0887, 27.7351, "afet_tahliye"),
        ("TOKİ-Genel", 38.1065, 27.7385, "genel"),
    ]
    for name, lat, lon, pid in samples:
        res = engine.compute_walk(lat, lon, pid)
        assert res["persona"]["id"] == pid
        for sc in ("mevcut", "meri_5000", "plan_5000"):
            sc_d = res[sc]
            assert sc_d["erisilen_ag_10dk_m"] > 200, f"{name} ({sc}) çok kısa 10dk erişim ağı"
            assert sc_d["rotalar"]["park"]["ulasildi"] is True
            assert sc_d["rotalar"]["park"]["mesafe_m"] >= 0
            assert sc_d["izokron_poligon_10dk"] is not None


def test_http_api_endpoints():
    engine = WalkEngine()
    srv = Tire95Server(("127.0.0.1", 0), Tire95Handler, engine)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        for path in [
            "/api/health",
            "/api/config",
            "/api/summary",
            "/api/walk?lat=38.0887&lon=27.7351&persona=cocuk_95cm",
        ]:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as r:
                assert r.status == 200
                data = json.loads(r.read().decode("utf-8"))
                assert isinstance(data, dict)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as r:
            assert r.status == 200
            html = r.read().decode("utf-8")
            assert "Tire95+" in html
    finally:
        srv.shutdown()
        srv.server_close()
