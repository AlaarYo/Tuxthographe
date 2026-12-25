#!/usr/bin/env python3
"""Serveur HTTP local minimaliste pour installer et mettre à jour Tuxthographe Android en Wi-Fi."""

from __future__ import annotations

import argparse
import html
import json
import mimetypes
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def detect_lan_ip() -> str:
    """Détecte l'adresse IPv4 locale la plus probable (hors loopback / WSL)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            candidate = sock.getsockname()[0]
            if candidate and not candidate.startswith("127."):
                return candidate
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return "127.0.0.1"


def make_handler(dist_dir: Path, lan_ip: str, port: int):
    apk_path = dist_dir / "Tuxthographe-android-debug.apk"
    manifest_path = dist_dir / "manifest.json"

    class ApkRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            sys.stdout.write(f"[Wi-Fi APK] {self.address_string()} - {fmt % args}\n")
            sys.stdout.flush()

        def _send_bytes(self, status: int, content_type: str, data: bytes, extra_headers: dict[str, str] | None = None, head_only: bool = False) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            if not head_only:
                self.wfile.write(data)

        def _handle(self, head_only: bool = False) -> None:
            route = self.path.split("?", 1)[0]
            if route in ("/", "/index.html"):
                manifest = {}
                if manifest_path.exists():
                    try:
                        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    except Exception:
                        manifest = {}
                version_name = html.escape(str(manifest.get("versionName", "0.3.0-android-test")))
                version_code = html.escape(str(manifest.get("versionCode", "?")))
                built_at = html.escape(str(manifest.get("builtAt", "")))
                manifest_url = f"http://{lan_ip}:{port}/manifest.json"
                page = f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Tuxthographe Android</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #0B1120; color: #F1F5F9; margin: 0; padding: 24px; }}
    .card {{ max-width: 440px; margin: 24px auto; background: #0F172A; border: 1px solid #334155; border-radius: 20px; padding: 24px; }}
    h1 {{ margin: 0 0 6px; font-size: 22px; color: #FBBF24; }}
    .meta {{ font-size: 13px; color: #94A3B8; margin-bottom: 18px; }}
    .btn {{ display: block; text-align: center; background: #F59E0B; color: #0B1120; text-decoration: none; font-weight: 700; padding: 14px 18px; border-radius: 14px; margin-bottom: 16px; }}
    code {{ display: block; background: #1E293B; color: #38BDF8; padding: 10px 12px; border-radius: 10px; font-size: 12px; word-break: break-all; }}
    p {{ font-size: 13px; line-height: 1.5; color: #CBD5E1; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>Tuxthographe Android</h1>
    <div class="meta">Version {version_name} (#{version_code}) · {built_at}</div>
    <a class="btn" href="/tuxthographe-android.apk">Télécharger et installer l'APK</a>
    <p><strong>Mise à jour rapide dans l'application :</strong> colle cette adresse dans l'onglet <em>MàJ &amp; Debug</em> de Tuxthographe :</p>
    <code>{html.escape(manifest_url)}</code>
    <p>Compatible Gboard immédiatement via le menu de sélection (<em>Tux : Corriger</em>) et la bulle flottante optionnelle.</p>
  </div>
</body>
</html>"""
                self._send_bytes(200, "text/html; charset=utf-8", page.encode("utf-8"), head_only=head_only)
                return

            if route == "/manifest.json":
                if not manifest_path.exists():
                    self._send_bytes(404, "application/json; charset=utf-8", b'{"error":"manifest absent"}', head_only=head_only)
                    return
                data = manifest_path.read_bytes()
                self._send_bytes(200, "application/json; charset=utf-8", data, head_only=head_only)
                return

            if route in ("/tuxthographe-android.apk", "/Tuxthographe-android-debug.apk"):
                if not apk_path.exists():
                    self._send_bytes(404, "text/plain; charset=utf-8", b"APK introuvable.", head_only=head_only)
                    return
                size = apk_path.stat().st_size
                mime = mimetypes.guess_type(str(apk_path))[0] or "application/vnd.android.package-archive"
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.android.package-archive" if mime == "application/octet-stream" else mime)
                self.send_header("Content-Disposition", 'attachment; filename="Tuxthographe-android.apk"')
                self.send_header("Content-Length", str(size))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if not head_only:
                    with apk_path.open("rb") as fh:
                        while True:
                            chunk = fh.read(64 * 1024)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found", head_only=head_only)

        def do_GET(self) -> None:
            self._handle(head_only=False)

        def do_HEAD(self) -> None:
            self._handle(head_only=True)

    return ApkRequestHandler


def main() -> int:
    parser = argparse.ArgumentParser(description="Serveur Wi-Fi local pour Tuxthographe Android")
    parser.add_argument("--dist-dir", required=True, help="Dossier contenant l'APK et manifest.json")
    parser.add_argument("--host", default="0.0.0.0", help="Interface d'écoute")
    parser.add_argument("--port", type=int, default=8765, help="Port TCP")
    args = parser.parse_args()

    dist_dir = Path(args.dist_dir).resolve()
    lan_ip = detect_lan_ip()
    handler = make_handler(dist_dir, lan_ip, args.port)
    server = ThreadingHTTPServer((args.host, args.port), handler)

    print("", flush=True)
    print("=== Tuxthographe Android — Serveur Wi-Fi actif ===", flush=True)
    print(f"  Page d'installation : http://{lan_ip}:{args.port}/", flush=True)
    print(f"  URL mise à jour app : http://{lan_ip}:{args.port}/manifest.json", flush=True)
    print("  (Assure-toi que le téléphone et le PC sont sur le même Wi-Fi)", flush=True)
    print("  Ctrl+C pour arrêter le serveur.", flush=True)
    print("", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServeur arrêté.", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
