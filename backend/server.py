# -*- coding: utf-8 -*-
"""Tire95+ | Yerel Web CBS ve Canlı PlanX Yürüme Sunucusu.

Ek paket kurulumu gerektirmeyen Python yerleşik ThreadingHTTPServer kullanır.
Uç noktalar:
- GET /                        -> frontend/index.html
- GET /static/*                -> frontend/*
- GET /data/*                  -> data/*.geojson / *.json
- GET /api/health              -> sunucu ve veri durumu
- GET /api/config              -> config/personas.json (dinamik yeniden yüklemeli)
- GET /api/summary             -> data/summary.json
- GET /api/walk?lat=..&lon=..&persona=.. -> canlı 5-10 dk PlanX izokron ve rota
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ATLAS_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from walk_engine import WalkEngine

FRONTEND_DIR = ATLAS_DIR / "frontend"
DATA_DIR = ATLAS_DIR / "data"

MIME_MAP = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".geojson": "application/geo+json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}


class Tire95Server(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass, engine: WalkEngine):
        super().__init__(server_address, RequestHandlerClass)
        self.engine = engine
        self._summary_cache = None

    def get_summary(self) -> dict:
        if self._summary_cache is None:
            with open(DATA_DIR / "summary.json", encoding="utf-8") as f:
                self._summary_cache = json.load(f)
        return self._summary_cache


class Tire95Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        sys.stderr.write(f"[Tire95+] {self.address_string()} - {format % args}\n")

    def _send_bytes(self, body: bytes, content_type: str, status: int = 200, cache_sec: int = 0):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        if cache_sec > 0:
            self.send_header("Cache-Control", f"public, max-age={cache_sec}")
        else:
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: dict, status: int = 200):
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(body, "application/json; charset=utf-8", status=status)

    def _serve_file(self, base_dir: Path, rel_path: str, cache_sec: int = 0):
        clean = urllib.parse.unquote(rel_path).lstrip("/")
        target = (base_dir / clean).resolve()
        try:
            target.relative_to(base_dir.resolve())
        except ValueError:
            self._send_json({"error": "Yetkisiz yol"}, status=403)
            return
        if not target.exists() or not target.is_file():
            self._send_json({"error": f"Dosya bulunamadı: {clean}"}, status=404)
            return
        ext = target.suffix.lower()
        ctype = MIME_MAP.get(ext) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        self._send_bytes(target.read_bytes(), ctype, status=200, cache_sec=cache_sec)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            self._serve_file(FRONTEND_DIR, "index.html")
            return
        if path in (
            "/favicon.ico",
            "/favicon.svg",
            "/apple-touch-icon.png",
            "/apple-touch-icon-precomposed.png",
            "/manifest.json",
            "/icon-192.png",
            "/icon-512.png",
            "/styles.css",
            "/app.js",
        ):
            self._serve_file(FRONTEND_DIR, path.lstrip("/"), cache_sec=86400)
            return
        if path.startswith("/static/"):
            self._serve_file(FRONTEND_DIR, path[len("/static/"):])
            return
        if path.startswith("/data/"):
            rel = path[len("/data/"):]
            if rel.endswith(".pkl"):
                self._send_json({"error": "Erişim kapalı"}, status=403)
                return
            self._serve_file(DATA_DIR, rel, cache_sec=120)
            return
        if path == "/api/health":
            self._send_json({
                "status": "ok",
                "app": "Tire95+",
                "networks": list(self.server.engine.networks.keys()),
            })
            return
        if path == "/api/config":
            self._send_json(self.server.engine.get_config())
            return
        if path == "/api/summary":
            self._send_json(self.server.get_summary())
            return
        if path == "/api/walk":
            try:
                lat = float(qs.get("lat", [None])[0])
                lon = float(qs.get("lon", [None])[0])
                persona = str(qs.get("persona", ["cocuk_95cm"])[0])
            except (TypeError, ValueError):
                self._send_json({"error": "Geçerli lat ve lon parametreleri gerekli"}, status=400)
                return
            if not (37.5 <= lat <= 38.8 and 26.8 <= lon <= 28.5):
                self._send_json({"error": "Koordinat Tire çalışma alanı dışında"}, status=400)
                return
            res = self.server.engine.compute_walk(lat, lon, persona)
            self._send_json(res)
            return

        self._send_json({"error": f"Bilinmeyen uç nokta: {path}"}, status=404)


def run_server(host: str = "127.0.0.1", port: int = 8795):
    if not (DATA_DIR / "networks.pkl").exists():
        raise FileNotFoundError(
            f"Veri dosyaları henüz üretilmemiş: {DATA_DIR / 'networks.pkl'}. Önce etl/build_data.py çalıştırın."
        )
    engine = WalkEngine()
    httpd = Tire95Server((host, port), Tire95Handler, engine)
    print(f"Tire95+ Atlas sunucusu çalışıyor: http://{host}:{port}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nSunucu kapatılıyor...", flush=True)
    finally:
        httpd.server_close()


if __name__ == "__main__":
    import os
    env_port = os.environ.get("PORT")
    default_port = int(env_port) if env_port else 8795
    default_host = "0.0.0.0" if env_port else "127.0.0.1"

    parser = argparse.ArgumentParser(description="Tire95+ Web CBS Sunucusu")
    parser.add_argument("--host", default=default_host)
    parser.add_argument("--port", type=int, default=default_port)
    args = parser.parse_args()
    run_server(args.host, args.port)
