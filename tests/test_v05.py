"""Tests autonomes pour Tuxthographe v0.5 (Palier 0 : logo, sécurité, CI Release)."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestPalier0LogoAndAssets(unittest.TestCase):
    """Valide l'intégrité des assets vectoriels et raster du logo Tux Professeur."""

    def test_vector_assets_valid_xml(self) -> None:
        svg_path = REPO_ROOT / "assets" / "tux_professor.svg"
        self.assertTrue(svg_path.exists(), f"Missing {svg_path}")
        svg_root = ET.parse(svg_path).getroot()
        self.assertTrue(svg_root.tag.endswith("svg"), f"Unexpected SVG root tag: {svg_root.tag}")

        vec_path = REPO_ROOT / "android" / "app" / "src" / "main" / "res" / "drawable" / "ic_tux_professor.xml"
        self.assertTrue(vec_path.exists(), f"Missing {vec_path}")
        vec_root = ET.parse(vec_path).getroot()
        self.assertEqual(vec_root.tag, "vector", f"Unexpected VectorDrawable root tag: {vec_root.tag}")

    def test_desktop_png_and_ico_assets(self) -> None:
        main_png = REPO_ROOT / "assets" / "tux_professor.png"
        tray_png = REPO_ROOT / "assets" / "tux_professor_tray64.png"
        ico_path = REPO_ROOT / "assets" / "tux_professor.ico"

        with Image.open(main_png) as img:
            self.assertEqual(img.size, (256, 256))
            self.assertEqual(img.mode, "RGBA")

        with Image.open(tray_png) as img:
            self.assertEqual(img.size, (64, 64))
            self.assertEqual(img.mode, "RGBA")

        expected_sizes = {(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)}
        with Image.open(ico_path) as ico:
            sizes = set(ico.info.get("sizes") or ())
            self.assertTrue(
                expected_sizes.issubset(sizes),
                f"Missing ICO sizes: {expected_sizes - sizes} (found {sizes})",
            )

    def test_android_mipmap_icons_valid_rgba(self) -> None:
        res_dir = REPO_ROOT / "android" / "app" / "src" / "main" / "res"
        densities = ("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi")
        names = ("ic_launcher.png", "ic_launcher_round.png")
        for density in densities:
            for name in names:
                icon_path = res_dir / f"mipmap-{density}" / name
                self.assertTrue(icon_path.exists(), f"Missing mipmap icon {icon_path}")
                self.assertGreater(icon_path.stat().st_size, 0, f"Empty mipmap icon {icon_path}")
                with Image.open(icon_path) as img:
                    self.assertEqual(img.mode, "RGBA", f"Expected RGBA for {icon_path}, got {img.mode}")
                    self.assertGreater(img.size[0], 0)
                    self.assertGreater(img.size[1], 0)


class TestPalier0SecurityAndCI(unittest.TestCase):
    """Valide le durcissement sécurité, la config CI Release et la roadmap v0.5."""

    def test_gitignore_excludes_secrets_and_keystores(self) -> None:
        gitignore_text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        lines = {line.strip() for line in gitignore_text.splitlines()}
        required_entries = (
            "*.keystore",
            "*.jks",
            "android/keystore.properties",
            "config.json",
            "history.json",
            ".env",
            "test_reports/",
        )
        for entry in required_entries:
            self.assertIn(entry, lines, f"Missing .gitignore rule: {entry}")

    def test_workflows_use_strict_lf_line_endings(self) -> None:
        for workflow_name in ("android-apk.yml", "python-tests.yml"):
            wf_path = REPO_ROOT / ".github" / "workflows" / workflow_name
            raw = wf_path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"Workflow {workflow_name} must use LF line endings only")

    def test_android_release_signing_ci_and_gradle(self) -> None:
        wf_text = (REPO_ROOT / ".github" / "workflows" / "android-apk.yml").read_text(encoding="utf-8")
        for needle in (
            "assembleStandardRelease",
            "assembleBulleRelease",
            "SHA256SUMS.txt",
            "ANDROID_KEYSTORE_BASE64",
            "ANDROID_KEYSTORE_B64",
        ):
            self.assertIn(needle, wf_text, f"android-apk.yml missing expected token: {needle}")

        gradle_text = (REPO_ROOT / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
        self.assertIn("keystore.properties", gradle_text)
        self.assertIn("TUX_KEYSTORE_PATH", gradle_text)

    def test_roadmap_v05_contains_all_paliers(self) -> None:
        roadmap_path = REPO_ROOT / "ROADMAP_V05.md"
        self.assertTrue(roadmap_path.exists(), "ROADMAP_V05.md is missing")
        text = roadmap_path.read_text(encoding="utf-8")
        for palier in range(10):
            self.assertIn(f"PALIER {palier}", text, f"ROADMAP_V05.md missing PALIER {palier}")

    def test_palier0_refinements_versions_ci_and_keystore_helper(self) -> None:
        from tuxthographe import __version__

        self.assertEqual(__version__, "0.5.0")
        android_ver = (REPO_ROOT / "android" / "version.properties").read_text(encoding="utf-8")
        self.assertIn("VERSION_NAME=0.5.0", android_ver)

        for workflow_name in ("android-apk.yml", "python-tests.yml"):
            wf_path = REPO_ROOT / ".github" / "workflows" / workflow_name
            wf_raw = wf_path.read_bytes()
            self.assertNotIn(b"\r\n", wf_raw, f"{workflow_name} must remain LF only")
            wf_text = wf_raw.decode("utf-8")
            self.assertIn("v0.5", wf_text, f"{workflow_name} missing v0.5 trigger")
            self.assertIn("v0.5/*", wf_text, f"{workflow_name} missing v0.5/* trigger")
            self.assertIn("v05/*", wf_text, f"{workflow_name} missing v05/* trigger")

        self.assertTrue((REPO_ROOT / "installers" / "android" / "setup_release_keystore.ps1").exists())
        self.assertTrue((REPO_ROOT / "docs" / "GUIDE_KEYSTORE_ANDROID.md").exists())


class _MockHTTPServer:
    """Serveur HTTP local multi-thread pour tester SSE, TTFT, 503, 429 et bascule fournisseur."""

    def __init__(self, handler_fn) -> None:
        import http.server
        import threading

        self.requests_log: list[dict] = []
        self._lock = threading.Lock()
        parent = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):  # noqa: A002
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length) if length > 0 else b""
                entry = {
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": raw_body.decode("utf-8", errors="replace"),
                }
                with parent._lock:
                    parent.requests_log.append(entry)
                handler_fn(self, entry)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def count(self) -> int:
        with self._lock:
            return len(self.requests_log)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=2.0)


def _send_sse_chunks(handler, chunks: list[str], delay_s: float = 0.0) -> None:
    import time

    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Cache-Control", "no-cache")
    handler.send_header("Connection", "close")
    handler.end_headers()
    for idx, chunk in enumerate(chunks):
        if delay_s > 0 and idx > 0:
            time.sleep(delay_s)
        handler.wfile.write(chunk.encode("utf-8"))
        handler.wfile.flush()


def _send_json_error(handler, status: int, message: str) -> None:
    import json

    body = json.dumps({"error": {"code": status, "message": message}}).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Connection", "close")
    handler.end_headers()
    handler.wfile.write(body)


class TestPalier1CoreRoutingAndLatency(unittest.TestCase):
    """Tests autonomes Palier 1 : HTTP/2 SSE, TTFT, multi-clés, routage, liste noire, UIA 50033."""

    def test_p1_503_instant_failover_under_500ms(self) -> None:
        import json
        import time

        from tuxthographe.config import AppConfig
        from tuxthographe.core.http_transport import HTTPTransport
        from tuxthographe.engines.gemini import GeminiEngine

        def _handler(h, req):
            if "gemini-4-hydrogen" in req["path"]:
                _send_json_error(h, 503, "Service temporarily unavailable")
                return
            payload = json.dumps(
                {
                    "candidates": [{"content": {"parts": [{"text": "Texte corrigé vite."}]}}],
                    "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
                }
            )
            _send_sse_chunks(h, [f"data: {payload}\n\n"])

        srv = _MockHTTPServer(_handler)
        transport = HTTPTransport(http2=False)
        try:
            engine = GeminiEngine("AIzaFakeKey1234567890", base_url=srv.base_url, transport=transport)
            mode = AppConfig().reformulate_mode
            mode.model = "gemini-4-hydrogen"
            mode.power_level = "low"
            # Pré-initialise le client httpx (magasin CA Windows) pour mesurer la vraie bascule 503.
            transport._get_client()

            t0 = time.monotonic()
            res = engine.process_text("text corigé", mode, "sys", timeout_s=10.0, ttft_timeout_s=2.0)
            elapsed_ms = (time.monotonic() - t0) * 1000

            self.assertEqual(res.text, "Texte corrigé vite.")
            self.assertEqual(res.model, "gemini-3.6-flash")
            self.assertLess(elapsed_ms, 500.0, f"503 failover trop lent : {elapsed_ms:.1f} ms")
            self.assertEqual(len(res.attempts), 2)
            self.assertEqual(res.attempts[0]["http_status"], 503)
            self.assertEqual(res.attempts[1]["http_status"], 200)
        finally:
            transport.close()
            srv.close()

    def test_p1_silent_server_ttft_timeout_and_failover(self) -> None:
        import json
        import threading
        import time

        from tuxthographe.config import AppConfig
        from tuxthographe.core.http_transport import HTTPTransport
        from tuxthographe.engines.gemini import GeminiEngine

        cfg = AppConfig()
        self.assertEqual(cfg.ttft_timeout_s, 4.0)

        release_hang = threading.Event()

        def _handler(h, req):
            if "gemini-4-hydrogen" in req["path"]:
                release_hang.wait(timeout=5.0)
                return
            payload = json.dumps(
                {
                    "candidates": [{"content": {"parts": [{"text": "Réponse secours TTFT."}]}}],
                    "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 4},
                }
            )
            _send_sse_chunks(h, [f"data: {payload}\n\n"])

        srv = _MockHTTPServer(_handler)
        transport = HTTPTransport(http2=False)
        try:
            engine = GeminiEngine("AIzaFakeKey1234567890", base_url=srv.base_url, transport=transport)
            mode = cfg.reformulate_mode
            mode.model = "gemini-4-hydrogen"
            mode.power_level = "minimal"

            t0 = time.monotonic()
            res = engine.process_text("bonjour", mode, "sys", timeout_s=10.0, ttft_timeout_s=0.45)
            elapsed_ms = (time.monotonic() - t0) * 1000

            self.assertEqual(res.text, "Réponse secours TTFT.")
            self.assertEqual(res.model, "gemini-3.6-flash")
            self.assertLess(elapsed_ms, 2500.0, f"TTFT failover trop lent : {elapsed_ms:.1f} ms")
            self.assertEqual(len(res.attempts), 2)
            self.assertEqual(res.attempts[0]["error_code"], "TUX-API-TIMEOUT")
            self.assertEqual(res.attempts[1]["outcome"], "success")
        finally:
            release_hang.set()
            transport.close()
            srv.close()

    def test_p1_long_sse_stream_completes_without_ttft_timeout(self) -> None:
        import json

        from tuxthographe.config import AppConfig
        from tuxthographe.core.http_transport import HTTPTransport
        from tuxthographe.engines.claude import ClaudeEngine
        from tuxthographe.engines.gemini import GeminiEngine
        from tuxthographe.engines.openai_compat import OpenAICompatibleEngine

        def _handler(h, req):
            path = req["path"]
            if "streamGenerateContent" in path:
                chunks = [
                    f"data: {json.dumps({'candidates': [{'content': {'parts': [{'text': part}]}}]})}\n\n"
                    for part in ("Bonjour ", "tout ", "le ", "monde !")
                ]
                _send_sse_chunks(h, chunks, delay_s=0.18)
            elif path.endswith("/messages"):
                chunks = [
                    "event: message_start\ndata: "
                    + json.dumps({"type": "message_start", "message": {"model": "claude-haiku-5-5", "usage": {"input_tokens": 11}}})
                    + "\n\n",
                    "event: content_block_delta\ndata: "
                    + json.dumps({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Salut "}})
                    + "\n\n",
                    "event: content_block_delta\ndata: "
                    + json.dumps({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Claude "}})
                    + "\n\n",
                    "event: content_block_delta\ndata: "
                    + json.dumps({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "SSE."}})
                    + "\n\n",
                    "event: message_delta\ndata: "
                    + json.dumps({"type": "message_delta", "usage": {"output_tokens": 6}})
                    + "\n\n",
                ]
                _send_sse_chunks(h, chunks, delay_s=0.18)
            elif path.endswith("/chat/completions"):
                chunks = [
                    f"data: {json.dumps({'model': 'gpt-4o-mini', 'choices': [{'delta': {'content': part}}]})}\n\n"
                    for part in ("Hello ", "OpenAI ", "SSE.")
                ] + ["data: [DONE]\n\n"]
                _send_sse_chunks(h, chunks, delay_s=0.18)
            else:
                _send_json_error(h, 404, "unknown path")

        srv = _MockHTTPServer(_handler)
        transport = HTTPTransport(http2=False)
        try:
            # Durée totale ~0.54s > ttft_timeout_s=0.35s : doit compléter sur les 3 moteurs !
            gem = GeminiEngine("AIzaFakeKey1234567890", base_url=srv.base_url, transport=transport)
            m_fast = AppConfig().fast_mode
            r_gem = gem.process_text("bonjour", m_fast, "sys", timeout_s=5.0, ttft_timeout_s=0.35)
            self.assertEqual(r_gem.text, "Bonjour tout le monde !")

            cla = ClaudeEngine("sk-ant-fake-key-12345", base_url=srv.base_url, transport=transport)
            m_cla = AppConfig().fast_mode
            m_cla.model = "claude-haiku-5-5"
            m_cla.provider = "claude"
            r_cla = cla.process_text("salut", m_cla, "sys", timeout_s=5.0, ttft_timeout_s=0.35)
            self.assertEqual(r_cla.text, "Salut Claude SSE.")
            self.assertEqual(r_cla.input_tokens, 11)
            self.assertEqual(r_cla.output_tokens, 6)

            oai = OpenAICompatibleEngine("sk-fake-openai-12345", base_url=srv.base_url, transport=transport)
            m_oai = AppConfig().fast_mode
            m_oai.model = "gpt-4o-mini"
            m_oai.provider = "openai_compatible"
            r_oai = oai.process_text("hello", m_oai, "sys", timeout_s=5.0, ttft_timeout_s=0.35)
            self.assertEqual(r_oai.text, "Hello OpenAI SSE.")
        finally:
            transport.close()
            srv.close()

    def test_p1_key_pool_rpm_vs_daily_and_provider_failover(self) -> None:
        import json

        from tuxthographe.config import AppConfig
        from tuxthographe.core.http_transport import HTTPTransport
        from tuxthographe.core.key_pool import KeyPoolManager, classify_quota_kind
        from tuxthographe.core.routing import HybridRouter
        from tuxthographe.engines.claude import ClaudeEngine
        from tuxthographe.engines.gemini import GeminiEngine
        from tuxthographe.engines.registry import LLMEngineRegistry

        kind_rpm, ttl_rpm = classify_quota_kind(429, "Rate limit exceeded (RPM)")
        kind_day, ttl_day = classify_quota_kind(429, "RESOURCE_EXHAUSTED: GenerateRequestsPerModelPerDay")
        self.assertEqual(kind_rpm, "rpm")
        self.assertEqual(kind_day, "daily")
        self.assertGreater(ttl_day, ttl_rpm)
        self.assertGreaterEqual(ttl_day, 3600.0)

        def _handler(h, req):
            path = req["path"]
            hdrs = req["headers"]
            if "streamGenerateContent" in path:
                gkey = hdrs.get("x-goog-api-key", "")
                if gkey == "AIzaKeyRPM1111111111111":
                    _send_json_error(h, 429, "Rate limit per minute exceeded")
                    return
                if gkey == "AIzaKeyDAY2222222222222":
                    _send_json_error(h, 429, "Quota exceeded PerDay limit")
                    return
                payload = json.dumps({"candidates": [{"content": {"parts": [{"text": "OK Gemini Key3."}]}}]})
                _send_sse_chunks(h, [f"data: {payload}\n\n"])
                return
            if path.endswith("/messages"):
                chunks = [
                    "event: content_block_delta\ndata: "
                    + json.dumps({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Secours Claude OK."}})
                    + "\n\n",
                ]
                _send_sse_chunks(h, chunks)
                return
            _send_json_error(h, 404, "unknown")

        srv = _MockHTTPServer(_handler)
        transport = HTTPTransport(http2=False)
        try:
            # 1) Rotation Clé #1 (RPM) & Clé #2 (PerDay) -> Clé #3 OK
            cfg = AppConfig(active_provider="gemini", auto_provider_fallback=True)
            cfg.set_provider_api_keys(
                "gemini",
                ["AIzaKeyRPM1111111111111", "AIzaKeyDAY2222222222222", "AIzaKeyOK33333333333333"],
            )
            cfg.set_provider_api_keys("claude", ["sk-ant-BackupClaude12345"])
            reg = LLMEngineRegistry(
                cfg,
                gemini_engine=GeminiEngine(base_url=srv.base_url, transport=transport),
                claude_engine=ClaudeEngine(base_url=srv.base_url, transport=transport),
            )
            pool = KeyPoolManager()
            router = HybridRouter(registry=reg, key_pool=pool)

            res = router.process_text("bonjour", cfg.fast_mode, "sys", cfg, timeout_s=5.0)
            self.assertEqual(res.provider, "gemini")
            self.assertEqual(res.text, "OK Gemini Key3.")
            self.assertEqual(res.key_index, 2)
            self.assertEqual(pool.get_key_status("gemini", "AIzaKeyRPM1111111111111")["status"], "cooldown_rpm")
            self.assertEqual(pool.get_key_status("gemini", "AIzaKeyDAY2222222222222")["status"], "cooldown_daily")

            # Appel suivant saute directement Clé #1 et Clé #2 (1 seul appel réseau !)
            before = srv.count()
            res2 = router.process_text("rebonjour", cfg.fast_mode, "sys", cfg, timeout_s=5.0)
            self.assertEqual(res2.key_index, 2)
            self.assertEqual(srv.count() - before, 1)

            # 2) Épuisement total Gemini -> bascule automatique sur Claude
            cfg2 = AppConfig(active_provider="gemini", auto_provider_fallback=True)
            cfg2.set_provider_api_keys("gemini", ["AIzaKeyRPM1111111111111", "AIzaKeyDAY2222222222222"])
            cfg2.set_provider_api_keys("claude", ["sk-ant-BackupClaude12345"])
            res3 = router.process_text("test cross", cfg2.fast_mode, "sys", cfg2, timeout_s=5.0)
            self.assertEqual(res3.provider, "claude")
            self.assertEqual(res3.text, "Secours Claude OK.")
            self.assertIn("gemini → claude", res3.fallback_note)
        finally:
            transport.close()
            srv.close()

    def test_p1_privacy_blacklist_and_private_strict_zero_network_calls(self) -> None:
        from tuxthographe.config import AppConfig
        from tuxthographe.core.error_catalog import TuxCatalogError
        from tuxthographe.core.http_transport import HTTPTransport
        from tuxthographe.core.privacy import (
            SUGGESTED_PRIVACY_BLACKLIST_APPS,
            SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS,
        )
        from tuxthographe.core.routing import HybridRouter
        from tuxthographe.engines.gemini import GeminiEngine
        from tuxthographe.engines.registry import LLMEngineRegistry

        # Q1.3 : vide par défaut (l'utilisateur remplit librement ou active les suggestions)
        default_cfg = AppConfig()
        self.assertEqual(default_cfg.privacy_blacklist_apps, [])
        self.assertEqual(default_cfg.privacy_blacklist_keywords, [])
        self.assertIn("keepassxc", SUGGESTED_PRIVACY_BLACKLIST_APPS)
        for token in ("bitwarden", "impots.gouv", "ameli", "doctolib", "banque"):
            self.assertIn(token, SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS)

        def _handler(h, req):
            _send_json_error(h, 500, "Should never be reached!")

        srv = _MockHTTPServer(_handler)
        transport = HTTPTransport(http2=False)
        try:
            cfg = AppConfig(
                active_provider="gemini",
                privacy_blacklist_enabled=True,
                privacy_blacklist_apps=list(SUGGESTED_PRIVACY_BLACKLIST_APPS),
                privacy_blacklist_keywords=list(SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS),
            )
            cfg.set_provider_api_keys("gemini", ["AIzaFakeKey1234567890"])
            reg = LLMEngineRegistry(cfg, gemini_engine=GeminiEngine(base_url=srv.base_url, transport=transport))
            router = HybridRouter(registry=reg)

            cases = [
                ("keepassxc.exe", "Base.kdbx", ""),
                ("chrome.exe", "Bitwarden Web", "https://vault.bitwarden.com"),
                ("firefox.exe", "Impôts", "https://www.impots.gouv.fr"),
                ("msedge.exe", "Ameli - Mon compte", ""),
                ("chrome.exe", "Doctolib - RDV", ""),
                ("Signal.exe", "Signal", ""),
                ("chrome.exe", "Ma banque en ligne", ""),
            ]
            for exe, title, url in cases:
                with self.subTest(exe=exe, title=title, url=url):
                    with self.assertRaises(TuxCatalogError) as ctx:
                        router.process_text(
                            "secret", cfg.fast_mode, "sys", cfg, exe_name=exe, window_title=title, url=url
                        )
                    self.assertEqual(ctx.exception.code, "TUX-PRIV-BLOCK")

            # Politique private_strict
            cfg_priv = AppConfig(active_provider="gemini", routing_policy="private_strict")
            cfg_priv.set_provider_api_keys("gemini", ["AIzaFakeKey1234567890"])
            with self.assertRaises(TuxCatalogError) as ctx_priv:
                router.process_text("privé", cfg_priv.fast_mode, "sys", cfg_priv, exe_name="notepad.exe")
            self.assertEqual(ctx_priv.exception.code, "TUX-LOC-UNAVAIL")

            # Mode hors-ligne
            offline_router = HybridRouter(registry=reg, network_probe=lambda: False)
            with self.assertRaises(TuxCatalogError) as ctx_off:
                offline_router.process_text("hors ligne", cfg.fast_mode, "sys", cfg, exe_name="notepad.exe")
            self.assertEqual(ctx_off.exception.code, "TUX-NET-OFF")

            self.assertEqual(srv.count(), 0, "Aucun appel réseau ne doit partir !")
        finally:
            transport.close()
            srv.close()

    def test_p1_uia_50033_surgical_rules(self) -> None:
        import queue
        from unittest.mock import MagicMock

        from test_core import FakeOps

        from tuxthographe import win32_ops
        from tuxthographe.config import AppConfig
        from tuxthographe.controller import TuxthographeController
        from tuxthographe.core.uia_rules import should_allow_zero_selection_fallback
        from tuxthographe.llm_common import CorrectionResult

        self.assertTrue(should_allow_zero_selection_fallback("uia_type_50033", "Discord.exe", "", "chat")[0])
        self.assertTrue(should_allow_zero_selection_fallback("uia_type_50033", "Antigravity.exe", "", "ai_prompt")[0])
        self.assertFalse(should_allow_zero_selection_fallback("uia_type_50033", "explorer.exe", "", "default")[0])
        self.assertFalse(should_allow_zero_selection_fallback("uia_type_50033", "chrome.exe", "", "forum")[0])
        self.assertFalse(should_allow_zero_selection_fallback("uia_type_50033", "chrome.exe", "", "default")[0])
        self.assertTrue(should_allow_zero_selection_fallback("uia_type_50033", "chrome.exe", "", "chat")[0])

        def _run(exe: str, title: str, text: str):
            ops = FakeOps(exe_name=exe, title=title, selected_text="", all_text=text, editable=(False, "uia_type_50033"))
            fake_gem = MagicMock()
            fake_gem.process_text.return_value = CorrectionResult(text="Corrigé.", model="m", latency_ms=10)
            cfg = AppConfig(api_key="AIzaFakeKey1234567890", persist_history=False)
            ctrl = TuxthographeController(config=cfg, ui_queue=queue.Queue(), gemini_engine=fake_gem, ops_module=ops, async_restore=False)
            entry = ctrl.handle_hotkey("fast")
            return entry, ops, fake_gem, ctrl.telemetry.get_recent_traces(1)[0]

        # Autorisé sur Discord.exe et Antigravity.exe
        e1, o1, g1, _t1 = _run("Discord.exe", "#general - Discord", "salut")
        self.assertIsNotNone(e1)
        self.assertTrue(e1.used_zero_selection)
        self.assertEqual(g1.process_text.call_count, 1)

        e2, _o2, g2, _t2 = _run("Antigravity.exe", "Workspace - Antigravity", "mon prompt")
        self.assertIsNotNone(e2)
        self.assertEqual(g2.process_text.call_count, 1)

        # Garde-fou trop long sur Discord.exe -> VK_RIGHT + 0 appel LLM
        e_long, o_long, g_long, t_long = _run("Discord.exe", "#general - Discord", "mot " * 900)
        self.assertIsNone(e_long)
        self.assertIn(f"KEY_{win32_ops.VK_RIGHT}", o_long.keys_sent)
        self.assertEqual(g_long.process_text.call_count, 0)
        self.assertEqual(t_long.zero_selection_guard, "too_long")

        # Refusé sur explorer.exe et chrome.exe hors chat/ai_prompt
        for exe, title in (("explorer.exe", "Documents"), ("chrome.exe", "Wikipedia - Google Chrome")):
            e_bad, o_bad, g_bad, t_bad = _run(exe, title, "texte page")
            self.assertIsNone(e_bad)
            self.assertNotIn("Ctrl+A", o_bad.keys_sent)
            self.assertEqual(g_bad.process_text.call_count, 0)
            self.assertEqual(t_bad.error_code, "TUX-UIA-BLOCK")

    def test_p1_dpapi_multikey_roundtrip_v04_migration_and_mail_pro_keywords(self) -> None:
        import tempfile

        from tuxthographe import win32_ops
        from tuxthographe.config import (
            AppConfig,
            DPAPI_PREFIX,
            PROFILES_SCHEMA_VERSION,
            export_portable_config,
            import_portable_config,
            load_config,
            save_config,
        )
        from tuxthographe.context import resolve_profile
        from tuxthographe.telemetry import sanitize_secrets

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            cfg = AppConfig()
            cfg.set_provider_api_keys("gemini", ["AIzaGemKey11111111111", "AIzaGemKey22222222222"])
            cfg.set_provider_api_keys("claude", ["sk-ant-Cla11111111111", "sk-ant-Cla22222222222"])
            save_config(cfg, path)
            raw = path.read_text(encoding="utf-8")
            if win32_ops.IS_WINDOWS:
                self.assertIn(DPAPI_PREFIX, raw)
                self.assertNotIn("AIzaGemKey11111111111", raw)
                self.assertNotIn("AIzaGemKey22222222222", raw)
                self.assertNotIn("sk-ant-Cla22222222222", raw)

            loaded = load_config(path)
            self.assertEqual(loaded.get_stored_api_keys("gemini"), ["AIzaGemKey11111111111", "AIzaGemKey22222222222"])
            self.assertEqual(loaded.get_stored_api_keys("claude"), ["sk-ant-Cla11111111111", "sk-ant-Cla22222222222"])
            self.assertEqual(loaded.api_key, "AIzaGemKey11111111111")

            # Export / import portable sans fuite
            exported = export_portable_config(loaded)
            self.assertEqual(exported["provider_api_key_pools"], {})
            self.assertEqual(exported["provider_api_keys"], {})
            self.assertEqual(exported["api_key"], "")

            cur = AppConfig()
            cur.set_provider_api_keys("gemini", ["AIzaLocalKeep12345678"])
            incoming = dict(exported)
            incoming["provider_api_key_pools"] = {"claude": [f"{DPAPI_PREFIX}FOREIGNKEY123456==", "sk-ant-PlainIn12345"]}
            merged, ignored = import_portable_config(cur, incoming)
            self.assertEqual(ignored, 1)
            self.assertEqual(merged.get_stored_api_keys("gemini"), ["AIzaLocalKeep12345678"])
            self.assertEqual(merged.get_stored_api_keys("claude"), ["sk-ant-PlainIn12345"])

            # Sanitisation télémétrie sur pools
            san = sanitize_secrets(loaded.to_dict(encrypt_api_key=False))
            self.assertEqual(san["provider_api_key_pools"]["gemini"], ["[CONFIGURÉE]", "[CONFIGURÉE]"])

        # Migration transparente v0.4 -> v0.5 (PROFILES_SCHEMA_VERSION=3 + mots-clés mail_pro)
        v04_data = {
            "api_key": "AIzaLegacyV04Key12345678",
            "profiles_schema_version": 2,
            "profiles": [
                {"id": "mail_pro", "label": "Mail / Pro", "keywords": ["outlook", "gmail"], "instruction": "Mail."},
                {"id": "default", "label": "Général", "keywords": [], "instruction": "Général."},
            ],
        }
        migrated = AppConfig.from_dict(v04_data)
        self.assertEqual(migrated.profiles_schema_version, PROFILES_SCHEMA_VERSION)
        self.assertEqual(migrated.get_stored_api_keys("gemini"), ["AIzaLegacyV04Key12345678"])
        for kw in ("messagerie", "webmail", "courriel", "roundcube", "zimbra", "sogo"):
            with self.subTest(mail_kw=kw):
                prof = resolve_profile("firefox.exe", f"Ma {kw} universitaire", "", migrated.profiles)
                self.assertEqual(prof.id, "mail_pro")

    def test_p1_error_catalog_and_paragraph_chunking(self) -> None:
        from tuxthographe.core.error_catalog import ERROR_CATALOG, classify_exception, format_catalog_error
        from tuxthographe.core.http_transport import TTFTTimeoutError
        from tuxthographe.core.routing import split_text_into_paragraph_chunks

        expected_codes = (
            "TUX-API-401",
            "TUX-API-402",
            "TUX-API-404",
            "TUX-API-429",
            "TUX-API-503",
            "TUX-API-TIMEOUT",
            "TUX-API-KEY-MISSING",
            "TUX-API-EMPTY",
            "TUX-NET-OFF",
            "TUX-NET-DNS",
            "TUX-PRIV-BLOCK",
            "TUX-OS-ADMIN",
            "TUX-UIA-BLOCK",
            "TUX-LOC-OOM",
            "TUX-LOC-UNAVAIL",
        )
        for code in expected_codes:
            self.assertIn(code, ERROR_CATALOG)
        priv_actions = " ".join(ERROR_CATALOG["TUX-PRIV-BLOCK"].actions)
        self.assertIn("hors-ligne", priv_actions.lower())
        self.assertIn("15 Mo", priv_actions)
        self.assertEqual(classify_exception(TTFTTimeoutError(4.0, 4100)).code, "TUX-API-TIMEOUT")
        self.assertEqual(classify_exception(RuntimeError("401 invalid api key")).code, "TUX-API-401")
        self.assertIn("[TUX-API-429]", format_catalog_error(RuntimeError("429 quota exceeded")))

        # Chunking par paragraphes entiers > 6000 caractères
        para = "Ceci est un paragraphe de test français bien formé.\n" * 40
        long_text = "\n\n".join([para.strip()] * 5)
        self.assertGreater(len(long_text), 6000)
        chunks = split_text_into_paragraph_chunks(long_text, max_chars=6000)
        self.assertGreaterEqual(len(chunks), 2)
        reconstructed = "".join(body + sep for body, sep in chunks)
        self.assertEqual(reconstructed, long_text)
        for body, _sep in chunks:
            self.assertLessEqual(len(body), 6000)

    def test_p1_modular_imports_and_backward_compat(self) -> None:
        from tuxthographe import claude_client, gemini_client, llm_factory, openai_compat_client
        from tuxthographe.core import error_catalog, http_transport, key_pool, privacy, routing, uia_rules
        from tuxthographe.engines import claude, gemini, openai_compat, registry

        self.assertIs(gemini_client.GeminiEngine, gemini.GeminiEngine)
        self.assertIs(claude_client.ClaudeEngine, claude.ClaudeEngine)
        self.assertIs(openai_compat_client.OpenAICompatibleEngine, openai_compat.OpenAICompatibleEngine)
        self.assertIs(llm_factory.LLMEngineRegistry, registry.LLMEngineRegistry)
        for mod in (error_catalog, http_transport, key_pool, privacy, routing, uia_rules):
            self.assertIsNotNone(mod)

    def test_p1_single_key_429_rpm_falls_back_to_secondary_model(self) -> None:
        import json

        from tuxthographe.config import AppConfig
        from tuxthographe.core.error_catalog import TuxCatalogError
        from tuxthographe.core.http_transport import HTTPTransport
        from tuxthographe.core.key_pool import KeyPoolManager
        from tuxthographe.core.routing import HybridRouter
        from tuxthographe.engines.gemini import GeminiEngine
        from tuxthographe.engines.registry import LLMEngineRegistry

        def _handler_partial(h, req):
            if "gemini-3.5-flash-lite" in req["path"]:
                _send_json_error(h, 429, "Rate limit exceeded (RPM)")
                return
            payload = json.dumps({"candidates": [{"content": {"parts": [{"text": "OK modèle secours."}]}}]})
            _send_sse_chunks(h, [f"data: {payload}\n\n"])

        srv = _MockHTTPServer(_handler_partial)
        transport = HTTPTransport(http2=False)
        try:
            cfg = AppConfig(active_provider="gemini", auto_provider_fallback=False)
            cfg.set_provider_api_keys("gemini", ["AIzaSingleKeyRPM111111"])
            cfg.fast_mode.model = "gemini-3.5-flash-lite"
            pool = KeyPoolManager()
            reg = LLMEngineRegistry(cfg, gemini_engine=GeminiEngine(base_url=srv.base_url, transport=transport))
            router = HybridRouter(registry=reg, key_pool=pool)

            res = router.process_text("bonjour", cfg.fast_mode, "sys", cfg, timeout_s=5.0)
            self.assertEqual(res.text, "OK modèle secours.")
            self.assertNotEqual(res.model, "gemini-3.5-flash-lite")
            self.assertEqual(pool.get_key_status("gemini", "AIzaSingleKeyRPM111111")["status"], "healthy")
            self.assertEqual(len(res.attempts), 2)
            self.assertEqual(res.attempts[0]["http_status"], 429)
            self.assertEqual(res.attempts[1]["http_status"], 200)
        finally:
            transport.close()
            srv.close()

        # Si TOUS les modèles renvoient 429 RPM, la clé unique est alors mise en cooldown.
        def _handler_all_429(h, req):
            _send_json_error(h, 429, "Rate limit exceeded (RPM)")

        srv2 = _MockHTTPServer(_handler_all_429)
        transport2 = HTTPTransport(http2=False)
        try:
            cfg2 = AppConfig(active_provider="gemini", auto_provider_fallback=False)
            cfg2.set_provider_api_keys("gemini", ["AIzaSingleKeyAll42911"])
            cfg2.fast_mode.model = "gemini-3.5-flash-lite"
            pool2 = KeyPoolManager()
            reg2 = LLMEngineRegistry(cfg2, gemini_engine=GeminiEngine(base_url=srv2.base_url, transport=transport2))
            router2 = HybridRouter(registry=reg2, key_pool=pool2)

            with self.assertRaises(TuxCatalogError) as ctx:
                router2.process_text("bonjour", cfg2.fast_mode, "sys", cfg2, timeout_s=5.0)
            self.assertEqual(ctx.exception.code, "TUX-API-429")
            self.assertEqual(pool2.get_key_status("gemini", "AIzaSingleKeyAll42911")["status"], "cooldown_rpm")
            self.assertGreaterEqual(len(ctx.exception.attempts), 2)
        finally:
            transport2.close()
            srv2.close()

    def test_p1_503_outage_does_not_multiply_retries_across_keys(self) -> None:
        import json

        from tuxthographe.config import AppConfig
        from tuxthographe.core.http_transport import HTTPTransport
        from tuxthographe.core.routing import HybridRouter
        from tuxthographe.engines.claude import ClaudeEngine
        from tuxthographe.engines.gemini import GeminiEngine
        from tuxthographe.engines.registry import LLMEngineRegistry

        def _handler(h, req):
            path = req["path"]
            if "streamGenerateContent" in path:
                _send_json_error(h, 503, "Service unavailable")
                return
            if path.endswith("/messages"):
                chunks = [
                    "event: content_block_delta\ndata: "
                    + json.dumps({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Claude secours rapide."}})
                    + "\n\n",
                ]
                _send_sse_chunks(h, chunks)
                return
            _send_json_error(h, 404, "unknown")

        srv = _MockHTTPServer(_handler)
        transport = HTTPTransport(http2=False)
        try:
            cfg = AppConfig(active_provider="gemini", auto_provider_fallback=True)
            cfg.set_provider_api_keys(
                "gemini",
                ["AIzaKeyOutage111111111", "AIzaKeyOutage222222222", "AIzaKeyOutage333333333"],
            )
            cfg.set_provider_api_keys("claude", ["sk-ant-BackupKey1234567"])
            gem = GeminiEngine(base_url=srv.base_url, transport=transport)
            expected_gem_models = len(gem.get_attempt_models(cfg.fast_mode.model, cfg.fast_mode.name)[0])
            reg = LLMEngineRegistry(
                cfg,
                gemini_engine=gem,
                claude_engine=ClaudeEngine(base_url=srv.base_url, transport=transport),
            )
            router = HybridRouter(registry=reg)

            res = router.process_text("bonjour", cfg.fast_mode, "sys", cfg, timeout_s=5.0)
            self.assertEqual(res.provider, "claude")
            self.assertEqual(res.text, "Claude secours rapide.")
            gem_reqs = [r for r in srv.requests_log if "streamGenerateContent" in r["path"]]
            self.assertEqual(
                len(gem_reqs),
                expected_gem_models,
                f"Les 503 ne doivent pas être retentés sur les clés #2/#3 (attendu {expected_gem_models}, reçu {len(gem_reqs)})",
            )
        finally:
            transport.close()
            srv.close()

    def test_p1_claude_thinking_delta_prevents_false_ttft_timeout_and_headroom(self) -> None:
        import json

        from tuxthographe.config import AppConfig
        from tuxthographe.core.http_transport import HTTPTransport
        from tuxthographe.engines.base import compute_effective_ttft_timeout
        from tuxthographe.engines.claude import ClaudeEngine

        m_min = AppConfig().fast_mode
        m_min.power_level = "minimal"
        m_low = AppConfig().reformulate_mode
        m_low.power_level = "low"
        m_high = AppConfig().reformulate_mode
        m_high.power_level = "high"

        self.assertAlmostEqual(compute_effective_ttft_timeout(m_min, 4.0, 35.0), 4.0)
        self.assertAlmostEqual(compute_effective_ttft_timeout(m_low, 4.0, 35.0), 8.0)
        self.assertAlmostEqual(compute_effective_ttft_timeout(m_high, 4.0, 35.0), 12.0)

        def _handler(h, req):
            chunks = [
                "event: content_block_start\ndata: "
                + json.dumps({"type": "content_block_start", "content_block": {"type": "thinking"}})
                + "\n\n",
                "event: content_block_delta\ndata: "
                + json.dumps({"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "analyse 1 "}})
                + "\n\n",
                "event: content_block_delta\ndata: "
                + json.dumps({"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "analyse 2 "}})
                + "\n\n",
                "event: content_block_delta\ndata: "
                + json.dumps({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Réponse finale Claude."}})
                + "\n\n",
            ]
            # 3 pauses de 0.16s = ~0.48s avant le 1er text_delta (> ttft_timeout_s=0.30s)
            _send_sse_chunks(h, chunks, delay_s=0.16)

        srv = _MockHTTPServer(_handler)
        transport = HTTPTransport(http2=False)
        try:
            engine = ClaudeEngine("sk-ant-fake-think-12345", base_url=srv.base_url, transport=transport)
            m_fast = AppConfig().fast_mode
            m_fast.model = "claude-haiku-5-5"
            m_fast.provider = "claude"
            m_fast.power_level = "off"
            res = engine.process_text("bonjour", m_fast, "sys", timeout_s=5.0, ttft_timeout_s=0.30)
            self.assertEqual(res.text, "Réponse finale Claude.")
            self.assertGreater(res.ttft_ms, 0)
            transport.close()
            self.assertEqual(transport._warmed_origins, set())
        finally:
            transport.close()
            srv.close()

    def test_p1_router_preserves_attempts_and_fails_over_network_error(self) -> None:
        import json

        from tuxthographe.config import AppConfig
        from tuxthographe.core.error_catalog import TuxCatalogError
        from tuxthographe.core.http_transport import HTTPTransport, TransportNetworkError
        from tuxthographe.core.routing import HybridRouter
        from tuxthographe.engines.claude import ClaudeEngine
        from tuxthographe.engines.gemini import GeminiEngine
        from tuxthographe.engines.registry import LLMEngineRegistry

        # 1) Échec cloud complet -> TuxCatalogError avec attempts non vides
        def _handler_503(h, req):
            _send_json_error(h, 503, "All down")

        srv_err = _MockHTTPServer(_handler_503)
        transport = HTTPTransport(http2=False)
        try:
            cfg = AppConfig(active_provider="gemini", auto_provider_fallback=False)
            cfg.set_provider_api_keys("gemini", ["AIzaAllDown1111111111"])
            reg = LLMEngineRegistry(cfg, gemini_engine=GeminiEngine(base_url=srv_err.base_url, transport=transport))
            router = HybridRouter(registry=reg)
            with self.assertRaises(TuxCatalogError) as ctx:
                router.process_text("test", cfg.fast_mode, "sys", cfg, timeout_s=5.0)
            self.assertEqual(ctx.exception.code, "TUX-API-503")
            self.assertTrue(ctx.exception.attempts)
        finally:
            transport.close()
            srv_err.close()

        # 2) TransportNetworkError (serveur local éteint) -> bascule auto vers Claude
        def _handler_claude(h, req):
            chunks = [
                "event: content_block_delta\ndata: "
                + json.dumps({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Bascule réseau OK."}})
                + "\n\n",
            ]
            _send_sse_chunks(h, chunks)

        srv_ok = _MockHTTPServer(_handler_claude)
        transport2 = HTTPTransport(http2=False)
        try:
            cfg2 = AppConfig(
                active_provider="openai_compatible",
                openai_base_url="http://127.0.0.1:1/v1",
                auto_provider_fallback=True,
                provider_fallback_order=["openai_compatible", "claude", "gemini"],
            )
            cfg2.fast_mode.provider = "openai_compatible"
            cfg2.fast_mode.model = "local-model"
            cfg2.set_provider_api_keys("claude", ["sk-ant-NetFailover12345"])

            class _DeadEngine:
                provider_id = "openai_compatible"

                def set_api_key(self, _key: str) -> None:
                    return

                def set_base_url(self, _url: str) -> None:
                    return

                def process_single_attempt(self, *args, **kwargs):
                    raise TransportNetworkError("Connection refused", latency_ms=5)

            reg2 = LLMEngineRegistry(
                cfg2,
                claude_engine=ClaudeEngine(base_url=srv_ok.base_url, transport=transport2),
                openai_engine=_DeadEngine(),  # type: ignore[arg-type]
            )
            router2 = HybridRouter(registry=reg2)
            res = router2.process_text("bonjour", cfg2.fast_mode, "sys", cfg2, timeout_s=5.0)
            self.assertEqual(res.provider, "claude")
            self.assertEqual(res.text, "Bascule réseau OK.")
            self.assertEqual(res.attempts[0]["error_code"], "TUX-NET-DNS")
            self.assertEqual(res.attempts[1]["outcome"], "success")
        finally:
            transport2.close()
            srv_ok.close()

    def test_p1_sandbox_routes_through_hybrid_router(self) -> None:
        import json
        import queue
        from unittest.mock import MagicMock

        from tuxthographe.config import AppConfig
        from tuxthographe.controller import TuxthographeController
        from tuxthographe.core.error_catalog import TuxCatalogError
        from tuxthographe.core.http_transport import HTTPTransport
        from tuxthographe.core.privacy import SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS
        from tuxthographe.engines.claude import ClaudeEngine
        from tuxthographe.engines.gemini import GeminiEngine

        def _handler(h, req):
            path = req["path"]
            if "streamGenerateContent" in path:
                gkey = req["headers"].get("x-goog-api-key", "")
                if gkey == "AIzaSandKey1111111111":
                    _send_json_error(h, 429, "Rate limit per minute exceeded")
                    return
                payload = json.dumps({"candidates": [{"content": {"parts": [{"text": "Sandbox key2 OK."}]}}]})
                _send_sse_chunks(h, [f"data: {payload}\n\n"])
                return
            if path.endswith("/messages"):
                chunks = [
                    "event: content_block_delta\ndata: "
                    + json.dumps({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Claude OK"}})
                    + "\n\n",
                ]
                _send_sse_chunks(h, chunks)
                return
            _send_json_error(h, 404, "unknown")

        srv = _MockHTTPServer(_handler)
        transport = HTTPTransport(http2=False)
        try:
            cfg = AppConfig(active_provider="gemini", persist_history=False)
            cfg.set_provider_api_keys("gemini", ["AIzaSandKey1111111111", "AIzaSandKey2222222222"])
            gem = GeminiEngine(base_url=srv.base_url, transport=transport)
            cla = ClaudeEngine(base_url=srv.base_url, transport=transport)
            fake_ops = MagicMock()
            fake_ops.VK_RIGHT = 0x27
            ctrl = TuxthographeController(config=cfg, ui_queue=queue.Queue(), gemini_engine=gem, ops_module=fake_ops)
            ctrl.llm_registry.claude = cla

            res = ctrl.run_sandbox_test("bonjour", "fast", "default")
            self.assertEqual(res.text, "Sandbox key2 OK.")
            self.assertEqual(res.key_index, 1)
            self.assertTrue(res.routing_decision)
            self.assertGreaterEqual(len(res.attempts), 2)
            trace = ctrl.telemetry.get_trace_by_id(res.trace_id)
            self.assertIsNotNone(trace)
            self.assertTrue(trace.routing_decision)
            self.assertGreaterEqual(len(trace.attempts), 2)

            # Liste noire respectée aussi dans run_sandbox_test (0 requête réseau)
            before = srv.count()
            blocked_cfg = AppConfig(
                active_provider="gemini",
                persist_history=False,
                privacy_blacklist_enabled=True,
                privacy_blacklist_keywords=list(SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS),
            )
            blocked_cfg.set_provider_api_keys("gemini", ["AIzaSandKey2222222222"])
            # "ai_prompt" -> url chatgpt.com (non bloquée), ajoutons chatgpt.com en mot-clé
            blocked_cfg.privacy_blacklist_keywords.append("chatgpt.com")
            with self.assertRaises(TuxCatalogError) as ctx_priv:
                ctrl.run_sandbox_test("secret", "fast", "ai_prompt", config_override=blocked_cfg)
            self.assertEqual(ctx_priv.exception.code, "TUX-PRIV-BLOCK")
            self.assertEqual(srv.count(), before)
        finally:
            transport.close()
            srv.close()

    def test_p1_set_provider_api_key_replaces_index_zero(self) -> None:
        from tuxthographe.config import AppConfig

        cfg = AppConfig()
        cfg.set_provider_api_keys("gemini", ["AIzaOldRevoked111111", "AIzaBackupKey222222"])
        cfg.set_provider_api_key("gemini", "AIzaNewPrimary333333")
        self.assertEqual(
            cfg.get_stored_api_keys("gemini"),
            ["AIzaNewPrimary333333", "AIzaBackupKey222222"],
        )
        self.assertNotIn("AIzaOldRevoked111111", cfg.get_stored_api_keys("gemini"))

    def test_p1_privacy_word_boundaries_and_uia_linux_parity(self) -> None:
        from tuxthographe.core.privacy import (
            SUGGESTED_PRIVACY_BLACKLIST_APPS,
            SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS,
            evaluate_privacy_blacklist,
        )
        from tuxthographe.core.uia_rules import ELECTRON_PANE_ALLOWED_EXES

        # Vrais positifs bloqués
        for exe, title, url in (
            ("chrome.exe", "Ameli - Mon compte", ""),
            ("firefox.exe", "Assuré", "https://assure.ameli.fr/PortailAS"),
            ("chrome.exe", "BNP Paribas", "https://mabanque.bnpparibas"),
            ("signal-desktop", "Signal", ""),
        ):
            with self.subTest(expected_block=(exe, title, url)):
                res = evaluate_privacy_blacklist(
                    exe_name=exe,
                    window_title=title,
                    url=url,
                    blacklist_apps=SUGGESTED_PRIVACY_BLACKLIST_APPS,
                    blacklist_keywords=SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS,
                )
                self.assertTrue(res.blocked)

        # Faux positifs NOT bloqués
        for exe, title, url in (
            ("notepad.exe", "Amélioration du projet", ""),
            ("thunderbird.exe", "Mail à Amelie", ""),
            ("chrome.exe", "Code abclclxyz", "https://example.com/abclclxyz"),
            ("autosignal.exe", "Outil interne", ""),
        ):
            with self.subTest(expected_allow=(exe, title, url)):
                res = evaluate_privacy_blacklist(
                    exe_name=exe,
                    window_title=title,
                    url=url,
                    blacklist_apps=SUGGESTED_PRIVACY_BLACKLIST_APPS,
                    blacklist_keywords=SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS,
                )
                self.assertFalse(res.blocked, f"Faux positif inattendu : {res}")

        # Parité Linux WM_CLASS dans uia_rules
        for wm in ("discordptb", "discordcanary", "teams", "teams-for-linux", "whatsapp", "whatsapp-for-linux", "telegram", "telegram-desktop"):
            self.assertIn(wm, ELECTRON_PANE_ALLOWED_EXES)


class TestPalier2NaturalStyleAndTwoWays(unittest.TestCase):
    """Tests autonomes Palier 2 : style naturel, post-nettoyage, patch JSON, empreinte Few-Shot & benchmark."""

    def test_p2_prompts_migration_and_portable_config(self) -> None:
        from tuxthographe.config import (
            CLASSIC_REFORMULATE_PROMPT,
            DEFAULT_REFORMULATE_PROMPT,
            V01_DEFAULT_REFORMULATE_PROMPT,
            V02_DEFAULT_REFORMULATE_PROMPT,
            V03_DEFAULT_REFORMULATE_PROMPT,
            V05_P1_DEFAULT_REFORMULATE_PROMPT,
            AppConfig,
            export_portable_config,
            import_portable_config,
            render_system_prompt,
        )

        # Consignes positives anti-tics IA & burstiness, plus de "sublime" / "enrichis"
        low = DEFAULT_REFORMULATE_PROMPT.lower()
        self.assertNotIn("sublime", low)
        self.assertNotIn("enrichis", low)
        self.assertIn("tiret cadratin", low)
        self.assertIn("il convient de", low)
        self.assertIn("longueur des phrases", low)

        # Migration douce v0.1 / v0.2 / v0.3 / v0.5-P1 -> Palier 2
        for old_prompt in (
            V01_DEFAULT_REFORMULATE_PROMPT,
            V02_DEFAULT_REFORMULATE_PROMPT,
            V03_DEFAULT_REFORMULATE_PROMPT,
            V05_P1_DEFAULT_REFORMULATE_PROMPT,
        ):
            migrated = AppConfig.from_dict({"reformulate_mode": {"system_prompt": old_prompt}})
            self.assertEqual(migrated.reformulate_mode.system_prompt, DEFAULT_REFORMULATE_PROMPT)

        # Prompt personnalisé strictement préservé
        custom_prompt = "Mon prompt de reformulation personnel unique."
        custom = AppConfig.from_dict({"reformulate_mode": {"system_prompt": custom_prompt}})
        self.assertEqual(custom.reformulate_mode.system_prompt, custom_prompt)

        # Toggle natural_style_enabled=False bascule vers CLASSIC_REFORMULATE_PROMPT (sauf prompt perso)
        cfg = AppConfig()
        self.assertTrue(cfg.natural_style_enabled)
        self.assertTrue(cfg.surgical_patch_enabled)
        self.assertEqual(cfg.surgical_patch_min_chars, 200)
        self.assertFalse(cfg.style_footprint_enabled)
        self.assertEqual(cfg.style_footprint_scope, "per_profile")
        self.assertFalse(cfg.has_custom_reformulate_prompt())
        self.assertTrue(custom.has_custom_reformulate_prompt())
        custom.natural_style_enabled = False
        custom.apply_natural_reformulate_prompt()
        self.assertFalse(custom.has_custom_reformulate_prompt())
        self.assertTrue(custom.natural_style_enabled)
        self.assertEqual(custom.reformulate_mode.system_prompt, DEFAULT_REFORMULATE_PROMPT)
        # Re-crée custom pour la suite des vérifications de rendu personnalisé
        custom = AppConfig.from_dict({"reformulate_mode": {"system_prompt": custom_prompt}})

        prof = cfg.get_profile_by_id("default")
        rendered_nat = render_system_prompt(cfg.reformulate_mode, prof, [], natural_style_enabled=True)
        rendered_cls = render_system_prompt(cfg.reformulate_mode, prof, [], natural_style_enabled=False)
        self.assertIn("il convient de", rendered_nat)
        self.assertNotIn("il convient de", rendered_cls)
        self.assertIn("classique et soigné", rendered_cls)

        rendered_custom_off = render_system_prompt(custom.reformulate_mode, prof, [], natural_style_enabled=False)
        self.assertEqual(rendered_custom_off, custom_prompt)

        # Round-trip portable sans fuite de clé
        cfg.natural_style_enabled = False
        cfg.surgical_patch_enabled = False
        cfg.surgical_patch_min_chars = 350
        cfg.style_footprint_enabled = True
        cfg.style_footprint_scope = "per_profile"
        cfg.style_footprint_by_profile = {"mail_pro": ["Salut, merci pour ton retour rapide sur le dossier."]}
        cfg.show_style_metrics_in_sandbox = True
        cfg.set_provider_api_keys("gemini", ["AIzaSecretKey1234567890"])

        exported = export_portable_config(cfg)
        self.assertEqual(exported["api_key"], "")
        self.assertEqual(exported["provider_api_keys"], {})
        self.assertEqual(exported["surgical_patch_min_chars"], 350)
        self.assertEqual(exported["style_footprint_scope"], "per_profile")

        fresh = AppConfig()
        imported, _ignored = import_portable_config(fresh, exported)
        self.assertFalse(imported.natural_style_enabled)
        self.assertFalse(imported.surgical_patch_enabled)
        self.assertEqual(imported.surgical_patch_min_chars, 350)
        self.assertTrue(imported.style_footprint_enabled)
        self.assertEqual(imported.style_footprint_scope, "per_profile")
        self.assertTrue(imported.show_style_metrics_in_sandbox)
        self.assertEqual(
            imported.get_style_footprint_examples("mail_pro"),
            ["Salut, merci pour ton retour rapide sur le dossier."],
        )

    def test_p2_typography_cleanup_and_preservation(self) -> None:
        from tuxthographe.core.natural_style import clean_llm_typography
        from tuxthographe.llm_common import finalize_llm_output

        # Retrait de —, **gras**, ### titre, puces et guillemets parasites ajoutés
        orig = "Bonjour Marc, j'arrive demain pour le projet important."
        llm_slop = '"### Réponse\nBonjour Marc — comme convenu — j\'arrive demain pour le **projet important**."'
        cleaned = finalize_llm_output(orig, llm_slop, natural_style_cleanup=True)
        self.assertNotIn("—", cleaned)
        self.assertNotIn("**", cleaned)
        self.assertNotIn("###", cleaned)
        self.assertFalse(cleaned.startswith('"'))
        self.assertIn("projet important", cleaned)

        # Listes à puces non demandées aplaties en prose fluide sans perte de mots
        orig_line = "Il faut vérifier le menu, les boutons et les couleurs."
        llm_bullets = "Il faut vérifier :\n- Le menu\n- Les boutons\n- Les couleurs"
        cleaned_b = clean_llm_typography(orig_line, llm_bullets, enabled=True)
        self.assertNotIn("\n- ", cleaned_b)
        self.assertIn("menu", cleaned_b.lower())
        self.assertIn("boutons", cleaned_b.lower())
        self.assertIn("couleurs", cleaned_b.lower())

        # Conservation stricte si présents dans l'original (y compris code, URL, __init__, 2020–2025, #tag)
        orig_rich = (
            "Le résultat — très clair — est **validé** dans `app.py` (__init__) pour 2020–2025.\n"
            "- Point #urgent\n"
            "- Voir https://example.org/a--b?x=1"
        )
        self.assertEqual(clean_llm_typography(orig_rich, orig_rich, enabled=True), orig_rich)

        # Protection du code et __init__ même si l'original n'avait pas de ** ou __
        orig_plain = "Regarde `a — **b**` et __init__ et 2020–2025 sur https://example.org/test."
        cand_plain = "Regarde `a — **b**` et __init__ et 2020–2025 sur https://example.org/test."
        self.assertEqual(clean_llm_typography(orig_plain, cand_plain, enabled=True), cand_plain)

        # Apostrophe typographique conservée par défaut (Q2.6), normalisable seulement sur demande explicite
        self.assertEqual(
            clean_llm_typography("J'arrive l'après-midi.", "J’arrive l’après-midi.", enabled=True),
            "J’arrive l’après-midi.",
        )
        self.assertEqual(
            clean_llm_typography(
                "J'arrive l'après-midi.",
                "J’arrive l’après-midi.",
                enabled=True,
                normalize_apostrophes=True,
            ),
            "J'arrive l'après-midi.",
        )

        # Désactivation respectée
        self.assertEqual(
            finalize_llm_output(orig, llm_slop, natural_style_cleanup=False),
            llm_slop,
        )

        # Sortie JSON de patch jamais altérée
        raw_json = '[{"find": "a — b", "replace": "**c**"}]'
        self.assertEqual(clean_llm_typography("texte", raw_json, enabled=True), raw_json)

    def test_p2_surgical_patch_unit_and_router_mock_server_fallback(self) -> None:
        import json

        from tuxthographe.config import AppConfig
        from tuxthographe.core.http_transport import HTTPTransport
        from tuxthographe.core.routing import HybridRouter
        from tuxthographe.core.surgical_patch import (
            apply_surgical_patches,
            parse_surgical_patches,
        )
        from tuxthographe.engines.gemini import GeminiEngine
        from tuxthographe.engines.registry import LLMEngineRegistry

        long_text = (
            "Bonjour a toute l'equipe, merci pour votre aide hier soir pendant la mise en ligne. "
            "Le chat est sur le tapis et un autre chat est dans le jardin. "
            "J'espere que tout sera pret demain matin pour la reunion de suivi avec nos partenaires."
        )
        self.assertGreater(len(long_text), 200)

        # Occurrences multiples : ambigu -> repli ; désambiguïsé -> succès
        p_amb, err = parse_surgical_patches('[{"find": "est", "replace": "dort"}]')
        self.assertEqual(err, "")
        assert p_amb is not None
        r_amb = apply_surgical_patches(long_text, p_amb)
        self.assertFalse(r_amb.ok)
        self.assertEqual(r_amb.reason, "ambiguous_multiple_occurrences")

        p_occ, _ = parse_surgical_patches('[{"find": "est", "replace": "dort", "occurrence": 2}]')
        assert p_occ is not None
        r_occ = apply_surgical_patches(long_text, p_occ)
        self.assertTrue(r_occ.ok)
        self.assertIn("Le chat est sur le tapis et un autre chat dort dans le jardin.", r_occ.text)

        # Chevauchement -> repli
        p_ov, _ = parse_surgical_patches(
            '[{"find": "toute l\'equipe", "replace": "toute l\'équipe"}, '
            '{"find": "equipe, merci", "replace": "équipe, merci"}]'
        )
        assert p_ov is not None
        r_ov = apply_surgical_patches(long_text, p_ov)
        self.assertFalse(r_ov.ok)
        self.assertEqual(r_ov.reason, "overlapping_patches")

        # Test complet via serveur HTTP mock : 1) patch valide, 2) JSON tronqué -> fallback transparent, 3) court -> 1 requête
        scenario = {"mode": "valid"}

        def _handler(h, req):
            body_obj = json.loads(req["body"])
            sys_txt = body_obj["systemInstruction"]["parts"][0]["text"]
            is_patch_call = '"find":' in sys_txt
            if scenario["mode"] == "valid" and is_patch_call:
                out = '[{"find": "Bonjour a toute l\'equipe", "replace": "Bonjour à toute l\'équipe"}, {"find": "J\'espere", "replace": "J\'espère"}]'
            elif scenario["mode"] == "broken_json" and is_patch_call:
                out = '[{"find": "Bonjour a toute", "replace": "Bonjour à toute"'
            else:
                out = "Texte corrigé en mode complet."
            payload = json.dumps(
                {
                    "candidates": [{"content": {"parts": [{"text": out}]}}],
                    "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 10},
                }
            )
            _send_sse_chunks(h, [f"data: {payload}\n\n"])

        srv = _MockHTTPServer(_handler)
        transport = HTTPTransport(http2=False)
        try:
            cfg = AppConfig(active_provider="gemini", auto_provider_fallback=False)
            cfg.set_provider_api_keys("gemini", ["AIzaPatchKey1234567890"])
            gem = GeminiEngine("AIzaPatchKey1234567890", base_url=srv.base_url, transport=transport)
            reg = LLMEngineRegistry(config=cfg, gemini_engine=gem)
            router = HybridRouter(registry=reg)

            # 1) Patch valide sur texte > 200 car. -> 1 seule requête, correction chirurgicale
            res_ok = router.process_text(long_text, cfg.fast_mode, "sys", cfg, timeout_s=5.0)
            self.assertEqual(srv.count(), 1)
            self.assertTrue(res_ok.used_surgical_patch)
            self.assertEqual(res_ok.surgical_patch_count, 2)
            self.assertIn("Bonjour à toute l'équipe", res_ok.text)
            self.assertIn("J'espère", res_ok.text)
            self.assertNotIn('"find":', res_ok.text)

            # 2) JSON tronqué -> repli transparent vers mode complet (2 requêtes), 0 fuite JSON
            before = srv.count()
            scenario["mode"] = "broken_json"
            res_fb = router.process_text(long_text + " Merci d'avance.", cfg.fast_mode, "sys", cfg, timeout_s=5.0)
            self.assertEqual(srv.count() - before, 2)
            self.assertFalse(res_fb.used_surgical_patch)
            self.assertEqual(res_fb.text, "Texte corrigé en mode complet.")
            self.assertNotIn('"find":', res_fb.text)
            self.assertIn("surgical_fallback->full_text", res_fb.routing_decision)
            self.assertTrue(any(a.get("error_code") == "SURGICAL_FALLBACK" for a in res_fb.attempts))

            # 3) Texte court (< 200 car.) -> mode direct (1 requête, pas de patch JSON)
            before_short = srv.count()
            scenario["mode"] = "valid"
            res_short = router.process_text("bonjour tout le monde", cfg.fast_mode, "sys", cfg, timeout_s=5.0)
            self.assertEqual(srv.count() - before_short, 1)
            self.assertFalse(res_short.used_surgical_patch)
            self.assertEqual(res_short.text, "Texte corrigé en mode complet.")
        finally:
            transport.close()
            srv.close()

    def test_p2_style_footprint_few_shot_sanitization_and_telemetry(self) -> None:
        from tuxthographe.config import AppConfig, render_system_prompt
        from tuxthographe.controller import HistoryEntry
        from tuxthographe.core.natural_style import (
            STYLE_FOOTPRINT_MAX_EXAMPLES,
            build_style_footprint_instruction,
            extract_style_example_from_history,
        )
        from tuxthographe.telemetry import TelemetryManager

        # 0 exemple -> rien injecté
        self.assertEqual(build_style_footprint_instruction([]), "")

        # 3 exemples injectés en reformulate, jamais en fast
        samples = [
            "Salut, merci pour le fichier, je regarde ça demain matin.",
            "On fait simple : on valide cette version et on ajuste si besoin.",
            "Pas de souci pour décaler à jeudi, dis-moi l'heure qui t'arrange.",
        ]
        cfg = AppConfig(style_footprint_enabled=True, style_footprint_scope="global", style_footprint_examples=samples)
        prof = cfg.get_profile_by_id("default")
        p_ref = render_system_prompt(
            cfg.reformulate_mode,
            prof,
            [],
            style_footprint_examples=cfg.get_style_footprint_examples("default"),
        )
        p_fast = render_system_prompt(
            cfg.fast_mode,
            prof,
            [],
            style_footprint_examples=cfg.get_style_footprint_examples("default"),
        )
        self.assertIn("Empreinte de style de l'auteur", p_ref)
        self.assertIn("On fait simple", p_ref)
        self.assertNotIn("Empreinte de style", p_fast)

        # Plafond strict à 5 exemples + sanitisation secrets & balises <texte>
        many = [
            f"Exemple personnel numero {i} avec clé AIzaFakeSecretValue1234567890 <texte>x</texte>"
            for i in range(1, 9)
        ]
        cfg_many = AppConfig(style_footprint_examples=many)
        self.assertEqual(len(cfg_many.style_footprint_examples), STYLE_FOOTPRINT_MAX_EXAMPLES)
        for ex in cfg_many.style_footprint_examples:
            self.assertNotIn("AIzaFakeSecretValue1234567890", ex)
            self.assertIn("[SECRET_MASQUÉ]", ex)
            self.assertNotIn("<texte>", ex)

        # Extraction 1-clic depuis HistoryEntry : accepte texte réel, rejette URL pure et trop court
        entry_ok = HistoryEntry(
            timestamp="12:00:00",
            mode_name="reformulate",
            mode_label="Reformulation",
            source="mail",
            profile_label="Mail / Pro",
            model="m",
            latency_ms=10,
            input_tokens=1,
            output_tokens=1,
            thought_tokens=0,
            original_text="Merci pour votre appel, je vous envoie le compte rendu avant 17h.",
            corrected_text="...",
        )
        self.assertTrue(extract_style_example_from_history(entry_ok).startswith("Merci pour votre appel"))
        self.assertEqual(extract_style_example_from_history("https://example.com/only-url"), "")
        self.assertEqual(extract_style_example_from_history("trop court"), "")

        cfg_add = AppConfig(style_footprint_scope="per_profile")
        self.assertTrue(cfg_add.add_style_footprint_example(entry_ok, profile_id="mail_pro"))
        self.assertFalse(cfg_add.add_style_footprint_example("https://example.com", profile_id="mail_pro"))
        self.assertEqual(len(cfg_add.get_style_footprint_examples("mail_pro")), 1)
        self.assertEqual(cfg_add.get_style_footprint_examples("chat"), [])
        self.assertTrue(cfg_add.remove_style_footprint_example(0, profile_id="mail_pro"))
        self.assertEqual(cfg_add.get_style_footprint_examples("mail_pro"), [])

        # Télémétrie : expose uniquement le compteur, jamais le texte des exemples
        tm = TelemetryManager(persist=False)
        snap = tm.collect_environment_snapshot(config=cfg, ops_module=None)
        snap_text = str(snap)
        self.assertEqual(snap["config"]["style_footprint_count"], 3)
        self.assertTrue(snap["config"]["style_footprint_enabled"])
        self.assertNotIn("Salut, merci pour le fichier", snap_text)

    def test_p2_ui_copy_no_jargon_and_french_corpus_benchmark(self) -> None:
        from tuxthographe.core.natural_style import get_style_ui_copy
        from tests.benchmark_natural_style import run_benchmark

        copy_map = get_style_ui_copy()
        for key in ("natural_style", "surgical_patch", "style_footprint", "style_metrics"):
            self.assertIn(key, copy_map)
        self.assertEqual(
            copy_map["natural_style"]["apply_prompt_button"],
            "Appliquer le nouveau prompt naturel",
        )

        banned = ("dpapi", "sse", "ttft", "regex", "json", "mmap", "payload")
        all_copy = " ".join(v for section in copy_map.values() for v in section.values()).lower()
        import re

        for term in banned:
            self.assertIsNone(
                re.search(rf"\b{re.escape(term)}\b", all_copy),
                f"Jargon interdit dans STYLE_UI_COPY : {term}",
            )

        report = run_benchmark()
        self.assertEqual(report["style"]["preserve_failures"], [])
        self.assertEqual(report["style"]["removal_failures"], [])
        self.assertLess(report["style"]["v05_cliches_total"], report["style"]["v04_cliches_total"])
        self.assertEqual(report["surgical"]["corruptions"], 0)
        self.assertEqual(report["surgical"]["json_leaks"], 0)
        self.assertEqual(report["surgical"]["fallback_safety_pct"], 100.0)
        self.assertEqual(report["surgical"]["valid_rate_pct"], 100.0)
        self.assertLess(report["perf"]["avg_ms_per_item"], 5.0)

    def test_p2_audit_edge_cases_think_crlf_dashes_code_and_config(self) -> None:
        from tuxthographe.config import (
            AppConfig,
            CLASSIC_REFORMULATE_PROMPT,
            DEFAULT_REFORMULATE_PROMPT,
            render_system_prompt,
        )
        from tuxthographe.core.natural_style import (
            clean_llm_typography,
            detect_added_typographic_tics,
            sanitize_style_examples,
        )
        from tuxthographe.core.surgical_patch import apply_surgical_patches, parse_surgical_patches

        # Patch JSON avec préfixe <think>, wrapper <texte> et texte multi-lignes Windows CRLF
        wrapped_raw = (
            "<think>raisonnement interne</think>\n"
            "<texte>\n"
            "```json\n"
            '[{"find": "bonjour\\nle monde", "replace": "Bonjour\\nle monde"}]\n'
            "```\n"
            "</texte>"
        )
        patches, err = parse_surgical_patches(wrapped_raw)
        self.assertEqual(err, "")
        assert patches is not None
        crlf_src = "bonjour\r\nle monde\r\nFin."
        res_crlf = apply_surgical_patches(crlf_src, patches)
        self.assertTrue(res_crlf.ok)
        self.assertEqual(res_crlf.text, "Bonjour\r\nle monde\r\nFin.")

        # _normalize_em_dash en début/fin de ligne ne doit pas insérer de virgule parasite
        orig_lines = "Ligne un.\nIncise.\nLigne trois."
        cand_lines = "Ligne un.\n—Incise—\nLigne trois."
        cleaned_lines = clean_llm_typography(orig_lines, cand_lines, enabled=True)
        self.assertNotIn("—", cleaned_lines)
        self.assertNotIn(", Incise", cleaned_lines)
        self.assertNotIn("Incise,", cleaned_lines)

        # Puce vide ignorée lors de l'aplatissement
        cleaned_bullets = clean_llm_typography(
            "A vérifier : le menu et les boutons.",
            "A vérifier :\n- .\n- Le menu\n- Les boutons",
            enabled=True,
        )
        self.assertNotIn(": ,", cleaned_bullets)
        self.assertIn("le menu", cleaned_bullets.lower())
        self.assertIn("les boutons", cleaned_bullets.lower())

        # ** et — dans un bloc de code de l'original ne doivent pas désactiver le nettoyage en prose
        orig_with_code = "Regarde `a ** b` et explique le point important."
        cand_with_prose_bold = "Regarde `a ** b` et explique le **point important**."
        self.assertIn("markdown_bold", detect_added_typographic_tics(orig_with_code, cand_with_prose_bold))
        cleaned_code_prose = clean_llm_typography(orig_with_code, cand_with_prose_bold, enabled=True)
        self.assertIn("`a ** b`", cleaned_code_prose)
        self.assertNotIn("**point important**", cleaned_code_prose)

        # Balise <texte> avec attributs/espaces nettoyée
        san = sanitize_style_examples(["Salut < texte role='x' >toi</texte > merci."])
        self.assertEqual(san, ["Salut toi merci."])

        # Symétrie CLASSIC -> DEFAULT quand natural_style_enabled=True
        cfg_cls = AppConfig(natural_style_enabled=True)
        cfg_cls.reformulate_mode.system_prompt = CLASSIC_REFORMULATE_PROMPT
        rendered = render_system_prompt(
            cfg_cls.reformulate_mode,
            cfg_cls.get_profile_by_id("default"),
            [],
            natural_style_enabled=True,
        )
        self.assertEqual(
            rendered.splitlines()[0],
            DEFAULT_REFORMULATE_PROMPT.splitlines()[0],
        )

        # Tolérance AppConfig.from_dict aux entiers invalides / bools / zéro
        bad_cfg = AppConfig.from_dict(
            {
                "surgical_patch_min_chars": "abc",
                "local_idle_unload_s": 0,
                "battery_saver_threshold_pct": "oops",
            }
        )
        self.assertEqual(bad_cfg.surgical_patch_min_chars, 200)
        self.assertEqual(bad_cfg.local_idle_unload_s, 0)
        self.assertEqual(bad_cfg.battery_saver_threshold_pct, 20)
        neg_cfg = AppConfig.from_dict({"surgical_patch_min_chars": -10})
        self.assertEqual(neg_cfg.surgical_patch_min_chars, 200)


class TestPalier3LocalAIAndProbes(unittest.TestCase):
    """Tests autonomes Palier 3 : sondes matériel/réseau, Grammalecte, téléchargeur, llama-server & batterie."""

    def test_p3_hardware_probe_matrix_and_live(self) -> None:
        from tuxthographe.core.hardware_probe import (
            BatteryInfo,
            GpuInfo,
            HardwareProfile,
            build_hardware_summary_fr,
            probe_battery,
            probe_hardware,
            recommend_local_tier,
        )

        # PC 4 Go RAM -> classique
        tier, backend, warnings = recommend_local_tier(
            ram_total_mb=4096, ram_available_mb=1800, cpu_physical_cores=2, has_avx2=True, arch="x64"
        )
        self.assertEqual(tier, "classique")
        self.assertEqual(backend, "cpu")
        self.assertTrue(warnings)

        # PC 8 Go RAM CPU AVX2 -> equilibre
        tier, backend, _ = recommend_local_tier(
            ram_total_mb=8192, ram_available_mb=4500, cpu_physical_cores=4, has_avx2=True, arch="x64"
        )
        self.assertEqual(tier, "equilibre")
        self.assertEqual(backend, "cpu")

        # PC 16 Go RAM + GPU 8 Go -> puissant + vulkan
        tier, backend, _ = recommend_local_tier(
            ram_total_mb=16384, ram_available_mb=10000, cpu_physical_cores=6, has_avx2=True, arch="x64", gpu_vram_mb=8192
        )
        self.assertEqual(tier, "puissant")
        self.assertEqual(backend, "vulkan")

        # PC sans AVX2 -> classique même avec 16 Go RAM
        tier, backend, warnings = recommend_local_tier(
            ram_total_mb=16384, ram_available_mb=12000, cpu_physical_cores=8, has_avx2=False, arch="x64"
        )
        self.assertEqual(tier, "classique")
        self.assertEqual(backend, "cpu")
        self.assertTrue(any("AVX2" in w for w in warnings))

        # macOS Apple Silicon 16 Go -> puissant + metal
        tier, backend, _ = recommend_local_tier(
            ram_total_mb=16384, ram_available_mb=9000, cpu_physical_cores=8, has_avx2=False, arch="arm64", os_name="darwin"
        )
        self.assertEqual(tier, "puissant")
        self.assertEqual(backend, "metal")

        # Résumé français lisible
        sample = HardwareProfile(
            ram_total_mb=8192,
            ram_available_mb=5120,
            cpu_physical_cores=4,
            primary_gpu=GpuInfo(name="RTX 4060", vendor="nvidia", vram_mb=8192, backend="vulkan"),
            battery=BatteryInfo(present=True, percent=15, plugged=False, power_saver=False),
            recommended_tier="equilibre",
        )
        summary = build_hardware_summary_fr(sample)
        self.assertIn("PC détecté", summary)
        self.assertIn("8,0 Go RAM", summary)
        self.assertIn("IA locale équilibrée", summary)

        # Test réel de la sonde matériel sur la machine courante (override manuel respecté)
        live = probe_hardware(tier_override="equilibre")
        self.assertGreater(live.ram_total_mb, 0)
        self.assertGreaterEqual(live.cpu_physical_cores, 1)
        self.assertIn(live.recommended_tier, ("classique", "equilibre", "puissant"))
        self.assertEqual(live.effective_tier, "equilibre")
        self.assertTrue(live.summary_fr.startswith("PC détecté :"))
        bat = probe_battery()
        self.assertIn("present", bat)
        self.assertIn("power_saver", bat)

    def test_p3_network_probe_windows_linux_and_live(self) -> None:
        from tuxthographe.core.network_probe import (
            NLM_CONNECTION_COST_APPROACHINGDATALIMIT,
            NLM_CONNECTION_COST_FIXED,
            NLM_CONNECTION_COST_OVERDATALIMIT,
            NLM_CONNECTION_COST_ROAMING,
            NLM_CONNECTION_COST_UNRESTRICTED,
            NLM_CONNECTION_COST_VARIABLE,
            NM_METERED_GUESS_NO,
            NM_METERED_GUESS_YES,
            NM_METERED_NO,
            NM_METERED_UNKNOWN,
            NM_METERED_YES,
            NetworkProbe,
            parse_nm_metered,
            parse_nmcli_output,
            parse_windows_connection_cost,
            probe_network,
        )

        # Windows NLM_CONNECTION_COST
        st_off = parse_windows_connection_cost(NLM_CONNECTION_COST_UNRESTRICTED, False)
        self.assertFalse(st_off.online)
        self.assertFalse(st_off.metered)

        st_wifi = parse_windows_connection_cost(NLM_CONNECTION_COST_UNRESTRICTED, True)
        self.assertTrue(st_wifi.online)
        self.assertFalse(st_wifi.metered)
        self.assertEqual(st_wifi.cost_type, "unrestricted")

        st_fixed = parse_windows_connection_cost(NLM_CONNECTION_COST_FIXED, True)
        self.assertTrue(st_fixed.metered)
        self.assertEqual(st_fixed.cost_type, "fixed")

        st_var = parse_windows_connection_cost(NLM_CONNECTION_COST_VARIABLE, True)
        self.assertTrue(st_var.metered)
        self.assertEqual(st_var.cost_type, "variable")

        st_over = parse_windows_connection_cost(NLM_CONNECTION_COST_FIXED | NLM_CONNECTION_COST_OVERDATALIMIT, True)
        self.assertTrue(st_over.metered)
        self.assertTrue(st_over.over_data_limit)

        st_app = parse_windows_connection_cost(NLM_CONNECTION_COST_FIXED | NLM_CONNECTION_COST_APPROACHINGDATALIMIT, True)
        self.assertTrue(st_app.metered)
        self.assertTrue(st_app.approaching_data_limit)

        st_roam = parse_windows_connection_cost(NLM_CONNECTION_COST_VARIABLE | NLM_CONNECTION_COST_ROAMING, True)
        self.assertTrue(st_roam.metered)
        self.assertTrue(st_roam.roaming)

        # Linux NetworkManager NMMetered (enum officiel : 1 & 3 = metered, 2 & 4 = NON metered !)
        self.assertTrue(parse_nm_metered(NM_METERED_YES, 70).metered)
        self.assertFalse(parse_nm_metered(NM_METERED_NO, 70).metered)
        self.assertTrue(parse_nm_metered(NM_METERED_GUESS_YES, 70).metered)
        self.assertFalse(parse_nm_metered(NM_METERED_GUESS_NO, 70).metered)
        self.assertFalse(parse_nm_metered(NM_METERED_UNKNOWN, 70).metered)
        self.assertFalse(parse_nm_metered(NM_METERED_YES, 20).online)

        # Fallback nmcli
        nmcli_met = parse_nmcli_output(
            "GENERAL.METERED:yes (guessed)\nGENERAL.STATE:100 (connected)\n",
            "full",
        )
        self.assertTrue(nmcli_met.online)
        self.assertTrue(nmcli_met.metered)
        nmcli_un = parse_nmcli_output(
            "GENERAL.METERED:no (guessed)\nGENERAL.STATE:100 (connected)\n",
            "full",
        )
        self.assertTrue(nmcli_un.online)
        self.assertFalse(nmcli_un.metered)
        nmcli_off = parse_nmcli_output("", "none")
        self.assertFalse(nmcli_off.online)

        # Cache TTL
        calls = 0

        def _fake_probe():
            nonlocal calls
            calls += 1
            return st_wifi

        np = NetworkProbe(cache_ttl_s=60.0, probe_fn=_fake_probe)
        self.assertTrue(np.is_online())
        self.assertFalse(np.is_metered())
        self.assertEqual(calls, 1)
        np.get_status(force_refresh=True)
        self.assertEqual(calls, 2)

        # Test réel de lecture réseau sur la machine (zéro téléchargement)
        live_net = probe_network()
        self.assertIn(live_net.connection_kind, ("unrestricted", "metered", "offline", "unknown"))
        self.assertTrue(bool(live_net.summary_fr))

    def test_p3_grammalecte_mock_and_real_15_sentences(self) -> None:
        import os
        import tempfile
        from pathlib import Path

        from tuxthographe.config import ModeConfig
        from tuxthographe.engines.grammalecte_engine import (
            GrammalecteEngine,
            _safe_extract_grammalecte_zip,
            install_grammalecte,
        )

        # 1. Test unitaire déterministe sur mock (fonctionne 100 % hors-ligne en CI)
        class _FakeChecker:
            class _Spell:
                def suggest(self, word: str):
                    if word == "reunion":
                        return [["Réunion", "réunion"]]
                    if word == "Tuxthographe":
                        return [["télégraphe"]]
                    return []

            oSpellChecker = _Spell()

            def getParagraphErrors(self, s: str, bSpellSugg: bool = True):
                gram = []
                spell = []
                idx = s.find("enfant joue")
                if idx >= 0:
                    gram.append({"nStart": idx, "nEnd": idx + len("enfant joue"), "aSuggestions": ["enfants jouent"]})
                idx_r = s.find("reunion")
                if idx_r >= 0:
                    spell.append({"nStart": idx_r, "nEnd": idx_r + len("reunion"), "sValue": "reunion", "aSuggestions": []})
                idx_t = s.find("Tuxthographe")
                if idx_t >= 0:
                    spell.append({"nStart": idx_t, "nEnd": idx_t + len("Tuxthographe"), "sValue": "Tuxthographe"})
                return (gram, spell)

        mock_eng = GrammalecteEngine(checker=_FakeChecker())
        self.assertTrue(mock_eng.is_available())
        res_fast = mock_eng.process_text(
            "  Les enfant joue avant la reunion avec Tuxthographe et `bonjur` https://example.com  ",
            ModeConfig(name="fast", label="Rapide", hotkey="Ctrl+Shift+Space", model=""),
            system_prompt="Mots à ne jamais modifier : Tuxthographe.",
        )
        self.assertEqual(res_fast.engine_kind, "classic_no_ai")
        self.assertIn("sans ia", res_fast.fallback_note.lower())
        self.assertIn("Les enfants jouent", res_fast.text)
        self.assertIn("réunion", res_fast.text)
        self.assertIn("Tuxthographe", res_fast.text)
        self.assertIn("`bonjur`", res_fast.text)
        self.assertIn("https://example.com", res_fast.text)
        self.assertTrue(res_fast.text.startswith("  "))
        self.assertTrue(res_fast.text.endswith("  "))

        res_ref = mock_eng.process_text(
            "Les enfant joue.",
            ModeConfig(name="reformulate", label="Reformulation", hotkey="Ctrl+Alt+Space", model=""),
        )
        self.assertIn("pas de reformulation", res_ref.fallback_note.lower())

        # 2. Test réel Grammalecte FR v2.3.0 sur 15 phrases françaises si archive présente ou téléchargement autorisé
        candidates = [
            Path(os.environ.get("TUXTHOGRAPHE_GRAMMALECTE_ZIP", "")) if os.environ.get("TUXTHOGRAPHE_GRAMMALECTE_ZIP") else None,
            Path.home() / ".gemini/antigravity/brain/e5a308e3-b25a-4a14-97cf-aaa194d000cf/scratch/Grammalecte-fr-v2.3.0.zip",
        ]
        local_zip = next((p for p in candidates if p is not None and p.exists()), None)

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            if local_zip is not None:
                _safe_extract_grammalecte_zip(local_zip, td_path)
            else:
                try:
                    install_grammalecte(td_path, allow_metered=True)
                except Exception as exc:
                    self.skipTest(f"Archive Grammalecte inaccessible en CI/hors-ligne : {exc}")

            real_eng = GrammalecteEngine(models_dir=td_path)
            self.assertTrue(real_eng.is_available())
            test_cases = [
                ("Les enfant joue dans le jardin.", "Les enfants jouent dans le jardin."),
                ("Elle est parti hier matin.", "Elle est partie hier matin."),
                ("Je vais a Paris demain matin.", "Je vais à Paris demain matin."),
                ("Ce livre et vraiment interessant.", "Ce livre est vraiment intéressant."),
                ("Mes amis sont venu nous voir.", "Mes amis sont venus nous voir."),
                ("Nous avons finis nos devoir.", "Nous avons fini nos devoirs."),
                ("Il faut qu il vienne tout de suite.", "Il faut qu’il vienne tout de suite."),
                ("Ils son arrivés en retard a la reunion.", "Ils sont arrivés en retard a la réunion."),
                ("Une grande maison blanc avec un jardin.", "Une grande maison blanche avec un jardin."),
                ("Bonjour Tuxthographe, voir https://example.com svp.", "Bonjour Tuxthographe, voir https://example.com svp."),
                ("Je suis arriver tôt ce matin.", "Je suis arrivé tôt ce matin."),
                ("Les fleurs sont trés belle au printemps.", "Les fleurs sont très belles au printemps."),
                ("La réunion est prévu pour demain.", "La réunion est prévue pour demain."),
                ("Le chat dort sur la chaisse.", "Le chat dort sur la chaise."),
                ("Il a beaucup de courage.", "Il a beaucoup de courage."),
            ]
            self.assertEqual(len(test_cases), 15)
            fixed_count = 0
            for src, expected in test_cases:
                out = real_eng.process_text(src, personal_dictionary=["Tuxthographe"])
                self.assertEqual(out.engine_kind, "classic_no_ai")
                self.assertIn("sans ia", out.fallback_note.lower())
                self.assertEqual(out.text, expected, f"Écart Grammalecte sur {src!r}")
                if out.text != src:
                    fixed_count += 1
            self.assertGreaterEqual(fixed_count, 13)

    def test_p3_model_downloader_range_sha256_metered_disk_storage(self) -> None:
        import hashlib
        import http.server
        import tempfile
        import threading
        from pathlib import Path
        from types import SimpleNamespace

        from tuxthographe.core.model_downloader import (
            ChecksumMismatchError,
            DownloadCancelledError,
            DownloadHandle,
            DownloadPausedError,
            InsufficientDiskSpaceError,
            MeteredConnectionBlockedError,
            ModelDownloader,
            delete_local_models,
            get_storage_usage,
            move_models_directory,
        )
        from tuxthographe.core.network_probe import NetworkProbe, NetworkStatus

        payload = (b"TuxthographeLocalModelChunk0123456789ABCDEF" * 4000)  # ~172 Ko
        good_sha = hashlib.sha256(payload).hexdigest()
        drop_first = {"enabled": True}

        class _RangeHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_GET(self):
                rng = self.headers.get("Range", "")
                if rng.startswith("bytes="):
                    start_s = rng.replace("bytes=", "").split("-")[0]
                    start = int(start_s) if start_s.isdigit() else 0
                    body = payload[start:]
                    self.send_response(206)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Range", f"bytes {start}-{len(payload) - 1}/{len(payload)}")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if drop_first["enabled"]:
                    drop_first["enabled"] = False
                    half = len(payload) // 2
                    self.wfile.write(payload[:half])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                self.wfile.write(payload)

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RangeHandler)
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        url = f"http://127.0.0.1:{server.server_address[1]}/model.gguf"

        try:
            with tempfile.TemporaryDirectory() as td:
                base = Path(td)
                dest = base / "models" / "model.gguf"
                metered_probe = NetworkProbe(
                    cache_ttl_s=0.0,
                    probe_fn=lambda: NetworkStatus(online=True, metered=True, cost_type="fixed", connection_kind="metered", summary_fr="Connexion 4G limitée."),
                )
                unrestricted_probe = NetworkProbe(
                    cache_ttl_s=0.0,
                    probe_fn=lambda: NetworkStatus(online=True, metered=False, cost_type="unrestricted", connection_kind="unrestricted"),
                )

                # 1. Blocage connexion 4G/limitée
                dl_met = ModelDownloader(network_probe=metered_probe, chunk_size=8192)
                with self.assertRaises(MeteredConnectionBlockedError):
                    dl_met.download(url, dest, expected_size_bytes=len(payload), expected_sha256=good_sha)

                # 2. Refus espace disque insuffisant
                dl_low_disk = ModelDownloader(
                    network_probe=unrestricted_probe,
                    disk_usage_fn=lambda _p: SimpleNamespace(free=1024),
                )
                with self.assertRaises(InsufficientDiskSpaceError):
                    dl_low_disk.download(url, dest, expected_size_bytes=len(payload), expected_sha256=good_sha)

                # 3. Coupure à 50 % puis reprise HTTP Range -> succès SHA-256
                dl_ok = ModelDownloader(network_probe=unrestricted_probe, chunk_size=8192)
                progress_events = []
                try:
                    dl_ok.download(url, dest, expected_size_bytes=len(payload), expected_sha256=good_sha, max_retries=0)
                except Exception:
                    pass
                part_file = dest.with_name(dest.name + ".part")
                self.assertTrue(part_file.exists())
                self.assertGreater(part_file.stat().st_size, 0)
                self.assertLess(part_file.stat().st_size, len(payload))

                dl_ok.download(
                    url,
                    dest,
                    expected_size_bytes=len(payload),
                    expected_sha256=good_sha,
                    on_progress=progress_events.append,
                )
                self.assertTrue(dest.exists())
                self.assertFalse(part_file.exists())
                self.assertEqual(dest.read_bytes(), payload)
                self.assertTrue(any(p.resumed for p in progress_events))

                # 4. Rejet SHA-256 corrompu
                bad_dest = base / "models" / "bad.gguf"
                with self.assertRaises(ChecksumMismatchError):
                    dl_ok.download(url, bad_dest, expected_size_bytes=len(payload), expected_sha256="0" * 64)
                self.assertFalse(bad_dest.exists())
                self.assertFalse(bad_dest.with_name("bad.gguf.part").exists())

                # 5. Pause (garde .part) et Annulation (supprime .part)
                pause_dest = base / "models" / "paused.gguf"
                h_pause = DownloadHandle()
                h_pause.pause()
                with self.assertRaises(DownloadPausedError):
                    dl_ok.download(url, pause_dest, expected_size_bytes=len(payload), handle=h_pause)
                self.assertTrue(pause_dest.with_name("paused.gguf.part").exists())

                h_cancel = DownloadHandle()
                h_cancel.cancel()
                with self.assertRaises(DownloadCancelledError):
                    dl_ok.download(url, pause_dest, expected_size_bytes=len(payload), handle=h_cancel)
                self.assertFalse(pause_dest.with_name("paused.gguf.part").exists())

                # 6. Autorisation explicite sur connexion limitée
                met_dest = base / "metered" / "ok.gguf"
                dl_met.download(url, met_dest, expected_size_bytes=len(payload), expected_sha256=good_sha, allow_metered=True)
                self.assertTrue(met_dest.exists())

                # 7. Usage, déplacement & suppression du dossier modèles
                usage = get_storage_usage(base / "models")
                self.assertEqual(usage["file_count"], 1)
                moved_dir = base / "moved_models"
                move_res = move_models_directory(base / "models", moved_dir)
                self.assertEqual(move_res["moved_files"], 1)
                self.assertTrue((moved_dir / "model.gguf").exists())
                self.assertFalse((base / "models").exists())
                freed = delete_local_models(moved_dir)
                self.assertEqual(freed, len(payload))
                self.assertFalse(moved_dir.exists())
        finally:
            server.shutdown()
            server.server_close()

    def test_p3_local_runtime_lifecycle_bearer_idle_unload_oom(self) -> None:
        import sys
        import tempfile
        import time
        from pathlib import Path

        from tuxthographe.config import ModeConfig
        from tuxthographe.core.error_catalog import TuxCatalogError
        from tuxthographe.core.local_runtime import LocalLlamaRuntime, LocalLLMEngine

        fake_server_code = r'''
import argparse, http.server, json, sys

parser = argparse.ArgumentParser()
parser.add_argument("-m", required=True)
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, required=True)
parser.add_argument("--api-key", required=True)
parser.add_argument("-c", type=int, default=2048)
parser.add_argument("-t", type=int, default=1)
parser.add_argument("-ngl", type=int, default=0)
parser.add_argument("--cache-reuse", type=int, default=0)
parser.add_argument("--no-webui", action="store_true")
parser.add_argument("--spec-type", default="")
parser.add_argument("--fail-ngram", action="store_true")
parser.add_argument("--fail-vulkan", action="store_true")
parser.add_argument("--fail-oom", action="store_true")
args = parser.parse_args()

if args.fail_oom:
    sys.stderr.write("error: out of memory allocating KV cache\n")
    sys.stderr.flush()
    sys.exit(2)
if args.fail_vulkan and args.ngl > 0:
    sys.stderr.write("error: vulkan device error\n")
    sys.stderr.flush()
    sys.exit(3)
if args.fail_ngram and args.spec_type:
    sys.stderr.write("error: unknown argument --spec-type\n")
    sys.stderr.flush()
    sys.exit(1)

expected_auth = f"Bearer {args.api_key}"

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return
    def _auth_ok(self):
        return self.headers.get("Authorization") == expected_auth
    def do_GET(self):
        if self.path == "/health":
            if not self._auth_ok():
                self.send_response(401)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
            return
        self.send_response(404)
        self.end_headers()
    def do_POST(self):
        if not self._auth_ok():
            self.send_response(401)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        has_no_think = (body.get("chat_template_kwargs") or {}).get("enable_thinking") is False
        reply_text = f"LocalOK no_think={has_no_think} spec={args.spec_type or 'none'} host={args.host}"
        chunk = {
            "id": "cmp1",
            "model": "qwen3-1.7b-q4km",
            "choices": [{"delta": {"content": f"<think>hidden</think>{reply_text}"}}],
        }
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

srv = http.server.ThreadingHTTPServer((args.host, args.port), Handler)
srv.serve_forever()
'''

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            srv_script = base / "fake_llama_server.py"
            srv_script.write_text(fake_server_code, encoding="utf-8")
            fake_model = base / "dummy.gguf"
            fake_model.write_bytes(b"GGUF")

            toasts: list[tuple[str, str]] = []
            captured_cmds: list[list[str]] = []

            def _build_cmd(bin_p, model_p, port, token, threads, gpu_layers, use_ngram):
                cmd = [
                    sys.executable, str(bin_p),
                    "-m", str(model_p),
                    "--host", "127.0.0.1",
                    "--port", str(port),
                    "--api-key", token,
                    "-c", "2048",
                    "-t", str(threads),
                    "-ngl", str(gpu_layers),
                    "--cache-reuse", "256",
                    "--no-webui",
                ]
                if use_ngram:
                    cmd.extend(["--spec-type", "ngram-mod"])
                captured_cmds.append(list(cmd))
                return cmd

            rt = LocalLlamaRuntime(
                idle_unload_s=0.6,
                startup_timeout_s=10.0,
                on_status_toast=lambda m, k: toasts.append((m, k)),
                command_builder=_build_cmd,
            )
            eng = LocalLLMEngine(
                runtime=rt,
                server_binary=srv_script,
                model_path=fake_model,
                model_id="qwen3-1.7b-q4km",
                threads=4,
                gpu_layers=0,
                supports_no_think=True,
            )
            try:
                mode_fast = ModeConfig(name="fast", label="Rapide", hotkey="Ctrl+Shift+Space", model="qwen3-1.7b-q4km")
                res = eng.process_text("bonjour\r\nmonde", mode_fast, "sys", timeout_s=15.0)
                self.assertEqual(res.provider, "local_llm")
                self.assertEqual(res.engine_kind, "local_llm")
                self.assertIn("LocalOK no_think=True spec=ngram-mod host=127.0.0.1", res.text)
                self.assertNotIn("<think>", res.text)
                self.assertTrue(any("Démarrage du moteur local" in m for m, _k in toasts))
                self.assertTrue(rt.is_running)
                proc_ref = rt._proc
                self.assertIsNotNone(proc_ref)

                # Vérifie refus sans Bearer token
                import httpx

                with httpx.Client(timeout=2.0) as client:
                    unauth = client.get(f"http://127.0.0.1:{rt.port}/health", headers={"Authorization": "Bearer wrong"})
                    self.assertEqual(unauth.status_code, 401)

                # Vérifie déchargement automatique après inactivité (zéro zombie)
                deadline = time.monotonic() + 8.0
                while time.monotonic() < deadline and rt.is_running:
                    time.sleep(0.1)
                self.assertFalse(rt.is_running)
                poll_deadline = time.monotonic() + 2.0
                while time.monotonic() < poll_deadline and proc_ref.poll() is None:
                    time.sleep(0.05)
                self.assertIsNotNone(proc_ref.poll())
            finally:
                rt.stop()

            # Vérifie repli auto sans `--spec-type ngram-mod`
            rt_fb = LocalLlamaRuntime(
                idle_unload_s=10.0,
                startup_timeout_s=10.0,
                command_builder=lambda b, m, p, tok, th, ng, use_n: _build_cmd(b, m, p, tok, th, ng, use_n) + ["--fail-ngram"],
            )
            try:
                base_url, tok = rt_fb.ensure_started(srv_script, fake_model, threads=2, gpu_layers=0)
                self.assertTrue(base_url.startswith("http://127.0.0.1:"))
                self.assertTrue(tok)
                self.assertTrue(rt_fb.is_running)
            finally:
                rt_fb.stop()

            # Vérifie repli auto Vulkan -> CPU (-ngl 0)
            rt_vk = LocalLlamaRuntime(
                idle_unload_s=10.0,
                startup_timeout_s=10.0,
                command_builder=lambda b, m, p, tok, th, ng, use_n: _build_cmd(b, m, p, tok, th, ng, use_n) + ["--fail-vulkan"],
            )
            try:
                base_url, tok = rt_vk.ensure_started(srv_script, fake_model, threads=2, gpu_layers=99)
                self.assertTrue(base_url.startswith("http://127.0.0.1:"))
                self.assertTrue(tok)
                self.assertTrue(rt_vk.is_running)
                self.assertTrue(rt_vk._used_cpu_fallback)
                vk_proc = rt_vk._proc
                self.assertIsNotNone(vk_proc)
            finally:
                rt_vk.stop()
            self.assertIsNotNone(vk_proc.poll())

            # Vérifie classification TUX-LOC-OOM
            rt_oom = LocalLlamaRuntime(
                idle_unload_s=10.0,
                startup_timeout_s=5.0,
                command_builder=lambda b, m, p, tok, th, ng, use_n: _build_cmd(b, m, p, tok, th, ng, use_n) + ["--fail-oom"],
            )
            try:
                with self.assertRaises(TuxCatalogError) as ctx:
                    rt_oom.ensure_started(srv_script, fake_model, threads=2, gpu_layers=0)
                self.assertEqual(ctx.exception.code, "TUX-LOC-OOM")
            finally:
                rt_oom.stop()

    def test_p3_battery_privacy_routing_manifest_and_portable_config(self) -> None:
        from pathlib import Path
        from unittest.mock import MagicMock

        from tuxthographe.config import AppConfig, export_portable_config, import_portable_config
        from tuxthographe.core.error_catalog import TuxCatalogError
        from tuxthographe.core.local_runtime import load_models_manifest
        from tuxthographe.core.routing import HybridRouter
        from tuxthographe.llm_common import CorrectionResult
        from tuxthographe.llm_factory import LLMEngineRegistry

        # 1. Validation manifeste + flake.nix LF
        manifest = load_models_manifest()
        self.assertEqual(manifest.get("manifest_version"), 1)
        models = manifest.get("models") or []
        self.assertGreaterEqual(len(models), 5)
        for m in models:
            self.assertTrue(str(m["url"]).startswith("https://"))
            self.assertEqual(len(str(m["sha256"])), 64)
            self.assertGreater(int(m["size_bytes"]), 0)
        for tier in ("classique", "equilibre", "puissant"):
            recs = [m for m in models if m["tier"] == tier and m.get("recommended")]
            self.assertEqual(len(recs), 1, f"Exactement 1 modèle recommandé attendu pour {tier}")
        flake_bytes = (Path(__file__).resolve().parent.parent / "flake.nix").read_bytes()
        self.assertNotIn(b"\r\n", flake_bytes)
        self.assertIn(b"models_manifest.json", flake_bytes)

        # 2. Export/import portable préserve `local_models_dir` local
        cfg = AppConfig(
            local_tier_override="puissant",
            local_selected_model_id="qwen3-4b-q4km",
            local_models_dir=r"D:\MesModeles\Tux",
            local_idle_unload_s=600,
            battery_saver_enabled=True,
            battery_saver_os_only=False,
            battery_saver_threshold_pct=25,
            battery_saver_fallback="grammalecte",
            allow_metered_downloads=True,
        )
        exported = export_portable_config(cfg)
        self.assertEqual(exported["local_models_dir"], "")
        fresh = AppConfig(local_models_dir=r"C:\LocalPC\models")
        self.assertTrue(fresh.battery_saver_os_only)
        imported, _ignored = import_portable_config(fresh, exported)
        self.assertEqual(imported.local_models_dir, r"C:\LocalPC\models")
        self.assertEqual(imported.local_tier_override, "puissant")
        self.assertEqual(imported.local_idle_unload_s, 600)
        self.assertFalse(imported.battery_saver_os_only)
        self.assertEqual(imported.battery_saver_threshold_pct, 25)
        self.assertEqual(imported.battery_saver_fallback, "grammalecte")
        self.assertTrue(imported.allow_metered_downloads)

        # 3. Politique batterie + confidentialité inviolable
        cloud_calls = {"n": 0}
        local_llm_calls = {"n": 0}
        gram_calls = {"n": 0}

        class _FakeCloud:
            provider_id = "gemini"

            def set_api_key(self, _k: str) -> None:
                return

            def process_single_attempt(self, text, mode_cfg, sys_p, **kw):
                cloud_calls["n"] += 1
                res = CorrectionResult(text="Cloud OK", model="gemini-test", latency_ms=10, provider="gemini")
                from tuxthographe.core.routing import AttemptMetric

                return (res, AttemptMetric(provider="gemini", model="gemini-test", outcome="success"))

        class _FakeLocalLLM:
            provider_id = "local_llm"
            engine_kind = "local_llm"

            def is_available(self):
                return True

            def process_text(self, text, mode_cfg, sys_p, timeout_s=None):
                local_llm_calls["n"] += 1
                return CorrectionResult(text="Local LLM OK", model="qwen3", latency_ms=20, provider="local_llm", engine_kind="local_llm")

        class _FakeGram:
            provider_id = "grammalecte"
            engine_kind = "classic_no_ai"

            def is_available(self):
                return True

            def process_text(self, text, mode_cfg, sys_p, timeout_s=None):
                gram_calls["n"] += 1
                return CorrectionResult(text="Grammalecte OK", model="grammalecte-fr-2.3", latency_ms=2, provider="grammalecte", engine_kind="classic_no_ai")

        low_cfg = AppConfig(
            active_provider="gemini",
            routing_policy="local_first",
            battery_saver_enabled=True,
            battery_saver_os_only=True,
            battery_saver_threshold_pct=20,
            battery_saver_fallback="cloud",
            privacy_blacklist_enabled=True,
            privacy_blacklist_apps=["keepassxc.exe"],
        )
        low_cfg.set_provider_api_keys("gemini", ["AIzaBatKey1234567890"])
        reg = LLMEngineRegistry(low_cfg, gemini_engine=_FakeCloud())  # type: ignore[arg-type]

        # Q3.2 défaut (battery_saver_os_only=True) : 15 % débranché SANS mode économie OS -> reste sur IA locale
        bat_state = {"present": True, "percent": 15, "plugged": False, "power_saver": False}
        router = HybridRouter(
            registry=reg,
            local_engines={"local_llm": _FakeLocalLLM(), "grammalecte": _FakeGram()},
            battery_probe=lambda: dict(bat_state),
        )
        res_no_os_saver = router.process_text("bonjour", low_cfg.fast_mode, "sys", low_cfg)
        self.assertEqual(res_no_os_saver.provider, "local_llm")
        self.assertEqual(local_llm_calls["n"], 1)
        self.assertEqual(cloud_calls["n"], 0)

        # Mode économie OS activé + local_first + fallback cloud -> bascule Cloud avec note (0 LLM local)
        bat_state["power_saver"] = True
        res_bat_cloud = router.process_text("bonjour", low_cfg.fast_mode, "sys", low_cfg)
        self.assertEqual(res_bat_cloud.provider, "gemini")
        self.assertIn("économie batterie", res_bat_cloud.fallback_note.lower())
        self.assertEqual(local_llm_calls["n"], 1)
        self.assertEqual(cloud_calls["n"], 1)

        # Mode économie OS + LISTE NOIRE -> JAMAIS Cloud ! Privilégie Grammalecte
        res_priv = router.process_text("secret", low_cfg.fast_mode, "sys", low_cfg, exe_name="keepassxc.exe")
        self.assertEqual(res_priv.provider, "grammalecte")
        self.assertEqual(res_priv.engine_kind, "classic_no_ai")
        self.assertEqual(cloud_calls["n"], 1)
        self.assertEqual(gram_calls["n"], 1)

        # Mode économie OS + battery_saver_fallback="grammalecte" -> Grammalecte
        low_cfg.battery_saver_fallback = "grammalecte"
        res_bat_gram = router.process_text("bonjour", low_cfg.fast_mode, "sys", low_cfg)
        self.assertEqual(res_bat_gram.provider, "grammalecte")
        self.assertEqual(cloud_calls["n"], 1)
        self.assertEqual(gram_calls["n"], 2)

        # Mode avancé (battery_saver_os_only=False) + 15 % débranché sans mode économie OS -> déclenche bascule
        bat_state["power_saver"] = False
        low_cfg.battery_saver_os_only = False
        low_cfg.battery_saver_fallback = "cloud"
        res_pct_saver = router.process_text("bonjour", low_cfg.fast_mode, "sys", low_cfg)
        self.assertEqual(res_pct_saver.provider, "gemini")
        self.assertIn("économie batterie", res_pct_saver.fallback_note.lower())
        self.assertEqual(cloud_calls["n"], 2)
        self.assertEqual(local_llm_calls["n"], 1)

        # Texte long >= 200 car. + private_strict + Grammalecte seul -> 0 SURGICAL_FALLBACK, 0 Cloud
        gram_only_router = HybridRouter(
            registry=reg,
            local_engines={"grammalecte": _FakeGram()},
        )
        strict_cfg = AppConfig(routing_policy="private_strict", surgical_patch_enabled=True, surgical_patch_min_chars=200)
        long_text = "Les enfant joue dans le jardin. " * 10
        res_long = gram_only_router.process_text(long_text, strict_cfg.fast_mode, "sys", strict_cfg)
        self.assertEqual(res_long.engine_kind, "classic_no_ai")
        self.assertEqual(cloud_calls["n"], 2)
        self.assertFalse(any(a.get("error_code") == "SURGICAL_FALLBACK" for a in res_long.attempts))

        # Liste noire sans aucun moteur disponible -> TUX-PRIV-BLOCK (0 Cloud)
        empty_router = HybridRouter(registry=reg, local_engines={"grammalecte": MagicMock(is_available=lambda: False)})
        with self.assertRaises(TuxCatalogError) as ctx_blk:
            empty_router.process_text("secret", low_cfg.fast_mode, "sys", low_cfg, exe_name="keepassxc.exe")
        self.assertEqual(ctx_blk.exception.code, "TUX-PRIV-BLOCK")
        self.assertEqual(cloud_calls["n"], 2)

    def test_p3_audit_tar_symlinks_nmcli_fr_downloader_grammalecte_telemetry(self) -> None:
        import hashlib
        import http.server
        import io
        import tarfile
        import tempfile
        import threading
        from pathlib import Path
        from unittest.mock import MagicMock, patch

        from tuxthographe.config import AppConfig, ModeConfig
        from tuxthographe.core.local_runtime import (
            LocalLLMEngine,
            _extract_runtime_archive,
        )
        from tuxthographe.core.model_downloader import (
            ModelDownloadError,
            ModelDownloader,
            delete_local_models,
        )
        from tuxthographe.core.network_probe import parse_nmcli_output
        from tuxthographe.core.routing import HybridRouter
        from tuxthographe.engines.grammalecte_engine import GrammalecteEngine, find_grammalecte_parent
        from tuxthographe.llm_common import CorrectionResult
        from tuxthographe.llm_factory import LLMEngineRegistry
        from tuxthographe.telemetry import TelemetryManager

        # 1. Extraction TAR : symlink relatif valide vs symlink absolu / ../ rejeté
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            good_tar = base / "good.tar.gz"
            with tarfile.open(good_tar, "w:gz") as tf:
                bin_bytes = b"#!/bin/sh\necho ok\n"
                bi = tarfile.TarInfo("bin/llama-server")
                bi.size = len(bin_bytes)
                tf.addfile(bi, io.BytesIO(bin_bytes))

                lib_bytes = b"LIBDATA"
                li = tarfile.TarInfo("bin/libllama.so.0")
                li.size = len(lib_bytes)
                tf.addfile(li, io.BytesIO(lib_bytes))

                si = tarfile.TarInfo("bin/libllama.so")
                si.type = tarfile.SYMTYPE
                si.linkname = "libllama.so.0"
                tf.addfile(si)

            try:
                found_bin = _extract_runtime_archive(good_tar, base / "out_good", "llama-server")
                self.assertTrue(found_bin.exists())
                self.assertTrue((base / "out_good" / "bin" / "libllama.so").is_symlink())
            except OSError as exc:
                if getattr(exc, "winerror", None) != 1314:
                    raise

            for bad_name, bad_link in (("abs_tar", "/etc/passwd"), ("esc_tar", "../../outside")):
                bad_tar = base / f"{bad_name}.tar.gz"
                with tarfile.open(bad_tar, "w:gz") as tf:
                    si = tarfile.TarInfo("bin/evil")
                    si.type = tarfile.SYMTYPE
                    si.linkname = bad_link
                    tf.addfile(si)
                with self.assertRaises(RuntimeError):
                    _extract_runtime_archive(bad_tar, base / f"out_{bad_name}", "llama-server")

        # 2. parse_nmcli_output avec sortie française
        fr_met = parse_nmcli_output(
            "GENERAL.METERED:oui (supposé)\nGENERAL.STATE:100 (connecté)\n",
            "complet",
        )
        self.assertTrue(fr_met.online)
        self.assertTrue(fr_met.metered)
        self.assertEqual(fr_met.cost_type, "variable")
        fr_off = parse_nmcli_output("", "aucun")
        self.assertFalse(fr_off.online)

        # 3. ModelDownloader : Content-Range incohérent + troncature silencieuse + delete "." refusé
        full_data = b"ABCDEFGH" * 1024  # 8192 octets
        mode = {"kind": "bad_range"}

        class _EdgeHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_GET(self):
                if mode["kind"] == "bad_range":
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes 10-8191/{len(full_data)}")
                    self.send_header("Content-Length", str(len(full_data) - 10))
                    self.end_headers()
                    self.wfile.write(full_data[10:])
                    return
                # Troncature silencieuse : annonce 8192 mais envoie 4000
                self.send_response(200)
                self.send_header("Content-Length", str(len(full_data)))
                self.end_headers()
                self.wfile.write(full_data[:4000])
                self.close_connection = True

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _EdgeHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        url = f"http://127.0.0.1:{srv.server_address[1]}/f.bin"
        try:
            with tempfile.TemporaryDirectory() as td:
                base = Path(td)
                dl = ModelDownloader()
                dest_bad = base / "bad_range.bin"
                dest_bad.with_name("bad_range.bin.part").write_bytes(full_data[:100])
                with self.assertRaises(ModelDownloadError):
                    dl.download(url, dest_bad, expected_size_bytes=len(full_data))

                mode["kind"] = "trunc"
                dest_tr = base / "trunc.bin"
                with self.assertRaises(ModelDownloadError):
                    dl.download(
                        url,
                        dest_tr,
                        expected_size_bytes=len(full_data),
                        expected_sha256=hashlib.sha256(full_data).hexdigest(),
                    )
                self.assertTrue(dest_tr.with_name("trunc.bin.part").exists())

                with self.assertRaises(ModelDownloadError):
                    delete_local_models(base, target_relpath=".")
        finally:
            srv.shutdown()
            srv.server_close()

        # 4. Grammalecte : mot protégé dans erreur grammaticale multi-mots + sous-dossier versionné
        class _MultiWordChecker:
            oSpellChecker = None

            def getParagraphErrors(self, s: str, bSpellSugg: bool = True):
                idx = s.find("le Tuxthographe arrive")
                gram = (
                    [{"nStart": idx, "nEnd": idx + len("le Tuxthographe arrive"), "aSuggestions": ["la machine arrive"]}]
                    if idx >= 0
                    else []
                )
                return (gram, [])

        g_eng = GrammalecteEngine(checker=_MultiWordChecker())
        g_res = g_eng.process_text(
            "Demain le Tuxthographe arrive.",
            personal_dictionary=["Tuxthographe"],
        )
        self.assertIn("Tuxthographe", g_res.text)

        with tempfile.TemporaryDirectory() as td:
            sub = Path(td) / "Grammalecte-fr-v2.3.0" / "grammalecte"
            sub.mkdir(parents=True)
            (sub / "__init__.py").write_text("# stub\n", encoding="utf-8")
            self.assertEqual(find_grammalecte_parent(Path(td)), Path(td) / "Grammalecte-fr-v2.3.0")

        # 5. LocalLLMEngine : note CPU fallback + propagation natural_style_cleanup=False
        captured_cleanup: list[bool] = []

        class _FakeRuntime:
            _used_cpu_fallback = True

            def ensure_started(self, *a, **kw):
                return ("http://127.0.0.1:12345/v1", "tok")

            def mark_request_start(self):
                return

            def mark_request_end(self):
                return

            def stop(self):
                return

        def _fake_single_attempt(self_eng, text, mode_cfg, sys_p, **kw):
            captured_cleanup.append(kw.get("natural_style_cleanup", True))
            from tuxthographe.core.routing import AttemptMetric

            return (
                CorrectionResult(text="OK", model="m", latency_ms=5, provider="openai_compatible"),
                AttemptMetric(provider="openai_compatible", model="m", outcome="success"),
            )

        with tempfile.TemporaryDirectory() as td:
            b = Path(td) / "llama-server"
            b.write_bytes(b"bin")
            m = Path(td) / "model.gguf"
            m.write_bytes(b"gguf")
            llm_eng = LocalLLMEngine(runtime=_FakeRuntime(), server_binary=b, model_path=m, model_id="qwen3-test")
            with patch("tuxthographe.engines.openai_compat.OpenAICompatibleEngine.process_single_attempt", _fake_single_attempt):
                out_llm = llm_eng.process_text(
                    "bonjour",
                    ModeConfig(name="fast", label="Rapide", hotkey="Ctrl+Shift+Space", model="qwen3-test"),
                    "sys",
                    natural_style_cleanup=False,
                )
            self.assertEqual(captured_cleanup, [False])
            self.assertIn("Repli CPU", out_llm.fallback_note)
            llm_eng.stop()

        # 6. HybridRouter : batterie avec Grammalecte seul -> pas de fausse note "IA locale mise en pause"
        class _FakeGramOnly:
            provider_id = "grammalecte"
            engine_kind = "classic_no_ai"

            def is_available(self):
                return True

            def process_text(self, text, mode_cfg, sys_p, timeout_s=None, **kw):
                return CorrectionResult(text="G", model="grammalecte-fr-2.3", latency_ms=1, provider="grammalecte", engine_kind="classic_no_ai")

        class _FakeCloudMin:
            provider_id = "gemini"

            def set_api_key(self, _k: str) -> None:
                return

            def process_single_attempt(self, text, mode_cfg, sys_p, **kw):
                from tuxthographe.core.routing import AttemptMetric

                return (
                    CorrectionResult(text="C", model="gem", latency_ms=1, provider="gemini"),
                    AttemptMetric(provider="gemini", model="gem", outcome="success"),
                )

        g_cfg = AppConfig(
            active_provider="gemini",
            routing_policy="local_first",
            battery_saver_enabled=True,
            battery_saver_os_only=True,
            battery_saver_fallback="cloud",
        )
        g_cfg.set_provider_api_keys("gemini", ["AIzaTestBatKey1234567"])
        g_router = HybridRouter(
            registry=LLMEngineRegistry(g_cfg, gemini_engine=_FakeCloudMin()),  # type: ignore[arg-type]
            local_engines={"grammalecte": _FakeGramOnly()},
            battery_probe=lambda: {"present": True, "percent": 15, "plugged": False, "power_saver": True},
        )
        r_g = g_router.process_text("salut", g_cfg.fast_mode, "sys", g_cfg)
        self.assertEqual(r_g.provider, "grammalecte")
        self.assertNotIn("ia locale mise en pause", r_g.fallback_note.lower())

        # 7. Telemetry : réutilise local_ai_manager sans second probe_hardware
        fake_mgr = MagicMock()
        fake_mgr.get_status_snapshot.return_value = {
            "models_dir": "C:/models",
            "storage_used_bytes": 0,
            "storage_used_label": "0 o",
            "grammalecte_installed": False,
            "llama_runtime_installed": True,
            "llama_server_running": True,
            "installed_models": ["qwen3-1.7b-q4km"],
            "active_local_model": "qwen3-1.7b-q4km",
        }
        tm = TelemetryManager(persist=False)
        snap = tm.collect_environment_snapshot(config=g_cfg, local_ai_manager=fake_mgr)
        self.assertTrue(snap["local_ai"]["llama_server_running"])
        fake_mgr.get_status_snapshot.assert_called_once()


class TestPalier4Updater(unittest.TestCase):
    """Tests autonomes Palier 4.1 : SemVer strict, cache ETag 12h, 304, hors-ligne et SHA-256."""

    def test_semver_ordering_and_no_downgrade(self) -> None:
        from tuxthographe.updater import compare_semver, is_newer_version, parse_semver

        self.assertEqual(str(parse_semver("v0.5.0-beta.1+build.42")), "0.5.0-beta.1+build.42")
        self.assertIsNone(parse_semver("not-a-version"))
        self.assertIsNone(parse_semver("0.5.0-01"))  # identifiant numérique avec zéro initial invalide SemVer

        ordered = [
            "0.4.0",
            "0.5.0-alpha.1",
            "0.5.0-beta.1",
            "0.5.0-beta.2",
            "0.5.0-dev",
            "0.5.0-rc.1",
            "0.5.0",
            "0.5.1",
            "1.0.0",
            "9.9.9-test",
        ]
        for i in range(len(ordered) - 1):
            self.assertEqual(compare_semver(ordered[i], ordered[i + 1]), -1, f"{ordered[i]} < {ordered[i+1]}")
            self.assertTrue(is_newer_version(ordered[i + 1], ordered[i]))
            self.assertFalse(is_newer_version(ordered[i], ordered[i + 1]))

        self.assertEqual(compare_semver("0.5.0+abc", "v0.5.0+xyz"), 0)
        self.assertFalse(is_newer_version("0.4.0", "0.5.0"))
        self.assertFalse(is_newer_version("0.5.0", "0.5.0"))

    def test_github_checker_cache_etag_304_ignored_and_silent_errors(self) -> None:
        import tempfile
        import httpx
        from tuxthographe.updater import GitHubUpdateChecker, ignore_update_version
        from tuxthographe.config import AppConfig

        calls: list[dict] = []
        mode = {"kind": "ok_200"}

        release_payload = {
            "tag_name": "v0.6.0",
            "html_url": "https://github.com/AlaarYo/Tuxthographe/releases/tag/v0.6.0",
            "body": "Notes de version",
            "published_at": "2026-12-27T12:00:00Z",
            "assets": [
                {
                    "name": "Tuxthographe-Setup-0.6.0.exe",
                    "browser_download_url": "https://example.test/Tuxthographe-Setup-0.6.0.exe",
                    "size": 100,
                },
                {
                    "name": "Tuxthographe-0.6.0-linux-portable.tar.gz",
                    "browser_download_url": "https://example.test/Tuxthographe-0.6.0-linux-portable.tar.gz",
                    "size": 100,
                },
                {
                    "name": "SHA256SUMS.txt",
                    "browser_download_url": "https://example.test/SHA256SUMS.txt",
                    "size": 90,
                },
            ],
        }

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append({"url": str(request.url), "if_none_match": request.headers.get("if-none-match", "")})
            if mode["kind"] == "ok_200":
                return httpx.Response(200, json=release_payload, headers={"ETag": '"etag-v060"'})
            if mode["kind"] == "not_modified":
                return httpx.Response(304, headers={"ETag": '"etag-v060"'})
            if mode["kind"] == "error_500":
                return httpx.Response(500, json={"message": "boom"})
            raise httpx.ConnectTimeout("timeout")

        transport = httpx.MockTransport(handler)
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "update_cache.json"
            checker = GitHubUpdateChecker(
                cache_path=cache_path,
                interval_hours=12,
                timeout_s=2.0,
                transport=transport,
            )

            # 1. 200 OK -> mise à jour détectée
            r1 = checker.check_for_update(current_version="0.5.0-dev", now_ts=1000.0)
            self.assertEqual(r1.status, "update_available")
            self.assertTrue(r1.update_available)
            self.assertFalse(r1.from_cache)
            self.assertEqual(r1.latest_version, "0.6.0")
            self.assertIsNotNone(r1.asset)
            self.assertEqual(len(calls), 1)

            # 2. Moins de 12 h -> cache utilisé, 0 appel réseau supplémentaire
            r2 = checker.check_for_update(current_version="0.5.0-dev", now_ts=1000.0 + 3600)
            self.assertTrue(r2.from_cache)
            self.assertTrue(r2.update_available)
            self.assertEqual(len(calls), 1)

            # 3. Après 12 h -> If-None-Match envoyé, 304 Not Modified réutilise le cache
            mode["kind"] = "not_modified"
            r3 = checker.check_for_update(current_version="0.5.0-dev", now_ts=1000.0 + 13 * 3600)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[1]["if_none_match"], '"etag-v060"')
            self.assertTrue(r3.from_cache)
            self.assertTrue(r3.update_available)

            # 4. Version ignorée
            cfg = AppConfig()
            ignore_update_version(cfg, "v0.6.0", config_path=Path(tmp) / "cfg.json")
            r4 = checker.check_for_update(
                current_version="0.5.0-dev",
                ignored_version=cfg.ignored_update_version,
                now_ts=1000.0 + 14 * 3600,
            )
            self.assertEqual(r4.status, "ignored")
            self.assertFalse(r4.update_available)

            # 5. Erreur 500 & timeout -> 100 % silencieux (pas d'exception)
            mode["kind"] = "error_500"
            r5 = checker.check_for_update(current_version="0.5.0-dev", force=True, now_ts=99999.0)
            self.assertEqual(r5.status, "silent_error")
            self.assertFalse(r5.update_available)

            mode["kind"] = "timeout"
            r6 = checker.check_for_update(current_version="0.5.0-dev", force=True, now_ts=99999.0)
            self.assertEqual(r6.status, "silent_error")
            self.assertFalse(r6.update_available)

            # 6. Hors-ligne via network_probe -> 0 requête réseau
            prev_calls = len(calls)

            class _OfflineProbe:
                def is_online(self) -> bool:
                    return False

            checker_off = GitHubUpdateChecker(
                cache_path=Path(tmp) / "off_cache.json",
                transport=transport,
                network_probe=_OfflineProbe(),  # type: ignore[arg-type]
            )
            r7 = checker_off.check_for_update(current_version="0.5.0-dev", force=True)
            self.assertEqual(r7.status, "silent_error")
            self.assertEqual(r7.error_detail, "offline")
            self.assertEqual(len(calls), prev_calls)

            # 7. Q4.3 : interval_hours=0 (à chaque ouverture) avec garde anti-rafale min_recheck_seconds=300
            mode["kind"] = "ok_200"
            c_every = GitHubUpdateChecker(
                cache_path=Path(tmp) / "every_cache.json",
                interval_hours=0,
                min_recheck_seconds=300.0,
                transport=transport,
            )
            c0 = len(calls)
            re1 = c_every.check_for_update(current_version="0.5.0-dev", now_ts=1000.0)
            self.assertFalse(re1.from_cache)
            self.assertEqual(len(calls), c0 + 1)
            re2 = c_every.check_for_update(current_version="0.5.0-dev", now_ts=1060.0)
            self.assertTrue(re2.from_cache)
            self.assertEqual(len(calls), c0 + 1)
            mode["kind"] = "not_modified"
            re3 = c_every.check_for_update(current_version="0.5.0-dev", now_ts=1400.0)
            self.assertEqual(len(calls), c0 + 2)
            self.assertEqual(calls[-1]["if_none_match"], '"etag-v060"')
            self.assertTrue(re3.from_cache)

            # 8. Q4.5 : allow_prerelease sélectionne la pré-release SemVer la plus élevée
            pre_list = [
                {"tag_name": "v0.6.0-beta.1", "prerelease": True, "draft": False, "assets": []},
                {"tag_name": "v0.6.0-beta.2", "prerelease": True, "draft": False, "assets": []},
                {"tag_name": "v0.5.0", "prerelease": False, "draft": False, "assets": []},
                {"tag_name": "v9.0.0", "prerelease": False, "draft": True, "assets": []},
            ]
            c_pre = GitHubUpdateChecker(
                cache_path=Path(tmp) / "pre_cache.json",
                interval_hours=0,
                transport=httpx.MockTransport(lambda req: httpx.Response(200, json=pre_list)),
            )
            r_stable = c_pre.check_for_update(current_version="0.5.0-dev", allow_prerelease=False, force=True)
            self.assertEqual(r_stable.latest_version, "0.5.0")
            r_beta = c_pre.check_for_update(current_version="0.5.0-dev", allow_prerelease=True, force=True)
            self.assertEqual(r_beta.latest_version, "0.6.0-beta.2")

    def test_download_verified_update_sha256_and_metered_guard(self) -> None:
        import hashlib
        import tempfile
        import httpx
        from tuxthographe.core.model_downloader import ChecksumMismatchError, MeteredConnectionBlockedError
        from tuxthographe.core.network_probe import NetworkStatus
        from tuxthographe.updater import GitHubUpdateChecker, UpdateAsset, UpdateCheckResult

        payload = b"FAKE_INSTALLER_BYTES_FOR_V060" * 5
        good_sha = hashlib.sha256(payload).hexdigest()
        bad_sha = "0" * 64
        sums_body = {"body": f"{good_sha}  Tuxthographe-Setup-0.6.0.exe\n"}

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("SHA256SUMS.txt"):
                return httpx.Response(200, text=sums_body["body"])
            return httpx.Response(200, content=payload, headers={"Content-Length": str(len(payload))})

        class _MeteredProbe:
            def __init__(self, metered: bool) -> None:
                self._metered = metered

            def get_status(self, force_refresh: bool = False) -> NetworkStatus:
                return NetworkStatus(
                    online=True,
                    metered=self._metered,
                    connection_kind="cellular" if self._metered else "wifi",
                    summary_fr="Connexion 4G détectée" if self._metered else "Wi-Fi",
                )

        res = UpdateCheckResult(
            status="update_available",
            current_version="0.5.0-dev",
            latest_version="0.6.0",
            update_available=True,
            asset=UpdateAsset(
                name="Tuxthographe-Setup-0.6.0.exe",
                download_url="https://example.test/Tuxthographe-Setup-0.6.0.exe",
                size_bytes=len(payload),
            ),
            checksums_url="https://example.test/SHA256SUMS.txt",
        )

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "dl"
            # 1. Bloqué en 4G sans accord
            c_metered = GitHubUpdateChecker(
                cache_path=Path(tmp) / "c1.json",
                transport=httpx.MockTransport(handler),
                network_probe=_MeteredProbe(True),  # type: ignore[arg-type]
            )
            with self.assertRaises(MeteredConnectionBlockedError):
                c_metered.download_verified_update(res, dest, allow_metered=False)

            # 2. Autorisé avec allow_metered=True + SHA-256 valide
            out_file = c_metered.download_verified_update(res, dest, allow_metered=True)
            self.assertTrue(out_file.exists())
            self.assertEqual(out_file.read_bytes(), payload)

            # 3. SHA-256 invalide -> rejeté + .part supprimé
            sums_body["body"] = f"{bad_sha}  Tuxthographe-Setup-0.6.0.exe\n"
            dest2 = Path(tmp) / "dl2"
            c_ok = GitHubUpdateChecker(
                cache_path=Path(tmp) / "c2.json",
                transport=httpx.MockTransport(handler),
                network_probe=_MeteredProbe(False),  # type: ignore[arg-type]
            )
            with self.assertRaises(ChecksumMismatchError):
                c_ok.download_verified_update(res, dest2)
            self.assertFalse((dest2 / "Tuxthographe-Setup-0.6.0.exe").exists())
            self.assertFalse((dest2 / "Tuxthographe-Setup-0.6.0.exe.part").exists())


class TestPalier4CrashGuardAndBugReporter(unittest.TestCase):
    """Tests autonomes Palier 4.2 & 4.3 : CrashGuard v2, sanitisation, cap 128 Ko et client Worker."""

    def test_crash_guard_sanitizes_secrets_paths_and_caps_128kb(self) -> None:
        import json
        import tempfile
        from tuxthographe.config import AppConfig
        from tuxthographe.core.bug_reporter import MAX_REPORT_BYTES, SCHEMA_VERSION
        from tuxthographe.core.crash_guard import BreadcrumbRecorder, CrashGuard

        fake_gemini = "AIzaSyFAKEKEY0123456789abcdefghijk"
        fake_claude = "sk-ant-FAKECLAUDESECRET987654321"
        fake_openai = "sk-FAKEOPENAISECRET0123456789abcd"
        fake_groq = "gsk_FAKEGROQKEY0123456789abcdef"
        fake_bearer = "Bearer eyJhbGciOiJIUzI1NiJ9.supersecret"
        fake_dpapi = "dpapi:AQAAANCMnd8BFdERjHoAwECl+sBAAAA"
        home_str = str(Path.home())

        cfg = AppConfig()
        cfg.set_provider_api_keys("gemini", [fake_gemini])
        crumbs = BreadcrumbRecorder()
        crumbs.record("hotkey_fast", "exe=Discord.exe profile=chat")

        with tempfile.TemporaryDirectory() as tmp:
            crash_path = Path(tmp) / "last_crash.json"
            guard = CrashGuard(
                storage_path=crash_path,
                config_provider=lambda: cfg,
                extra_secrets_provider=lambda: [fake_gemini, fake_claude],
                breadcrumbs=crumbs,
            )

            try:
                msg = (
                    f"Boom at {home_str}\\secret_folder\\file.py "
                    f"gemini={fake_gemini} claude={fake_claude} openai={fake_openai} "
                    f"groq={fake_groq} auth={fake_bearer} enc={fake_dpapi} "
                    f"winpath=C:\\Users\\AliceDupont\\Docs /home/bob/work"
                )
                raise RuntimeError(msg)
            except RuntimeError as exc:
                import sys

                payload = guard.capture_exception(type(exc), exc, sys.exc_info()[2])

            raw_saved = crash_path.read_text(encoding="utf-8")
            for forbidden in (
                fake_gemini,
                fake_claude,
                fake_openai,
                fake_groq,
                "eyJhbGciOiJIUzI1NiJ9",
                fake_dpapi,
                "AliceDupont",
                "/home/bob",
            ):
                self.assertNotIn(forbidden, raw_saved, f"Secret/chemin fuité : {forbidden}")

            loaded = guard.load_pending_crash()
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded["schema_version"], SCHEMA_VERSION)
            self.assertEqual(loaded["type"], "crash")
            self.assertEqual(loaded["severity"], "bloquant")
            self.assertIn("system", loaded)
            self.assertIn("network", loaded)
            self.assertIn("config_snapshot", loaded)
            self.assertIn("incident", loaded)
            self.assertIn("routing", loaded)
            self.assertIn("timings_ms", loaded)
            self.assertTrue(loaded["breadcrumbs"])
            self.assertIn("<USER_HOME>", raw_saved)

            # Vérifie cap strict <= 128 Ko même avec stacktrace/logs géants (300 Ko)
            from tuxthographe.core.bug_reporter import build_v2_report_payload

            huge_payload = build_v2_report_payload(
                report_type="crash",
                summary="Huge crash",
                stacktrace="X" * 200_000,
                log_tail=["L" * 350 for _ in range(50)],
                trace_dict={
                    "original_text": "TEXTE_PRIVE_UTILISATEUR_NE_DOIT_PAS_FUITER",
                    "corrected_text": "TEXTE_CORRIGE_PRIVE",
                    "exe_name": "Discord.exe",
                    "resolved_profile_id": "chat",
                },
            )
            encoded = json.dumps(huge_payload, ensure_ascii=False).encode("utf-8")
            self.assertLessEqual(len(encoded), MAX_REPORT_BYTES)
            self.assertNotIn(b"TEXTE_PRIVE_UTILISATEUR_NE_DOIT_PAS_FUITER", encoded)
            self.assertNotIn(b"TEXTE_CORRIGE_PRIVE", encoded)

            self.assertTrue(guard.clear_pending_crash())
            self.assertIsNone(guard.load_pending_crash())

    def test_bug_report_client_health_send_and_offline_fallbacks(self) -> None:
        import json
        import tempfile
        import httpx
        from tuxthographe.core.bug_reporter import (
            BugReportClient,
            build_v2_report_payload,
            export_v2_report_files,
            format_readable_preview,
        )

        state = {"mode": "ok"}
        received: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET" and request.url.path == "/health":
                return httpx.Response(200, json={"ok": True, "service": "tuxthographe-reports", "schema_version": 2})
            if request.method == "POST" and request.url.path == "/report":
                received.append(json.loads(request.content.decode("utf-8")))
                if state["mode"] == "ok":
                    return httpx.Response(201, json={"ok": True, "issue_number": 42, "report_id": received[-1]["report_id"]})
                if state["mode"] == "err_500":
                    return httpx.Response(500, json={"error": "github_down"})
                raise httpx.ConnectTimeout("timeout")
            return httpx.Response(404)

        client = BugReportClient(
            "https://reports.example.test/report",
            transport=httpx.MockTransport(handler),
        )
        ok_h, h_data = client.check_health()
        self.assertTrue(ok_h)
        self.assertEqual(h_data["schema_version"], 2)

        payload = build_v2_report_payload(
            report_type="bug",
            severity="Gênant",
            area="llm-routing",
            error_code="TUX-API-503",
            summary="Bascule lente sur serveur saturé",
        )
        # Q4.1 : rapport 100 % anonyme (aucun champ contact/prénom)
        self.assertNotIn("reporter_contact", payload)
        preview = format_readable_preview(payload)
        self.assertIn("100 % anonyme", preview)

        # 1. Succès 201
        r_ok = client.send_report(payload)
        self.assertTrue(r_ok.ok)
        self.assertEqual(r_ok.issue_number, 42)
        self.assertFalse(r_ok.offline_fallback)

        # 2. HTTP 500 -> fallback hors-ligne
        state["mode"] = "err_500"
        r_500 = client.send_report(payload)
        self.assertFalse(r_500.ok)
        self.assertTrue(r_500.offline_fallback)
        self.assertIn("```json", r_500.fallback_markdown)

        # 3. Timeout -> fallback hors-ligne
        state["mode"] = "timeout"
        r_to = client.send_report(payload)
        self.assertFalse(r_to.ok)
        self.assertTrue(r_to.offline_fallback)

        # 4. URL non configurée -> fallback hors-ligne immédiat
        r_empty = BugReportClient("").send_report(payload)
        self.assertFalse(r_empty.ok)
        self.assertTrue(r_empty.offline_fallback)

        # 5. Export atomique .md / .json
        with tempfile.TemporaryDirectory() as tmp:
            md_p, json_p = export_v2_report_files(payload, Path(tmp))
            self.assertTrue(md_p.exists())
            self.assertTrue(json_p.exists())
            self.assertEqual(json.loads(json_p.read_text(encoding="utf-8"))["schema_version"], 2)


class TestPalier4QRTransferAndLanSync(unittest.TestCase):
    """Tests autonomes Palier 4.4 : QR AES-256-GCM compact, vecteur Kotlin et LanSync éphémère."""

    def test_qr_crypto_roundtrip_size_tamper_and_image(self) -> None:
        from tuxthographe.config import AppConfig
        from tuxthographe.core.qr_transfer import (
            MAX_QR_BYTES,
            QRAuthError,
            QRFormatError,
            apply_imported_keys,
            decrypt_keys_payload,
            encrypt_keys_payload,
            render_qr_image,
            render_qr_png_bytes,
            validate_pin,
        )

        # 5 clés réalistes (~40-50 car. chacune)
        keys = {
            "active_provider": "gemini",
            "provider_api_key_pools": {
                "gemini": ["AIzaSyTestKeyOne0123456789abcdefghijk", "AIzaSyTestKeyTwo0123456789abcdefghijk"],
                "claude": ["sk-ant-api03-TestKeyThree0123456789abcdef"],
                "openai_compatible": ["sk-TestKeyFour0123456789abcdef0123456789", "gsk_TestKeyFive0123456789abcdef0123"],
            },
            "openai_base_url": "https://api.openai.com/v1",
        }
        pin = validate_pin("482915")
        qr_text = encrypt_keys_payload(keys, pin)
        self.assertTrue(qr_text.startswith("TUX1:"))
        self.assertLess(len(qr_text.encode("utf-8")), MAX_QR_BYTES, f"QR trop gros: {len(qr_text)} octets")

        # Aucun secret en clair dans la chaîne QR
        for raw_list in keys["provider_api_key_pools"].values():
            for secret in raw_list:
                self.assertNotIn(secret, qr_text)

        # Round-trip exact
        decoded = decrypt_keys_payload(qr_text, pin)
        self.assertEqual(decoded["active_provider"], "gemini")
        self.assertEqual(decoded["provider_api_key_pools"], keys["provider_api_key_pools"])

        # Mauvais PIN rejeté
        with self.assertRaises(QRAuthError):
            decrypt_keys_payload(qr_text, "000000")

        # Payload altéré (dernier octet modifié) rejeté par tag GCM
        last = "A" if qr_text[-1] != "A" else "B"
        tampered = qr_text[:-1] + last
        with self.assertRaises(QRAuthError):
            decrypt_keys_payload(tampered, pin)

        # PIN invalide rejeté
        with self.assertRaises(QRFormatError):
            encrypt_keys_payload(keys, "1234")

        # Import sur AppConfig
        dst_cfg = AppConfig()
        dst_cfg, added = apply_imported_keys(dst_cfg, decoded, merge=True)
        self.assertEqual(added, 5)
        self.assertEqual(len(dst_cfg.get_stored_api_keys("gemini")), 2)

        # Rendu QR PNG + Pillow RGB
        img = render_qr_image(qr_text, scale=4, border=2)
        self.assertEqual(img.mode, "RGB")
        self.assertGreater(img.size[0], 80)
        png_bytes = render_qr_png_bytes(qr_text, scale=4, border=2)
        self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_qr_interop_fixture_vector_decrypts_exactly(self) -> None:
        import json
        from tuxthographe.core.qr_transfer import decrypt_keys_payload, encrypt_keys_payload

        vec_path = REPO_ROOT / "tests" / "fixtures" / "qr_crypto_test_vector.json"
        self.assertTrue(vec_path.exists(), "Fixture qr_crypto_test_vector.json manquante")
        vec = json.loads(vec_path.read_text(encoding="utf-8"))

        reproduced = encrypt_keys_payload(
            vec["expected"],
            vec["pin"],
            salt=bytes.fromhex(vec["salt_hex"]),
            nonce=bytes.fromhex(vec["nonce_hex"]),
            iterations=int(vec["iterations"]),
        )
        self.assertEqual(reproduced, vec["qr_string"])

        decoded = decrypt_keys_payload(vec["qr_string"], vec["pin"], iterations=int(vec["iterations"]))
        self.assertEqual(decoded["provider_api_key_pools"], vec["expected"]["provider_api_key_pools"])

    def test_lan_sync_server_auth_single_use_and_ttl(self) -> None:
        import time
        import httpx
        from tuxthographe.config import AppConfig
        from tuxthographe.core.qr_transfer import (
            LanSyncServer,
            QRAuthError,
            QRTransferError,
            apply_imported_bundle,
            fetch_and_decrypt_lan_sync,
        )

        src = AppConfig()
        src.set_provider_api_keys("gemini", ["AIzaSyLanSyncFakeKey0123456789abc"])
        src.personal_dictionary.append("MonMotPerso")

        # 1. Mauvais jeton -> 403, bon jeton -> 200 + usage unique (serveur arrêté)
        with LanSyncServer(src, pin="654321", bind_host="127.0.0.1", advertised_host="127.0.0.1", ttl_s=30.0) as srv:
            bad_url = f"http://127.0.0.1:{srv.port}/sync?token=WRONG_TOKEN"
            with self.assertRaises(QRAuthError):
                fetch_and_decrypt_lan_sync(bad_url, "654321")

            bundle = fetch_and_decrypt_lan_sync(srv.pairing_qr_text, "654321")
            self.assertTrue(srv.consumed)

            dst = AppConfig()
            dst, added = apply_imported_bundle(dst, bundle)
            self.assertEqual(added, 1)
            self.assertIn("MonMotPerso", dst.personal_dictionary)
            self.assertEqual(dst.get_stored_api_keys("gemini"), ["AIzaSyLanSyncFakeKey0123456789abc"])

            # Seconde tentative -> refusée / serveur arrêté
            time.sleep(0.1)
            with self.assertRaises((QRTransferError, httpx.HTTPError, OSError)):
                fetch_and_decrypt_lan_sync(srv.pairing_url, "654321", timeout_s=1.0)

        # 2. Expiration TTL -> 410 Gone
        with LanSyncServer(src, pin="654321", bind_host="127.0.0.1", advertised_host="127.0.0.1", ttl_s=1.0) as srv_ttl:
            time.sleep(1.15)
            with self.assertRaises(QRTransferError) as ctx_err:
                fetch_and_decrypt_lan_sync(srv_ttl.pairing_url, "654321")
            self.assertIn("expiré", str(ctx_err.exception).lower())


class TestPalier4AIHelpAndPackaging(unittest.TestCase):
    """Tests autonomes Palier 4.5 : docs/AIDE_IA.md, prompt sanitisé, deep-links IA et encodages."""

    def test_aide_ia_doc_covers_all_tux_error_codes(self) -> None:
        from tuxthographe.core.error_catalog import ERROR_CATALOG

        doc_path = REPO_ROOT / "docs" / "AIDE_IA.md"
        self.assertTrue(doc_path.exists())
        text = doc_path.read_text(encoding="utf-8")
        self.assertIn("français simple", text.lower())
        self.assertIn("ne demande **jamais**", text.lower())
        for code in ERROR_CATALOG:
            self.assertIn(code, text, f"Code {code} manquant dans docs/AIDE_IA.md")

    def test_ai_help_prompt_privacy_and_launch_actions(self) -> None:
        from tuxthographe.config import AppConfig
        from tuxthographe.core.ai_help import (
            AI_DOC_RAW_URL,
            AI_HELP_ANDROID_MODE,
            AI_HELP_DESKTOP_MODE,
            build_ai_help_context,
            build_ai_help_prompt,
            build_desktop_ai_help_action,
        )

        cfg = AppConfig()
        # Vérifie les défauts affinés Q4.2 / Q4.3 / Q4.5
        self.assertEqual(cfg.update_check_interval_hours, 0)
        self.assertFalse(cfg.include_prerelease_updates)
        self.assertFalse(hasattr(cfg, "ai_help_preferred_assistant"))
        self.assertEqual(AI_HELP_DESKTOP_MODE, "copy_only")
        self.assertEqual(AI_HELP_ANDROID_MODE, "share_sheet")

        fake_key = "AIzaSyPRIVATEKEY0123456789abcdefgh"
        cfg.set_provider_api_keys("gemini", [fake_key])
        cfg.privacy_blacklist_apps = ["keepassxc", "ma-banque-secrete"]
        cfg.personal_dictionary = ["MonNomPropreSecret"]

        ctx = build_ai_help_context(
            cfg,
            current_screen="Moteur & Clés",
            last_error_code="TUX-API-429",
            hardware_snapshot={"ram_total_gb": 16.0, "has_gpu": True, "gpu_vram_gb": 8.0, "recommended_tier": "puissant"},
            network_snapshot={"online": True, "metered": False},
            local_ai_snapshot={"grammalecte_installed": True, "installed_models": []},
        )
        prompt = build_ai_help_prompt(
            ctx,
            user_question=f"Ma clé {fake_key} ne marche plus dans C:\\Users\\AliceSecret\\AppData",
            extra_secrets=[fake_key],
        )

        self.assertIn(AI_DOC_RAW_URL, prompt)
        self.assertIn("TUX-API-429", prompt)
        self.assertIn("français simple", prompt.lower())
        for forbidden in (fake_key, "ma-banque-secrete", "keepassxc", "MonNomPropreSecret", "AliceSecret"):
            self.assertNotIn(forbidden, prompt)

        # Q4.2 : sur PC, copie du prompt seul — aucun site d'IA ouvert
        action = build_desktop_ai_help_action(prompt)
        self.assertEqual(action.clipboard_text, prompt)
        self.assertIn("Coller", action.user_instruction_fr)
        for site in ("chatgpt.com", "gemini.google.com", "claude.ai", "perplexity.ai"):
            self.assertNotIn(site, action.user_instruction_fr.lower())
            self.assertNotIn(site, prompt.lower())

    def test_palier4_file_encodings(self) -> None:
        ps1 = REPO_ROOT / "installers" / "reports" / "deploy_worker.ps1"
        self.assertTrue(ps1.exists())
        self.assertTrue(ps1.read_bytes().startswith(b"\xef\xbb\xbf"), "deploy_worker.ps1 doit avoir un BOM UTF-8")
        self.assertTrue((REPO_ROOT / "docs" / "GUIDE_WORKER_REPORTS.md").exists())
        for nix_rel in ("flake.nix", "shell.nix"):
            raw = (REPO_ROOT / nix_rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{nix_rel} doit rester en LF strict")


class TestPalier5UIAndWizard(unittest.TestCase):
    """Tests autonomes Palier 5 : WCAG badges, helpers, config v0.5 & smoke GUI CustomTkinter."""

    def test_p5_badge_colors_meet_wcag_aa_and_aaa(self) -> None:
        from tuxthographe.theme import ALL_PALETTES, contrast_ratio

        for name, pal in ALL_PALETTES.items():
            target = 7.0 if name == "high_contrast" else 4.5
            for label, fg, bg in [
                ("badge_cloud", pal.badge_cloud_fg, pal.badge_cloud_bg),
                ("badge_local", pal.badge_local_fg, pal.badge_local_bg),
                ("badge_classic", pal.badge_classic_fg, pal.badge_classic_bg),
                ("badge_offline", pal.badge_offline_fg, pal.badge_offline_bg),
            ]:
                with self.subTest(palette=name, pair=label):
                    ratio = contrast_ratio(fg, bg)
                    self.assertGreaterEqual(ratio, target, f"{name} {label}: {ratio:.2f} < {target}")

    def test_p5_ui_helpers_and_engine_badges(self) -> None:
        from types import SimpleNamespace
        from tuxthographe.config import AppConfig
        from tuxthographe.ui import (
            compute_engine_badge,
            detect_provider_from_key,
            format_hotkey_fr,
        )
        from tuxthographe.ui.helpers import mask_api_key

        self.assertEqual(detect_provider_from_key("AIzaSyFakeKey1234567890")[0], "gemini")
        self.assertEqual(detect_provider_from_key("sk-ant-FakeKey1234567890")[0], "claude")
        self.assertEqual(detect_provider_from_key("gsk_FakeKey1234567890")[0], "openai_compatible")
        self.assertEqual(detect_provider_from_key("sk-or-FakeKey1234567890")[0], "openai_compatible")
        self.assertEqual(detect_provider_from_key("sk-FakeKey1234567890")[0], "openai_compatible")
        self.assertIsNone(detect_provider_from_key("abc"))

        self.assertEqual(format_hotkey_fr("Ctrl+Shift+Space"), ["Ctrl", "Maj", "Espace"])
        self.assertEqual(format_hotkey_fr("Ctrl+Alt+Space"), ["Ctrl", "Alt", "Espace"])
        self.assertEqual(mask_api_key("AIzaSy1234567890WXYZ"), "AIza…WXYZ")

        cfg_empty = AppConfig(routing_policy="auto")
        b_offline = compute_engine_badge(cfg_empty)
        self.assertEqual(b_offline.kind, "offline")

        cfg_cloud = AppConfig(routing_policy="auto")
        cfg_cloud.set_provider_api_key("gemini", "AIzaFakeCloud1234567890")
        b_cloud = compute_engine_badge(cfg_cloud)
        self.assertEqual(b_cloud.kind, "cloud")
        self.assertIn("Gemini", b_cloud.label)

        b_paused = compute_engine_badge(cfg_cloud, is_paused=True)
        self.assertEqual(b_paused.symbol, "⏸")

        fake_ctrl_local = SimpleNamespace(
            local_ai=SimpleNamespace(
                local_llm=SimpleNamespace(is_available=lambda: True, model_id="qwen3-1.7b-q4km"),
                grammalecte=SimpleNamespace(is_available=lambda: True),
            )
        )
        cfg_priv = AppConfig(routing_policy="private_strict")
        b_local = compute_engine_badge(cfg_priv, controller=fake_ctrl_local)
        self.assertEqual(b_local.kind, "local")
        self.assertIn("Qwen3", b_local.label)

        fake_ctrl_gram = SimpleNamespace(
            local_ai=SimpleNamespace(
                local_llm=SimpleNamespace(is_available=lambda: False, model_id=""),
                grammalecte=SimpleNamespace(is_available=lambda: True),
            )
        )
        b_classic = compute_engine_badge(cfg_priv, controller=fake_ctrl_gram)
        self.assertEqual(b_classic.kind, "classic")
        self.assertIn("Grammalecte", b_classic.label)

        # Double encodage couleur + symbole : tous les symboles d'état sont distincts
        self.assertEqual(
            len({b_cloud.symbol, b_local.symbol, b_classic.symbol, b_offline.symbol, b_paused.symbol}),
            5,
        )

    def test_p5_config_ui_flags_migration_and_portability(self) -> None:
        from tuxthographe.config import AppConfig, export_portable_config, import_portable_config

        fresh = AppConfig.from_dict({})
        self.assertFalse(fresh.advanced_mode)
        self.assertFalse(fresh.wizard_completed)
        self.assertFalse(fresh.tray_hint_shown)

        migrated_v04 = AppConfig.from_dict({"api_key": "AIzaLegacyV04Key123456"})
        self.assertTrue(migrated_v04.wizard_completed)
        self.assertFalse(migrated_v04.advanced_mode)

        src = AppConfig(advanced_mode=True, wizard_completed=True, tray_hint_shown=True)
        exp = export_portable_config(src)
        self.assertTrue(exp["advanced_mode"])

        dst = AppConfig(advanced_mode=False, wizard_completed=False, tray_hint_shown=False)
        merged, _ignored = import_portable_config(dst, exp)
        self.assertTrue(merged.advanced_mode)
        # États locaux à la machine préservés
        self.assertFalse(merged.wizard_completed)
        self.assertFalse(merged.tray_hint_shown)

    def test_p5_gui_smoke_simple_advanced_wizard_tray_themes_and_modals(self) -> None:
        import os
        import queue
        import tempfile
        from unittest.mock import MagicMock, patch

        from tuxthographe.config import AppConfig, load_config
        from tuxthographe.controller import TuxthographeController
        from tuxthographe.ui import ADVANCED_NAV_ITEMS, SIMPLE_NAV_ITEMS, TuxthographeApp
        from tuxthographe.ui.modals import (
            AIHelpModal,
            CrashReportModal,
            ErrorCatalogModal,
            QRTransferModal,
            UpdateAvailableModal,
        )
        from tuxthographe.updater import UpdateCheckResult

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            with patch.dict(os.environ, {"TUXTHOGRAPHE_CONFIG_PATH": str(cfg_path)}):
                cfg = AppConfig(
                    wizard_completed=False,
                    advanced_mode=False,
                    tray_hint_shown=False,
                    auto_check_updates=False,
                )
                q: "queue.Queue[tuple[str, object]]" = queue.Queue()
                mock_ops = MagicMock()
                mock_ops.IS_PLATFORM_MODULE = False
                mock_ops.GlobalHotkeyManager.return_value.start.return_value = []
                ctrl = TuxthographeController(config=cfg, ui_queue=q, ops_module=mock_ops)
                app = TuxthographeApp(config=cfg, controller=ctrl, ui_queue=q, enable_tray=False)
                try:
                    app.root.withdraw()
                    app.root.update()

                    # Mode Simple : exactement 4 vues visibles
                    self.assertEqual(
                        app.get_visible_nav_ids(),
                        [pid for pid, _, _ in SIMPLE_NAV_ITEMS],
                    )
                    self.assertEqual(len(app.get_visible_nav_ids()), 4)

                    # Parcours des 4 vues simples
                    for pid in app.get_visible_nav_ids():
                        app.show_page(pid)
                        app.root.update()
                        if pid == "history":
                            # Q5.6 : bouton Effacer masqué en Mode Simple
                            self.assertIsNone(app._current_view._clear_btn)

                    # Bascule Mode Avancé : 7 vues visibles
                    app.set_advanced_mode(True)
                    app.root.update()
                    self.assertEqual(
                        app.get_visible_nav_ids(),
                        [pid for pid, _, _ in SIMPLE_NAV_ITEMS + ADVANCED_NAV_ITEMS],
                    )
                    self.assertEqual(len(app.get_visible_nav_ids()), 7)
                    app.show_page("history")
                    app.root.update()
                    # Q5.6 : bouton Effacer visible en Mode Avancé
                    self.assertIsNotNone(app._current_view._clear_btn)
                    for pid in ("modes", "context", "debug"):
                        app.show_page(pid)
                        app.root.update()

                    # Retour Mode Simple
                    app.set_advanced_mode(False)
                    app.root.update()
                    self.assertEqual(len(app.get_visible_nav_ids()), 4)

                    # Tutoriel 4 étapes : En ligne (Gemini & Claude côte à côte, Q5.3) + auto-détection + auto-save
                    app.open_wizard()
                    wiz = app._wizard
                    self.assertIsNotNone(wiz)
                    assert wiz is not None
                    wiz.withdraw()
                    wiz.update()
                    self.assertEqual(wiz.current_step, 1)
                    wiz.go_to_step(2)
                    self.assertIsNotNone(wiz._mistral_card)
                    self.assertIsNotNone(wiz._gemini_card)
                    self.assertIsNotNone(wiz._groq_card)
                    self.assertIsNone(wiz._claude_card)
                    # Déplier la section Services payants pour vérifier Claude
                    wiz._toggle_other_providers()
                    self.assertIsNotNone(wiz._claude_card)
                    wiz._wiz_key_entry.insert(0, "AIzaSmokeTestKey1234567890")
                    wiz._save_and_test_wiz_key()
                    self.assertEqual(app.config.active_provider, "gemini")
                    self.assertTrue(app.config.get_stored_api_key("gemini").startswith("AIzaSmoke"))
                    # Test aussi l'auto-détection d'une clé Groq (gsk_) -> base_url Groq auto-configurée
                    wiz._wiz_key_entry.delete(0, "end")
                    wiz._wiz_key_entry.insert(0, "gsk_SmokeTestGroqKey1234567890")
                    wiz._save_and_test_wiz_key()
                    self.assertEqual(app.config.active_provider, "openai_compatible")
                    self.assertEqual(app.config.openai_base_url, "https://api.groq.com/openai/v1")
                    self.assertTrue(app.config.fast_mode.model.startswith("llama-"))
                    # Test aussi l'auto-détection d'une clé Claude
                    wiz._wiz_key_entry.delete(0, "end")
                    wiz._wiz_key_entry.insert(0, "sk-ant-SmokeTestClaude12345")
                    wiz._save_and_test_wiz_key()
                    self.assertEqual(app.config.active_provider, "claude")
                    self.assertTrue(app.config.get_stored_api_key("claude").startswith("sk-ant-Smoke"))
                    # Test aussi le rendu de la branche Hors-ligne étape 2
                    wiz.chosen_branch = "offline"
                    wiz.go_to_step(2)
                    wiz.update()
                    wiz.chosen_branch = "online"
                    wiz.go_to_step(3)
                    wiz.go_to_step(4)
                    wiz._finish()
                    app.root.update()
                    self.assertTrue(app.config.wizard_completed)
                    self.assertTrue(load_config(cfg_path).wizard_completed)

                    # 1re fermeture vers tray (tray simulé)
                    app._enable_tray = True
                    app.tray.started = True
                    app.hide_to_tray()
                    self.assertTrue(app.config.tray_hint_shown)
                    self.assertTrue(load_config(cfg_path).tray_hint_shown)
                    app._enable_tray = False
                    app.tray.started = False

                    # 4 thèmes WCAG + 4 échelles d'affichage
                    for theme in ("light", "dark", "high_contrast", "system"):
                        app.set_theme_mode(theme)
                        app.root.update()
                    for scale in (0.9, 1.0, 1.15, 1.3):
                        app.set_ui_scale(scale)
                        app.root.update()

                    # 5 modales principales
                    err_m = app.open_error_modal("TUX-PRIV-BLOCK")
                    self.assertIsInstance(err_m, ErrorCatalogModal)
                    self.assertIsNotNone(err_m.install_offline_btn)
                    err_m.destroy()

                    crash_m = app.open_bug_report_modal()
                    self.assertIsInstance(crash_m, CrashReportModal)
                    self.assertFalse(crash_m.has_contact_field)
                    crash_m.destroy()

                    qr_m = app.open_qr_modal()
                    self.assertIsInstance(qr_m, QRTransferModal)
                    self.assertEqual(len(qr_m.pin), 6)
                    qr_m._close()

                    ai_m = app.open_ai_help_modal(current_screen="Accueil")
                    self.assertIsInstance(ai_m, AIHelpModal)
                    self.assertFalse(ai_m.has_external_ai_buttons)
                    self.assertIn("Tuxthographe", ai_m.copied_prompt)
                    ai_m.destroy()

                    upd_m = UpdateAvailableModal(
                        app.root,
                        UpdateCheckResult(
                            status="update_available",
                            current_version="0.5.0-dev",
                            latest_version="0.5.1",
                            update_available=True,
                            release_notes="Corrections mineures.",
                        ),
                        app.config,
                        palette=app.palette,
                        ico_path=app.ico_path,
                    )
                    upd_m.destroy()
                finally:
                    app.quit_app(force=True)


class TestPalier4And5AuditRegressions(unittest.TestCase):
    """Tests de non-régression pour tous les bugs corrigés lors de l'audit Paliers 4 & 5."""

    def test_updater_cache_isolation_and_asset_validation(self) -> None:
        import hashlib
        import tempfile
        import httpx
        from tuxthographe.core.model_downloader import ChecksumMismatchError, ModelDownloadError
        from tuxthographe.core.network_probe import NetworkStatus
        from tuxthographe.updater import GitHubUpdateChecker, UpdateAsset, UpdateCheckResult

        seen_if_none_match: list[str] = []
        seen_paths: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen_paths.append(request.url.path)
            seen_if_none_match.append(request.headers.get("if-none-match", ""))
            if request.url.path.endswith("/releases/latest"):
                return httpx.Response(
                    200,
                    json={"tag_name": "v0.5.1", "assets": []},
                    headers={"ETag": '"etag-stable"'},
                )
            return httpx.Response(
                200,
                json=[{"tag_name": "v0.6.0-beta.1", "prerelease": True, "draft": False, "assets": []}],
                headers={"ETag": '"etag-beta"'},
            )

        with tempfile.TemporaryDirectory() as td:
            cache_file = Path(td) / "update_cache.json"
            checker = GitHubUpdateChecker(
                cache_path=cache_file,
                interval_hours=12,
                transport=httpx.MockTransport(handler),
            )
            r_stable = checker.check_for_update(current_version="0.5.0-dev", allow_prerelease=False)
            self.assertEqual(r_stable.latest_version, "0.5.1")

            # Bascule vers le canal bêta : ne doit ni réutiliser le cache stable ni envoyer son ETag
            r_beta = checker.check_for_update(current_version="0.5.0-dev", allow_prerelease=True)
            self.assertEqual(r_beta.latest_version, "0.6.0-beta.1")
            self.assertFalse(r_beta.from_cache)
            self.assertEqual(seen_if_none_match[1], "")

            # Traversée de chemin refusée
            class _OnlineProbe:
                def get_status(self, force_refresh: bool = False) -> NetworkStatus:
                    return NetworkStatus(online=True, metered=False, connection_kind="wifi")

            checker_online = GitHubUpdateChecker(
                cache_path=cache_file,
                transport=httpx.MockTransport(handler),
                network_probe=_OnlineProbe(),  # type: ignore[arg-type]
            )
            good_sha = hashlib.sha256(b"ok").hexdigest()
            evil_res = UpdateCheckResult(
                status="update_available",
                current_version="0.5.0-dev",
                latest_version="0.5.1",
                update_available=True,
                asset=UpdateAsset(name="../evil.exe", download_url="https://example.test/evil.exe", size_bytes=2, sha256=good_sha),
            )
            with self.assertRaises(ModelDownloadError):
                checker_online.download_verified_update(evil_res, Path(td) / "dl")

            # SHA-256 non hexadécimal de 64 caractères refusé
            bad_hex_res = UpdateCheckResult(
                status="update_available",
                current_version="0.5.0-dev",
                latest_version="0.5.1",
                update_available=True,
                asset=UpdateAsset(name="setup.exe", download_url="https://example.test/setup.exe", size_bytes=2, sha256="z" * 64),
            )
            with self.assertRaises(ChecksumMismatchError):
                checker_online.download_verified_update(bad_hex_res, Path(td) / "dl")

    def test_bug_reporter_escaped_win_path_and_attempts_size_cap(self) -> None:
        import json
        from tuxthographe.core.bug_reporter import (
            MAX_REPORT_BYTES,
            build_v2_report_payload,
            enforce_payload_size_limit,
            sanitize_user_paths,
        )

        self.assertNotIn("AliceDupont", sanitize_user_paths(r"C:\\Users\\AliceDupont\\AppData\\Local"))
        self.assertIn("<USER_HOME>", sanitize_user_paths(r"C:\\Users\\AliceDupont\\AppData\\Local"))

        payload = build_v2_report_payload(report_type="bug", summary="Big attempts")
        payload["routing"]["attempts"] = [{"error": "E" * 10000} for _ in range(20)]
        payload["incident"]["focus_chain"] = [{"class_name": "C" * 5000} for _ in range(20)]
        capped = enforce_payload_size_limit(payload, MAX_REPORT_BYTES)
        self.assertLessEqual(len(json.dumps(capped, ensure_ascii=False).encode("utf-8")), MAX_REPORT_BYTES)

    def test_crash_guard_attach_tk_is_idempotent(self) -> None:
        import tempfile
        from types import SimpleNamespace
        from tuxthographe.core.crash_guard import CrashGuard

        calls = {"count": 0}

        def orig_hook(_t, _v, _tb) -> None:
            calls["count"] += 1

        fake_root = SimpleNamespace(report_callback_exception=orig_hook)
        with tempfile.TemporaryDirectory() as td:
            guard = CrashGuard(storage_path=Path(td) / "last_crash.json")
            guard.attach_tk(fake_root)
            first_hook = fake_root.report_callback_exception
            guard.attach_tk(fake_root)
            self.assertIs(fake_root.report_callback_exception, first_hook)
            fake_root.report_callback_exception(RuntimeError, RuntimeError("boom"), None)
            self.assertEqual(calls["count"], 1)

    def test_lan_sync_ignores_http_proxy_and_locks_after_5_bad_tokens(self) -> None:
        import os
        from unittest.mock import patch
        from tuxthographe.config import AppConfig
        from tuxthographe.core.qr_transfer import (
            LanSyncServer,
            MAX_LAN_INVALID_ATTEMPTS,
            QRAuthError,
            fetch_and_decrypt_lan_sync,
        )

        src = AppConfig()
        src.set_provider_api_keys("gemini", ["AIzaSyProxyBypassFakeKey0123456789"])

        with patch.dict(os.environ, {"HTTP_PROXY": "http://127.0.0.1:1", "HTTPS_PROXY": "http://127.0.0.1:1"}):
            with LanSyncServer(src, pin="123456", bind_host="127.0.0.1", advertised_host="127.0.0.1", ttl_s=15.0) as srv:
                bundle = fetch_and_decrypt_lan_sync(srv.pairing_qr_text, "123456")
                self.assertEqual(bundle["keys"]["provider_api_key_pools"]["gemini"], ["AIzaSyProxyBypassFakeKey0123456789"])

            with LanSyncServer(src, pin="123456", bind_host="127.0.0.1", advertised_host="127.0.0.1", ttl_s=15.0) as srv_lock:
                bad_url = f"http://127.0.0.1:{srv_lock.port}/sync?token=BAD"
                for _ in range(MAX_LAN_INVALID_ATTEMPTS):
                    with self.assertRaises(QRAuthError):
                        fetch_and_decrypt_lan_sync(bad_url, "123456")

    def test_ai_help_accepts_hardware_profile_to_dict(self) -> None:
        from tuxthographe.config import AppConfig
        from tuxthographe.core.ai_help import build_ai_help_context
        from tuxthographe.core.hardware_probe import GpuInfo, HardwareProfile

        hw = HardwareProfile(
            ram_total_mb=16384,
            primary_gpu=GpuInfo(name="RTX Test", vendor="nvidia", vram_mb=8192, backend="vulkan"),
            recommended_tier="puissant",
        )
        ctx = build_ai_help_context(AppConfig(), hardware_snapshot=hw.to_dict())
        self.assertIn("16 Go RAM", ctx.ram_summary)
        self.assertIn("accélération graphique", ctx.gpu_summary)
        self.assertIn("8,0 Go", ctx.gpu_summary)
        self.assertIn("Palier 2", ctx.recommended_tier)

    def test_p5_segmented_button_wcag_and_ui_regressions(self) -> None:
        import os
        import queue
        import tempfile
        from unittest.mock import MagicMock, patch

        from tuxthographe.config import AppConfig
        from tuxthographe.controller import TuxthographeController
        from tuxthographe.theme import ALL_PALETTES, contrast_ratio
        from tuxthographe.ui import TuxthographeApp, segmented_button_colors
        from tuxthographe.ui.modals import CrashReportModal, QRTransferModal
        from tuxthographe.updater import UpdateCheckResult

        # 1. Contrastes WCAG AA/AAA sur tous les états de CTkSegmentedButton
        for name, pal in ALL_PALETTES.items():
            target = 7.0 if name == "high_contrast" else 4.5
            cols = segmented_button_colors(pal)
            for key in ("selected_color", "selected_hover_color", "unselected_color", "unselected_hover_color"):
                with self.subTest(palette=name, state=key):
                    self.assertGreaterEqual(contrast_ratio(cols["text_color"], cols[key]), target)

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            with patch.dict(os.environ, {"TUXTHOGRAPHE_CONFIG_PATH": str(cfg_path)}):
                cfg = AppConfig(wizard_completed=True, auto_check_updates=False)
                q: "queue.Queue[tuple[str, object]]" = queue.Queue()
                mock_ops = MagicMock()
                mock_ops.IS_PLATFORM_MODULE = False
                mock_ops.GlobalHotkeyManager.return_value.start.return_value = []
                ctrl = TuxthographeController(config=cfg, ui_queue=q, ops_module=mock_ops)
                app = TuxthographeApp(config=cfg, controller=ctrl, ui_queue=q, enable_tray=False)
                try:
                    app.root.withdraw()
                    app.root.update()

                    # 2. toggle_pause met bien à jour controller.is_paused et l'état UI
                    self.assertFalse(ctrl.is_paused)
                    app.toggle_pause()
                    self.assertTrue(ctrl.is_paused)
                    self.assertTrue(ctrl.paused)
                    self.assertEqual(app._current_view._pause_btn.cget("text"), "Reprendre")
                    app.toggle_pause()
                    self.assertFalse(ctrl.is_paused)
                    self.assertEqual(app._current_view._pause_btn.cget("text"), "Mettre en pause")

                    # 3. _start_silent_update_check & check_updates_manual sans TypeError
                    fake_res = UpdateCheckResult(
                        status="up_to_date",
                        current_version="0.5.0-dev",
                        latest_version="0.5.0-dev",
                        update_available=False,
                    )
                    with patch("tuxthographe.ui.app.GitHubUpdateChecker") as mock_cls:
                        mock_cls.return_value.check_for_update.return_value = fake_res
                        app._start_silent_update_check()
                        app.check_updates_manual()
                        # Attends brièvement les threads daemon
                        import time
                        deadline = time.monotonic() + 2.0
                        while time.monotonic() < deadline and mock_cls.return_value.check_for_update.call_count < 2:
                            time.sleep(0.02)
                        self.assertGreaterEqual(mock_cls.return_value.check_for_update.call_count, 2)
                        for call in mock_cls.call_args_list:
                            self.assertNotIn("include_prereleases", call.kwargs)
                        for call in mock_cls.return_value.check_for_update.call_args_list:
                            self.assertNotIn("min_interval_hours", call.kwargs)
                            self.assertIn("allow_prerelease", call.kwargs)

                    # 4. CrashReportModal place la description dans payload["summary"] et sanitise les secrets
                    fake_key = "AIzaSyModalSecretKey0123456789abcd"
                    cfg.set_provider_api_key("gemini", fake_key)
                    modal = CrashReportModal(app.root, cfg, is_crash=False, palette=app.palette)
                    try:
                        modal._desc_entry.insert("1.0", f"Bug avec {fake_key} dans C:\\Users\\Bob\\file.py")
                        cur = modal._current_payload()
                        self.assertIn("Bug avec", cur["summary"])
                        self.assertNotIn(fake_key, cur["summary"])
                        self.assertNotIn("Bob", cur["summary"])
                    finally:
                        modal.destroy()

                    # 5. QRTransferModal._has_any_key ignore les clés env-only
                    env_only_cfg = AppConfig()
                    with patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaSyEnvOnlyKey1234567890abcd"}):
                        qr = QRTransferModal(app.root, env_only_cfg, palette=app.palette)
                        try:
                            self.assertFalse(qr._has_any_key())
                        finally:
                            qr._close()

                    # 6. _handle_ui_event("export_report", None) exporte proprement
                    fake_md = Path(td) / "report.md"
                    fake_json = Path(td) / "report.json"
                    with (
                        patch.object(ctrl, "export_debug_reports", return_value=(fake_md, fake_json)) as mock_exp,
                        patch("tuxthographe.ui.app.safe_open_path") as mock_open,
                    ):
                        app._handle_ui_event("export_report", None)
                        mock_exp.assert_called_once()
                        mock_open.assert_called_once_with(fake_md.parent)
                finally:
                    app.quit_app(force=True)


class TestPalier8UXPolishAndAccessibility(unittest.TestCase):
    """Tests autonomes Palier 8 : zéro jargon, tutoiement cohérent (zéro vouvoiement), WCAG AA/AAA, clavier/focus & 4 parcours proches."""

    _TRIAL_SENTENCE_Q82 = (
        "Chacque faute d ortographe en francais et un marqeur social inportant "
        "entre les diferente classe social. Corigé ses faute floute ces différances."
    )

    _FORBIDDEN_JARGON = (
        "DPAPI",
        "manifest.json",
        "owner/repo",
        "Diff",
        "tok",
        "timeout",
        "stdout",
        "UIA",
        "SSE",
        "TTFT",
        "mmap",
        "snippet",
        "payload",
        "regex",
    )
    _FORBIDDEN_VOUVOIEMENT_PATTERN = (
        r"(?i)\b(?:"
        r"vous|votre|vos|veuillez|vérifiez|choisissez|ajoutez|sélectionnez|"
        r"touchez|cliquez|appuyez|collez|essayez|réessayez|installez|activez|"
        r"fermez|patientez|rechargez|utilisez|passez|ajustez|surlignez|copiez|"
        r"remettez|relancez|gardez|scannez|saisissez|ouvrez|revenez|modifiez|"
        r"testez|connectez|basculez|pouvez|pourrez|souhaitez|préférez|"
        r"(?<!toutes\s)faites|corrigez|reformulez|autorisez|visez|pressez|changez"
        r")\b"
    )

    @staticmethod
    def _collect_widget_texts(root_widget) -> list[str]:
        import customtkinter as ctk

        texts: list[str] = []
        stack = [root_widget]
        while stack:
            w = stack.pop()
            for attr in ("text", "placeholder_text"):
                try:
                    val = w.cget(attr)
                    if isinstance(val, str) and val.strip():
                        texts.append(val.strip())
                except Exception:
                    pass
            if isinstance(w, (ctk.CTkSegmentedButton, ctk.CTkOptionMenu)):
                try:
                    vals = w.cget("values")
                    if isinstance(vals, (list, tuple)):
                        for item in vals:
                            if isinstance(item, str) and item.strip():
                                texts.append(item.strip())
                except Exception:
                    pass
            try:
                stack.extend(w.winfo_children())
            except Exception:
                pass
        return texts

    def _assert_clean_copy(self, texts: list[str], context_label: str) -> None:
        import re

        for txt in texts:
            if isinstance(txt, str) and re.fullmatch(r"TUX-[A-Z0-9-]+", txt.strip()):
                continue
            for term in self._FORBIDDEN_JARGON:
                self.assertIsNone(
                    re.search(rf"(?<!\w){re.escape(term)}(?!\w)", txt, re.IGNORECASE),
                    f"[{context_label}] Jargon interdit '{term}' trouvé dans : {txt!r}",
                )
            m_vouv = re.search(self._FORBIDDEN_VOUVOIEMENT_PATTERN, txt)
            self.assertIsNone(
                m_vouv,
                f"[{context_label}] Vouvoiement '{m_vouv.group(0) if m_vouv else ''}' trouvé dans : {txt!r}",
            )

    def test_p8_zero_jargon_in_simple_mode_desktop(self) -> None:
        import os
        import queue
        import tempfile
        from unittest.mock import MagicMock, patch

        from tuxthographe.config import AppConfig
        from tuxthographe.controller import TuxthographeController
        from tuxthographe.core.ai_help import build_desktop_ai_help_action
        from tuxthographe.core.error_catalog import ERROR_CATALOG
        from tuxthographe.core.natural_style import STYLE_UI_COPY
        from tuxthographe.ui import TuxthographeApp
        from tuxthographe.ui.modals import (
            AIHelpModal,
            CrashReportModal,
            ErrorCatalogModal,
            MeteredDownloadConfirmModal,
            QRTransferModal,
            UpdateAvailableModal,
        )
        from tuxthographe.updater import UpdateCheckResult

        # 1. Catalogue d'erreurs & textes pédagogiques (+ action Aide IA)
        catalog_texts: list[str] = [build_desktop_ai_help_action("test").user_instruction_fr]
        for desc in ERROR_CATALOG.values():
            catalog_texts.extend([desc.title, desc.message, *desc.actions])
        self._assert_clean_copy(catalog_texts, "ERROR_CATALOG")

        style_texts: list[str] = []
        for section in STYLE_UI_COPY.values():
            style_texts.extend(section.values())
        self._assert_clean_copy(style_texts, "STYLE_UI_COPY")

        # 2. Toutes les vues simples + tutoriel complet + 6 modales
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            with patch.dict(os.environ, {"TUXTHOGRAPHE_CONFIG_PATH": str(cfg_path)}):
                cfg = AppConfig(wizard_completed=True, advanced_mode=False, auto_check_updates=False)
                q: "queue.Queue[tuple[str, object]]" = queue.Queue()
                mock_ops = MagicMock()
                mock_ops.IS_PLATFORM_MODULE = False
                mock_ops.GlobalHotkeyManager.return_value.start.return_value = []
                ctrl = TuxthographeController(config=cfg, ui_queue=q, ops_module=mock_ops)
                app = TuxthographeApp(config=cfg, controller=ctrl, ui_queue=q, enable_tray=False)
                try:
                    app.root.withdraw()
                    app.root.update()

                    for pid in app.get_visible_nav_ids():
                        app.show_page(pid)
                        app.root.update()
                        self._assert_clean_copy(
                            self._collect_widget_texts(app._current_view),
                            f"View:{pid}",
                        )
                        if pid == "home":
                            self.assertEqual(
                                app._current_view._sandbox_input.get("1.0", "end-1c").strip(),
                                self._TRIAL_SENTENCE_Q82,
                            )
                    self._assert_clean_copy(
                        self._collect_widget_texts(app._sidebar),
                        "Sidebar",
                    )

                    # Tutoriel complet (online + offline)
                    app.open_wizard()
                    wiz = app._wizard
                    assert wiz is not None
                    wiz.withdraw()
                    for branch in ("online", "offline"):
                        wiz.chosen_branch = branch
                        for step in (1, 2, 3, 4):
                            wiz.go_to_step(step)
                            wiz.update()
                            self._assert_clean_copy(
                                self._collect_widget_texts(wiz),
                                f"Wizard:{branch}:step{step}",
                            )
                            if step == 4:
                                self.assertEqual(
                                    wiz._trial_box.get("1.0", "end-1c").strip(),
                                    self._TRIAL_SENTENCE_Q82,
                                )
                    wiz._skip_for_now()

                    # 6 modales
                    for code in ERROR_CATALOG:
                        m = ErrorCatalogModal(app.root, code, palette=app.palette, ico_path=app.ico_path)
                        self._assert_clean_copy(self._collect_widget_texts(m), f"ErrorModal:{code}")
                        m.destroy()

                    m_ai = AIHelpModal(app.root, cfg, palette=app.palette, ico_path=app.ico_path)
                    self._assert_clean_copy(self._collect_widget_texts(m_ai), "AIHelpModal")
                    m_ai.destroy()

                    m_qr = QRTransferModal(app.root, cfg, palette=app.palette, ico_path=app.ico_path)
                    self._assert_clean_copy(self._collect_widget_texts(m_qr), "QRTransferModal")
                    m_qr._close()

                    m_cr = CrashReportModal(app.root, cfg, is_crash=False, palette=app.palette, ico_path=app.ico_path)
                    self._assert_clean_copy(self._collect_widget_texts(m_cr), "CrashReportModal")
                    m_cr.destroy()

                    m_upd = UpdateAvailableModal(
                        app.root,
                        UpdateCheckResult(
                            status="update_available",
                            current_version="0.5.0-dev",
                            latest_version="0.5.1",
                            update_available=True,
                            release_notes="Corrections mineures.",
                        ),
                        cfg,
                        palette=app.palette,
                        ico_path=app.ico_path,
                    )
                    self._assert_clean_copy(self._collect_widget_texts(m_upd), "UpdateAvailableModal")
                    m_upd.destroy()

                    m_met = MeteredDownloadConfirmModal(
                        app.root,
                        item_label="Grammalecte",
                        size_label="6,4 Mo",
                        palette=app.palette,
                        ico_path=app.ico_path,
                    )
                    self._assert_clean_copy(self._collect_widget_texts(m_met), "MeteredDownloadConfirmModal")
                    m_met.destroy()
                finally:
                    app.quit_app(force=True)

    def test_p8_wcag_keyboard_focus_rings_and_double_encoding_desktop(self) -> None:
        import os
        import queue
        import tempfile
        from unittest.mock import MagicMock, patch

        import customtkinter as ctk

        from tuxthographe.config import AppConfig
        from tuxthographe.controller import TuxthographeController
        from tuxthographe.theme import ALL_PALETTES, contrast_ratio
        from tuxthographe.toast import StatusToast
        from tuxthographe.ui import (
            TuxthographeApp,
            checkbox_colors,
            option_menu_colors,
            segmented_button_colors,
            switch_colors,
        )
        from tuxthographe.ui.helpers import badge_colors_for_kind
        from tuxthographe.updater import UpdateCheckResult

        # 1. Contrastes WCAG AA (4.5:1) / AAA Contraste élevé (7.0:1)
        for name, pal in ALL_PALETTES.items():
            target = 7.0 if name == "high_contrast" else 4.5
            opt = option_menu_colors(pal)
            chk = checkbox_colors(pal)
            sw = switch_colors(pal)
            seg = segmented_button_colors(pal)
            pairs = [
                ("option_menu_main", opt["text_color"], opt["fg_color"]),
                ("option_menu_dropdown", opt["dropdown_text_color"], opt["dropdown_fg_color"]),
                ("checkbox_label", chk["text_color"], pal.surface),
                ("checkbox_mark", chk["checkmark_color"], chk["fg_color"]),
                ("switch_label", sw["text_color"], pal.surface),
                ("seg_selected", seg["text_color"], seg["selected_color"]),
                ("seg_unselected", seg["text_color"], seg["unselected_color"]),
            ]
            for kind in ("cloud", "local", "classic", "offline"):
                bg, fg = badge_colors_for_kind(kind, pal)
                pairs.append((f"badge_{kind}", fg, bg))
            for tkind, (_acc, tbg, _tbd, tfg) in pal.toast_styles.items():
                pairs.append((f"toast_{tkind}", tfg, tbg))
            for label, fg, bg in pairs:
                with self.subTest(palette=name, pair=label):
                    ratio = contrast_ratio(fg, bg)
                    self.assertGreaterEqual(ratio, target, f"{name} {label}: {ratio:.2f} < {target}")

        # Double encodage symboles distincts sur toasts
        self.assertEqual(len(set(StatusToast.SYMBOLS.values())), len(StatusToast.SYMBOLS))

        # 2. Navigation clavier (Ctrl+1..4, Ctrl+5..7 bloqués en Simple, F1, Échap) + focus rings
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            with patch.dict(os.environ, {"TUXTHOGRAPHE_CONFIG_PATH": str(cfg_path)}):
                cfg = AppConfig(wizard_completed=True, advanced_mode=False, auto_check_updates=False)
                q: "queue.Queue[tuple[str, object]]" = queue.Queue()
                mock_ops = MagicMock()
                mock_ops.IS_PLATFORM_MODULE = False
                mock_ops.GlobalHotkeyManager.return_value.start.return_value = []
                ctrl = TuxthographeController(config=cfg, ui_queue=q, ops_module=mock_ops)
                app = TuxthographeApp(config=cfg, controller=ctrl, ui_queue=q, enable_tray=False)
                try:
                    app.root.withdraw()
                    app.root.update()

                    # Focus rings posés dans la barre latérale et la vue active
                    def _count_bound(root_w) -> int:
                        cnt = 0
                        stack = [root_w]
                        while stack:
                            w = stack.pop()
                            if isinstance(
                                w,
                                (ctk.CTkButton, ctk.CTkEntry, ctk.CTkTextbox, ctk.CTkCheckBox, ctk.CTkSwitch, ctk.CTkOptionMenu),
                            ) and getattr(w, "_tux_focus_ring_bound", False):
                                cnt += 1
                            try:
                                stack.extend(w.winfo_children())
                            except Exception:
                                pass
                        return cnt

                    self.assertGreaterEqual(_count_bound(app._sidebar), 4)
                    self.assertGreaterEqual(_count_bound(app._current_view), 4)

                    # Ctrl+2..4 fonctionnent en Mode Simple ; Ctrl+5 ignoré
                    app.show_page("engines")
                    self.assertEqual(app._active_page, "engines")
                    app.show_page("modes")
                    self.assertEqual(app._active_page, "home")

                    # Échap vide la recherche Historique puis retourne à l'Accueil
                    app.show_page("history")
                    app._current_view._search_entry.insert(0, "bonjour")
                    app._on_root_escape()
                    self.assertEqual(app._current_view._search_entry.get(), "")
                    self.assertEqual(app._active_page, "history")
                    app._on_root_escape()
                    self.assertEqual(app._active_page, "home")

                    # Bannière MAJ avec symbole ↑
                    app._available_update = UpdateCheckResult(
                        status="update_available",
                        current_version="0.5.0-dev",
                        latest_version="0.5.1",
                        update_available=True,
                    )
                    app._current_view.refresh_banners()
                    banner_texts = self._collect_widget_texts(app._current_view._banner_container)
                    self.assertTrue(any("↑" in t for t in banner_texts))

                    # 4 échelles d'affichage
                    for scale in (0.9, 1.0, 1.15, 1.3):
                        app.set_ui_scale(scale)
                        app.root.update()
                        self.assertGreaterEqual(_count_bound(app._current_view), 4)
                finally:
                    app.quit_app(force=True)

    def test_p8_e2e_relative_journeys_and_full_wizard(self) -> None:
        import os
        import queue
        import tempfile
        from unittest.mock import MagicMock, patch

        from tuxthographe.config import AppConfig, load_config
        from tuxthographe.controller import TuxthographeController
        from tuxthographe.core.hardware_probe import HardwareProfile
        from tuxthographe.core.qr_transfer import decrypt_keys_payload, encrypt_keys_payload
        from tuxthographe.llm_common import CorrectionResult
        from tuxthographe.ui import TuxthographeApp
        from tuxthographe.ui.views.local_ai import LocalAIPanel

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            with patch.dict(os.environ, {"TUXTHOGRAPHE_CONFIG_PATH": str(cfg_path)}):
                # Parcours 1 : « Ma mère sur Windows 11 avec clé Gemini »
                cfg = AppConfig(
                    wizard_completed=False,
                    advanced_mode=False,
                    tray_hint_shown=False,
                    auto_check_updates=False,
                )
                q: "queue.Queue[tuple[str, object]]" = queue.Queue()
                mock_ops = MagicMock()
                mock_ops.IS_PLATFORM_MODULE = False
                mock_ops.GlobalHotkeyManager.return_value.start.return_value = []
                ctrl = TuxthographeController(config=cfg, ui_queue=q, ops_module=mock_ops)
                app = TuxthographeApp(config=cfg, controller=ctrl, ui_queue=q, enable_tray=False)
                try:
                    app.root.withdraw()
                    app.open_wizard()
                    wiz = app._wizard
                    assert wiz is not None
                    wiz.withdraw()
                    # Étape 2 En ligne : collage clé Gemini auto-détectée & persistée
                    wiz.go_to_step(2)
                    wiz._wiz_key_entry.insert(0, "AIzaSyMomWindows11FakeKey012345")
                    wiz._save_and_test_wiz_key()
                    self.assertEqual(app.config.active_provider, "gemini")
                    self.assertTrue(load_config(cfg_path).get_stored_api_key("gemini").startswith("AIzaSyMom"))
                    # Étape 3 : touches visuelles FR
                    wiz.go_to_step(3)
                    step3_txt = " ".join(self._collect_widget_texts(wiz))
                    for key_lbl in ("Ctrl", "Maj", "Espace"):
                        self.assertIn(key_lbl, step3_txt)
                    # Étape 4 : bouton Aide IA présent + essai mocké OK
                    wiz.go_to_step(4)
                    self.assertTrue(bool(wiz._help_btn.winfo_manager()))
                    with patch.object(
                        ctrl,
                        "run_sandbox_test",
                        return_value=CorrectionResult(
                            text="Salut, on se retrouve demain vers 10h pour le café ?",
                            model="gemini-test",
                            latency_ms=120,
                        ),
                    ):
                        wiz._run_trial("fast")
                        wiz.update()
                    wiz._finish()
                    self.assertTrue(app.config.wizard_completed)
                    self.assertEqual(len(app.get_visible_nav_ids()), 4)
                    self.assertIn("Gemini", app._sidebar_badge_lbl.cget("text"))

                    # 1re fermeture vers tray
                    app._enable_tray = True
                    app.tray.started = True
                    app.hide_to_tray()
                    self.assertTrue(app.config.tray_hint_shown)
                    app._enable_tray = False
                    app.tray.started = False

                    # Parcours 3 : QR PC -> Android (compact < 600 o, PIN 6 chiffres)
                    qr_modal = app.open_qr_modal()
                    try:
                        pin = qr_modal.pin
                        self.assertEqual(len(pin), 6)
                        qr_str = encrypt_keys_payload(app.config, pin)
                        self.assertLess(len(qr_str), 600)
                        dec = decrypt_keys_payload(qr_str, pin)
                        self.assertIn("gemini", dec["provider_api_key_pools"])
                    finally:
                        qr_modal._close()

                    # Parcours 4 : Erreur TUX-PRIV-BLOCK -> Aide (mon IA) -> Bug Report anonyme
                    err_m = app.open_error_modal("TUX-PRIV-BLOCK")
                    self.assertIsNotNone(err_m.install_offline_btn)
                    err_m.destroy()

                    ai_m = app.open_ai_help_modal(current_screen="Accueil", last_error_code="TUX-PRIV-BLOCK")
                    self.assertFalse(ai_m.has_external_ai_buttons)
                    self.assertNotIn("AIzaSyMom", ai_m.copied_prompt)
                    self.assertIn("TUX-PRIV-BLOCK", ai_m.copied_prompt)
                    ai_m.destroy()

                    bug_m = app.open_bug_report_modal()
                    self.assertFalse(bug_m.has_contact_field)
                    bug_m._desc_entry.insert("1.0", "Souci avec AIzaSyMomWindows11FakeKey012345")
                    pl = bug_m._current_payload()
                    self.assertNotIn("AIzaSyMom", pl["summary"])
                    bug_m.destroy()

                    # Parcours 2 : « Vieux PC 4 Go hors-ligne (Grammalecte) »
                    low_ram_hw = HardwareProfile(
                        ram_total_mb=4096,
                        ram_available_mb=1800,
                        cpu_physical_cores=2,
                        has_avx2=True,
                        recommended_tier="classique",
                        effective_tier="classique",
                    )
                    app.config.advanced_mode = False
                    app.config.routing_policy = "private_strict"
                    with (
                        patch("tuxthographe.ui.wizard.probe_hardware", return_value=low_ram_hw),
                        patch("tuxthographe.ui.views.local_ai.probe_hardware", return_value=low_ram_hw),
                    ):
                        app.open_wizard()
                        wiz2 = app._wizard
                        assert wiz2 is not None
                        wiz2.withdraw()
                        wiz2.chosen_branch = "offline"
                        wiz2.go_to_step(2)
                        wiz2_txt = " ".join(self._collect_widget_texts(wiz2))
                        self.assertIn("Grammalecte", wiz2_txt)
                        self.assertNotIn("Qwen3 1.7B", wiz2_txt)
                        self.assertNotIn("Qwen3 4B", wiz2_txt)
                        wiz2._skip_for_now()

                        panel_simple = LocalAIPanel(app.root, app, app.palette)
                        simple_txt = " ".join(self._collect_widget_texts(panel_simple))
                        self.assertIn("Grammalecte", simple_txt)
                        self.assertNotIn("Qwen3 1.7B", simple_txt)
                        self.assertNotIn("Qwen3 4B", simple_txt)
                        panel_simple.destroy()

                        # En Mode Avancé, les modèles IA locaux réapparaissent (override manuel)
                        app.config.advanced_mode = True
                        panel_adv = LocalAIPanel(app.root, app, app.palette)
                        adv_txt = " ".join(self._collect_widget_texts(panel_adv))
                        self.assertIn("Grammalecte", adv_txt)
                        self.assertIn("Qwen3", adv_txt)
                        panel_adv.destroy()
                finally:
                    app.quit_app(force=True)


class TestPalier9PackagingAndRelease(unittest.TestCase):
    """Tests d'intégrité packaging multi-OS, binaire gelé, doc proches et audits v0.5.0."""

    def test_p9_versions_aligned_to_0_5_0(self) -> None:
        from tuxthographe import __version__

        self.assertEqual(__version__, "0.5.0")
        import re

        android_ver = (REPO_ROOT / "android" / "version.properties").read_text(encoding="utf-8")
        m_code = re.search(r"^VERSION_CODE=(\d+)\s*$", android_ver, flags=re.MULTILINE)
        self.assertIsNotNone(m_code, f"VERSION_CODE introuvable dans {android_ver!r}")
        assert m_code is not None
        self.assertGreaterEqual(int(m_code.group(1)), 15)
        self.assertIn("VERSION_NAME=0.5.0", android_ver)

        flake_txt = (REPO_ROOT / "flake.nix").read_text(encoding="utf-8")
        self.assertIn('version = "0.5.0";', flake_txt)
        for rel in ("README.md", "CHANGELOG.md", "AGENTS.md", "docs/GUIDE_PROCHES.md", "docs/AIDE_IA.md"):
            txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("0.5.0", txt, f"{rel} ne mentionne pas 0.5.0")

    def test_p9_frozen_resource_resolution_and_startup_command(self) -> None:
        import sys
        import tempfile
        from unittest.mock import patch
        from tuxthographe import config as cfg_mod
        from tuxthographe import updater as upd_mod

        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "_internal"
            (bundle / "assets").mkdir(parents=True)
            manifest = bundle / "models_manifest.json"
            manifest.write_text('{"manifest_version": 1}', encoding="utf-8")
            ico = bundle / "assets" / "tux_professor.ico"
            ico.write_bytes(b"ICO")
            fake_exe = Path(tmp) / "Tuxthographe.exe"
            fake_exe.write_bytes(b"EXE")

            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "_MEIPASS", str(bundle), create=True),
                patch.object(sys, "executable", str(fake_exe)),
            ):
                self.assertEqual(cfg_mod.get_bundle_root(), bundle)
                self.assertEqual(cfg_mod.resolve_resource_path("models_manifest.json"), manifest)
                self.assertEqual(cfg_mod.resolve_resource_path("assets/tux_professor.ico"), ico)
                cmd = cfg_mod._build_startup_command()
                self.assertIn("Tuxthographe.exe", cmd)
                self.assertIn("--minimized", cmd)
                self.assertNotIn("main.py", cmd)

                status = upd_mod.get_install_status(metadata_path=Path(tmp) / "absent_source.json")
                self.assertTrue(status["frozen"])
                self.assertTrue(status["is_installed"])

    def test_p9_download_and_launch_github_update_sha_and_metered(self) -> None:
        import hashlib
        import os
        import tempfile
        from unittest.mock import patch
        import httpx
        from tuxthographe.updater import UpdateAsset, UpdateCheckResult, download_and_launch_github_update

        payload = b"MZ-fake-tux-setup-binary"
        good_sha = hashlib.sha256(payload).hexdigest()
        bad_sha = "0" * 64

        def _handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                content=payload,
                headers={"Content-Length": str(len(payload))},
            )

        transport = httpx.MockTransport(_handler)

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            ok_update = UpdateCheckResult(
                status="update_available",
                current_version="0.5.0",
                latest_version="0.5.1",
                update_available=True,
                asset=UpdateAsset(
                    name="Tuxthographe-Setup-0.5.1.exe",
                    download_url="https://example.test/Tuxthographe-Setup-0.5.1.exe",
                    size_bytes=len(payload),
                    sha256=good_sha,
                ),
            )
            with patch("tuxthographe.updater.subprocess.Popen") as mock_popen:
                ok, msg, path = download_and_launch_github_update(
                    ok_update,
                    dest_dir=dest,
                    transport=transport,
                    launch=True,
                )
            self.assertTrue(ok, msg)
            self.assertIsNotNone(path)
            assert path is not None
            self.assertTrue(path.exists())
            if os.name == "nt":
                mock_popen.assert_called_once()

            bad_update = UpdateCheckResult(
                status="update_available",
                current_version="0.5.0",
                latest_version="0.5.1",
                update_available=True,
                asset=UpdateAsset(
                    name="Tuxthographe-Setup-0.5.1-bad.exe",
                    download_url="https://example.test/Tuxthographe-Setup-0.5.1-bad.exe",
                    size_bytes=len(payload),
                    sha256=bad_sha,
                ),
            )
            ok_bad, msg_bad, path_bad = download_and_launch_github_update(
                bad_update,
                dest_dir=dest,
                transport=transport,
                launch=False,
            )
            self.assertFalse(ok_bad)
            self.assertIn("SHA-256", msg_bad)
            self.assertIsNone(path_bad)

            class _MeteredProbe:
                def get_status(self):
                    return type("Net", (), {"online": True, "metered": True, "reason": "4G"})()

                def is_online(self) -> bool:
                    return True

            ok_met, msg_met, _ = download_and_launch_github_update(
                ok_update,
                dest_dir=dest / "metered",
                transport=transport,
                network_probe=_MeteredProbe(),
                allow_metered=False,
                launch=False,
            )
            self.assertFalse(ok_met)
            self.assertTrue(msg_met)

    def test_p9_bug_reporter_worker_url_precedence(self) -> None:
        import os
        from unittest.mock import patch
        from tuxthographe.config import AppConfig
        from tuxthographe.core import bug_reporter as br

        cfg = AppConfig(bug_report_worker_url="https://cfg.example/report")
        with (
            patch.object(br, "DEFAULT_REPORTS_WORKER_URL", "https://default.example/report"),
            patch.dict(os.environ, {}, clear=False),
        ):
            os.environ.pop(br.REPORTS_WORKER_ENV_VAR, None)
            self.assertEqual(br.resolve_worker_url(cfg), "https://cfg.example/report")
            self.assertEqual(br.resolve_worker_url(AppConfig(bug_report_worker_url="")), "https://default.example/report")
            with patch.dict(os.environ, {br.REPORTS_WORKER_ENV_VAR: "https://env.example/report"}):
                self.assertEqual(br.resolve_worker_url(cfg), "https://env.example/report")

    def test_p9_packaging_installers_workflows_and_encodings(self) -> None:
        # 1. Fichiers packaging & exception .gitignore
        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("!packaging/**/*.spec", gitignore)
        self.assertIn("release-dist/", gitignore)

        self.assertTrue((REPO_ROOT / "requirements-build.txt").exists())
        spec_txt = (REPO_ROOT / "packaging" / "tuxthographe.spec").read_text(encoding="utf-8")
        for token in ("models_manifest.json", "CREDITS.md", "docs", "customtkinter", "pystray._win32"):
            self.assertIn(token, spec_txt)

        iss_txt = (REPO_ROOT / "packaging" / "windows" / "tuxthographe.iss").read_text(encoding="utf-8")
        self.assertIn("PrivilegesRequired=lowest", iss_txt)
        self.assertIn("AppMutex=Tuxthographe_SingleInstance_Mutex", iss_txt)
        self.assertIn("{localappdata}\\Tuxthographe", iss_txt)

        # 2. Encodages UTF-8 BOM sur tous les .ps1 requis
        for ps1_rel in (
            "installers/windows/install_windows.ps1",
            "installers/reports/deploy_worker.ps1",
            "packaging/windows/build_windows_release.ps1",
        ):
            raw = (REPO_ROOT / ps1_rel).read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), f"BOM UTF-8 manquant dans {ps1_rel}")

        # 3. Installateurs Windows & NixOS copient manifeste / crédits / docs
        win_inst = (REPO_ROOT / "installers" / "windows" / "install_windows.ps1").read_text(encoding="utf-8-sig")
        for token in ("models_manifest.json", "CREDITS.md", '"docs"'):
            self.assertIn(token, win_inst)

        nix_inst = (REPO_ROOT / "installers" / "nixos" / "install_nixos.sh").read_text(encoding="utf-8")
        for token in ("models_manifest.json", "CREDITS.md", "$SOURCE_DIR/docs"):
            self.assertIn(token, nix_inst)
        self.assertNotIn("Retours & Debug", nix_inst)
        self.assertNotIn("/nix/store/", nix_inst)

        # 4. LF strict sur scripts Unix, Nix, workflows & version.properties
        for lf_rel in (
            "installers/nixos/install_nixos.sh",
            "installers/nixos/update_nixos.sh",
            "installers/nixos/uninstall_nixos.sh",
            "run_tuxthographe.sh",
            "packaging/linux/build_linux_portable.sh",
            "flake.nix",
            "shell.nix",
            ".github/workflows/python-tests.yml",
            ".github/workflows/android-apk.yml",
            ".github/workflows/release.yml",
            "android/version.properties",
        ):
            raw = (REPO_ROOT / lf_rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF interdit dans {lf_rel}")

        # 5. Non-collision des tags v* entre android-apk.yml et release.yml
        android_wf = (REPO_ROOT / ".github" / "workflows" / "android-apk.yml").read_text(encoding="utf-8")
        self.assertNotIn('- "v*"', android_wf)
        self.assertNotIn("refs/tags/v", android_wf)

        rel_wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        for token in (
            '- "v*"',
            "package-windows",
            "package-linux",
            "package-android",
            "publish-release",
            "SHA256SUMS.txt",
            "windows-portable.zip",
            "linux-portable.tar.gz",
            "standard.apk",
            "bulle.apk",
            "BIND_ACCESSIBILITY_SERVICE",
        ):
            self.assertIn(token, rel_wf, f"release.yml manquant : {token}")

    def test_p9_docs_guide_proches_and_aide_ia_tutoiement(self) -> None:
        import re

        vouvoiement_re = re.compile(
            r"(?<![\w])(vous|votre|vos|cliquez|ajoutez|vérifiez|verifiez|utilisez|installez|ouvrez|lancez|appuyez|placez|notez|patientez|réessayez|reessayez|surlignez|choisissez|fermez|relancez|rechargez|copiez|enregistrez)(?![\w])",
            re.IGNORECASE,
        )
        guide_proches = (REPO_ROOT / "docs" / "GUIDE_PROCHES.md").read_text(encoding="utf-8")
        for heading in ("## 1. Installer sur Windows", "## 2. Installer sur Android", "## 3. En cas de souci"):
            self.assertIn(heading, guide_proches)
        self.assertEqual(vouvoiement_re.findall(guide_proches), [])
        for jargon in ("DPAPI", "SSE", "TTFT", "mmap", "payload", "regex", "PyInstaller", "Inno Setup"):
            self.assertNotIn(jargon, guide_proches)

        aide_ia = (REPO_ROOT / "docs" / "AIDE_IA.md").read_text(encoding="utf-8")
        # Ignore la ligne de consigne listant les mots techniques interdits
        aide_lines = [l for l in aide_ia.splitlines() if "évite les mots comme" not in l.lower()]
        self.assertEqual(vouvoiement_re.findall("\n".join(aide_lines)), [])


class TestV05AuditRegressions(unittest.TestCase):
    """Tests de non-régression issus de l'audit qualité/sécurité/concurrence v0.5."""

    def test_bug_reporter_extracts_focus_chain_key(self) -> None:
        from tuxthographe.core.bug_reporter import build_v2_report_payload

        payload = build_v2_report_payload(
            summary="Test focus chain",
            trace_dict={
                "app_exe": "code.exe",
                "outcome": "failed",
                "focus_details": {
                    "chain": [
                        {"depth": 0, "control_type": "Document", "class_name": "Chrome_RenderWidgetHostHWND"},
                        {"depth": 1, "control_type": "Edit", "aria_role": "textbox"},
                    ]
                },
            },
        )
        chain = payload.get("incident", {}).get("focus_chain", [])
        self.assertTrue(len(chain) >= 2)

    def test_ai_help_does_not_claim_local_llm_when_only_grammalecte_installed(self) -> None:
        from tuxthographe.config import AppConfig
        from tuxthographe.core.ai_help import build_ai_help_context

        ctx = build_ai_help_context(
            AppConfig(),
            local_ai_snapshot={
                "grammalecte_installed": True,
                "installed_models": ["grammalecte-fr-2.3"],
                "active_local_model": "",
            },
        )
        self.assertIn("Grammalecte (sans IA)", ctx.offline_engines)
        self.assertNotIn("IA locale installée", ctx.offline_engines)

    def test_claude_sse_error_maps_rate_limit_and_auth_codes(self) -> None:
        import json
        import httpx
        from tuxthographe.config import ModeConfig
        from tuxthographe.core.http_transport import HTTPTransport
        from tuxthographe.engines.claude import ClaudeAPIError, ClaudeEngine

        for err_type, expected_code in (
            ("rate_limit_error", 429),
            ("authentication_error", 401),
            ("permission_error", 403),
            ("overloaded_error", 529),
        ):
            def _handler(request: httpx.Request, et: str = err_type) -> httpx.Response:
                body = f'event: error\ndata: {json.dumps({"type": "error", "error": {"type": et, "message": "boom"}})}\n\n'
                return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode("utf-8"))

            transport = HTTPTransport(http2=False)
            transport._client = httpx.Client(transport=httpx.MockTransport(_handler))
            engine = ClaudeEngine(api_key="sk-ant-test-key", transport=transport)
            mcfg = ModeConfig(name="fast", label="Fast", hotkey="Ctrl+Shift+Space", provider="claude", model="claude-haiku-4-5")
            with self.assertRaises(ClaudeAPIError) as cm:
                engine.process_single_attempt("bonjour", mcfg, "sys", api_key="sk-ant-test-key", timeout_s=5.0, ttft_timeout_s=2.0)
            self.assertEqual(cm.exception.status_code, expected_code)
            transport.close()

    def test_error_catalog_and_key_pool_use_http_word_boundaries(self) -> None:
        from tuxthographe.core.error_catalog import classify_exception
        from tuxthographe.core.key_pool import classify_quota_kind

        desc = classify_exception(RuntimeError("timeout after 4020 ms waiting for response"))
        self.assertNotEqual(desc.code, "TUX-API-402")
        self.assertEqual(desc.code, "TUX-API-TIMEOUT")

        kind, _cd = classify_quota_kind(0, "request id 14290 failed")
        self.assertEqual(kind, "")

    def test_local_runtime_rejects_path_traversal_filename(self) -> None:
        import tempfile
        from tuxthographe.core.local_runtime import install_local_model

        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                install_local_model(
                    {"id": "evil", "url": "https://example.com/a.gguf", "filename": "../escape.gguf"},
                    Path(td),
                )

    def test_openai_compat_presets_and_groq_key_autodetect(self) -> None:
        from tuxthographe.config import AppConfig
        from tuxthographe.llm_common import detect_openai_compat_preset

        cfg = AppConfig()
        cfg.apply_openai_compat_preset("mistral", force_models=True)
        self.assertEqual(cfg.active_provider, "openai_compatible")
        self.assertEqual(cfg.openai_base_url, "https://api.mistral.ai/v1")
        self.assertEqual(cfg.fast_mode.model, "mistral-small-latest")

        cfg2 = AppConfig()
        self.assertEqual(detect_openai_compat_preset("gsk_abcdef1234567890"), "groq")
        cfg2.apply_provider_defaults("openai_compatible", api_key="gsk_abcdef1234567890")
        self.assertEqual(cfg2.openai_base_url, "https://api.groq.com/openai/v1")
        self.assertEqual(cfg2.fast_mode.model, "llama-3.1-8b-instant")
        self.assertEqual(cfg2.reformulate_mode.model, "llama-3.3-70b-versatile")

    def test_credits_md_exists_and_matches_android_asset(self) -> None:
        root = Path(__file__).resolve().parents[1]
        root_credits = root / "CREDITS.md"
        android_credits = root / "android" / "app" / "src" / "main" / "assets" / "CREDITS.md"
        self.assertTrue(root_credits.is_file())
        self.assertTrue(android_credits.is_file())
        self.assertEqual(root_credits.read_bytes(), android_credits.read_bytes())

    def test_model_downloader_auto_retries_with_range_on_transient_error(self) -> None:
        import tempfile
        from unittest.mock import patch
        import httpx
        from tuxthographe.core.model_downloader import ModelDownloader, DownloadHandle

        payload = b"0123456789ABCDEF" * 512  # 8192 bytes
        calls: list[str] = []

        class _FlakyStream(httpx.SyncByteStream):
            def __init__(self, data: bytes, cut_after: int | None = None) -> None:
                self._data = data
                self._cut_after = cut_after

            def __iter__(self):
                if self._cut_after is not None:
                    yield self._data[:self._cut_after]
                    raise httpx.ReadError("simulated network drop")
                yield self._data

        def _handler(request: httpx.Request) -> httpx.Response:
            rng = request.headers.get("range", "")
            calls.append(rng)
            if not rng:
                return httpx.Response(
                    200,
                    headers={"content-length": str(len(payload)), "accept-ranges": "bytes"},
                    stream=_FlakyStream(payload, cut_after=4096),
                )
            start = int(rng.replace("bytes=", "").rstrip("-"))
            chunk = payload[start:]
            return httpx.Response(
                206,
                headers={
                    "content-length": str(len(chunk)),
                    "content-range": f"bytes {start}-{len(payload)-1}/{len(payload)}",
                },
                stream=_FlakyStream(chunk),
            )

        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "test.bin"
            dl = ModelDownloader(chunk_size=4096, transport=httpx.MockTransport(_handler))
            with patch("tuxthographe.core.model_downloader.time.sleep", return_value=None):
                res = dl.download(
                    "https://example.com/test.bin",
                    dest,
                    allow_metered=True,
                    handle=DownloadHandle(),
                    max_retries=2,
                )
            self.assertTrue(res.is_file())
            self.assertEqual(res.read_bytes(), payload)
            self.assertGreaterEqual(len(calls), 2)
            self.assertEqual(calls[1], "bytes=4096-")

    def test_controller_apply_config_skips_redundant_hotkey_reregister(self) -> None:
        import queue
        from unittest.mock import MagicMock
        from tuxthographe.config import AppConfig
        from tuxthographe.controller import TuxthographeController

        cfg = AppConfig()
        q: "queue.Queue[tuple[str, object]]" = queue.Queue()
        mock_ops = MagicMock()
        mock_ops.IS_PLATFORM_MODULE = False
        mock_ops.GlobalHotkeyManager.return_value.update_hotkeys.return_value = []
        ctrl = TuxthographeController(config=cfg, ui_queue=q, ops_module=mock_ops)
        ctrl._hotkey_mgr = mock_ops.GlobalHotkeyManager.return_value
        ctrl.apply_config(cfg)
        ctrl.apply_config(cfg)
        # 1 seul appel même après 2 apply_config avec les mêmes raccourcis
        self.assertEqual(mock_ops.GlobalHotkeyManager.return_value.update_hotkeys.call_count, 1)
        cfg.fast_mode.hotkey = "Ctrl+Shift+F8"
        ctrl.apply_config(cfg)
        self.assertEqual(mock_ops.GlobalHotkeyManager.return_value.update_hotkeys.call_count, 2)

    def test_credits_modal_and_download_state_survives_tab_switch(self) -> None:
        import os
        import queue
        import tempfile
        from unittest.mock import MagicMock, patch
        from tuxthographe.config import AppConfig
        from tuxthographe.controller import TuxthographeController
        from tuxthographe.ui.app import TuxthographeApp

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            with patch.dict(os.environ, {"TUXTHOGRAPHE_CONFIG_PATH": str(cfg_path)}):
                cfg = AppConfig(wizard_completed=True, advanced_mode=False, auto_check_updates=False)
                q: "queue.Queue[tuple[str, object]]" = queue.Queue()
                mock_ops = MagicMock()
                mock_ops.IS_PLATFORM_MODULE = False
                mock_ops.GlobalHotkeyManager.return_value.start.return_value = []
                ctrl = TuxthographeController(config=cfg, ui_queue=q, ops_module=mock_ops)
                app = TuxthographeApp(config=cfg, controller=ctrl, ui_queue=q, enable_tray=False)
                try:
                    app.root.withdraw()
                    app.root.update()

                    # Modale À propos & Crédits
                    app.open_credits_modal()
                    app.root.update()
                    self.assertIsNotNone(app._credits_modal)
                    assert app._credits_modal is not None
                    import customtkinter as ctk
                    textboxes = [w for w in app._credits_modal.winfo_children()[0].winfo_children() if isinstance(w, ctk.CTkTextbox)]
                    self.assertEqual(len(textboxes), 1)
                    self.assertIn("Tuxthographe", textboxes[0].get("1.0", "end-1c"))
                    app._credits_modal.destroy()
                    app._credits_modal = None

                    # État de téléchargement centralisé survit au changement d'onglet
                    app.show_page("engines")
                    app.root.update()
                    received: list[dict] = []
                    cb = received.append
                    app.subscribe_local_download(cb)
                    app._local_dl_state.update(
                        active=True,
                        paused=False,
                        model_id="test-model",
                        label="Modèle test",
                        percent=42.0,
                        status="downloading",
                        status_text="42 %",
                    )
                    app._emit_local_download_state()
                    app.show_page("home")
                    app.root.update()
                    app.show_page("engines")
                    app.root.update()
                    st = app.get_local_download_state()
                    self.assertTrue(st["active"])
                    self.assertEqual(st["percent"], 42.0)
                    self.assertTrue(any(ev.get("status_text") == "42 %" for ev in received))
                    app.unsubscribe_local_download(cb)
                finally:
                    app.quit_app(force=True)

    def test_offline_ai_no_think_reformulate_reasoning_sse_and_bypass_surgical_patch(self) -> None:
        import tempfile
        from unittest.mock import patch

        from tuxthographe.config import AppConfig, ModeConfig
        from tuxthographe.core.http_transport import SSEEvent
        from tuxthographe.core.local_runtime import LocalLLMEngine
        from tuxthographe.core.routing import AttemptMetric, HybridRouter
        from tuxthographe.engines.openai_compat import _is_openai_activity_event
        from tuxthographe.llm_common import CorrectionResult
        from tuxthographe.llm_factory import LLMEngineRegistry

        # 1. LocalLLMEngine envoie enable_thinking=False en fast ET reformulate
        captured_extra: list[tuple[str, object]] = []

        class _FakeRuntime:
            _used_cpu_fallback = False

            def ensure_started(self, *args, **kwargs):
                return ("http://127.0.0.1:12345/v1", "tok")

            def mark_request_end(self):
                return

            def stop(self):
                return

        def _fake_single_attempt(self_eng, text, mode_cfg, sys_p, **kw):
            captured_extra.append((mode_cfg.name, kw.get("extra_body")))
            return (
                CorrectionResult(text="OK", model="qwen-test", latency_ms=5, provider="openai_compatible"),
                AttemptMetric(provider="openai_compatible", model="qwen-test", outcome="success"),
            )

        with tempfile.TemporaryDirectory() as td:
            b = Path(td) / "llama-server"
            b.write_bytes(b"bin")
            m = Path(td) / "model.gguf"
            m.write_bytes(b"gguf")
            llm_eng = LocalLLMEngine(
                runtime=_FakeRuntime(),
                server_binary=b,
                model_path=m,
                model_id="qwen3.5-test",
                supports_no_think=True,
            )
            with patch("tuxthographe.engines.openai_compat.OpenAICompatibleEngine.process_single_attempt", _fake_single_attempt):
                llm_eng.process_text("bonjour", ModeConfig(name="fast", label="Rapide", hotkey="Ctrl+Shift+Space", model="qwen3.5-test"), "sys")
                llm_eng.process_text("bonjour", ModeConfig(name="reformulate", label="Reformuler", hotkey="Ctrl+Alt+Space", model="qwen3.5-test"), "sys")
            llm_eng.stop()

        self.assertEqual(
            captured_extra,
            [
                ("fast", {"chat_template_kwargs": {"enable_thinking": False}}),
                ("reformulate", {"chat_template_kwargs": {"enable_thinking": False}}),
            ],
        )

        # 2. _is_openai_activity_event détecte reasoning_content et reasoning
        ev_reason = SSEEvent(data='{"choices":[{"delta":{"reasoning_content":"hmm"}}]}')
        ev_reason_alt = SSEEvent(data='{"choices":[{"delta":{"reasoning":"plan"}}]}')
        ev_empty = SSEEvent(data='{"choices":[{"delta":{}}]}')
        self.assertTrue(_is_openai_activity_event(ev_reason))
        self.assertTrue(_is_openai_activity_event(ev_reason_alt))
        self.assertFalse(_is_openai_activity_event(ev_empty))

        # 3. HybridRouter contourne la Voie A Patch JSON sur local_llm (direct ET repli Cloud -> local)
        prompts_seen: list[str] = []

        class _FakeLocalLLM:
            provider_id = "local_llm"
            engine_kind = "local_llm"

            def is_available(self):
                return True

            def process_text(self, text, mode_cfg, sys_p, timeout_s=None, **kw):
                prompts_seen.append(sys_p)
                return CorrectionResult(text="Local OK", model="local-test", latency_ms=10, provider="local_llm", engine_kind="local_llm")

        class _FailingCloud:
            def set_api_key(self, api_key):
                return

            def get_attempt_models(self, primary_model, mode_name):
                return ([primary_model], "")

            def process_single_attempt(self, *args, **kwargs):
                raise RuntimeError("503 Service Unavailable")

        reg = LLMEngineRegistry(AppConfig(), gemini_engine=_FailingCloud())  # type: ignore[arg-type]
        long_txt = "Voici un texte suffisamment long pour dépasser deux cents caractères. " * 5

        for policy, extra_kw in [
            ("private_strict", {}),
            ("local_first", {}),
            ("auto", {"exe_name": "keepassxc.exe"}),
        ]:
            prompts_seen.clear()
            cfg = AppConfig(
                routing_policy=policy,
                surgical_patch_enabled=True,
                surgical_patch_min_chars=200,
                privacy_blacklist_apps=["keepassxc.exe"],
            )
            router = HybridRouter(registry=reg, local_engines={"local_llm": _FakeLocalLLM()})
            res = router.process_text(long_txt, cfg.fast_mode, "PROMPT_TEXTE_COMPLET", cfg, **extra_kw)
            self.assertEqual(res.provider, "local_llm")
            self.assertEqual(prompts_seen, ["PROMPT_TEXTE_COMPLET"])
            self.assertFalse(any(a.get("error_code") == "SURGICAL_FALLBACK" for a in res.attempts))

        # Hors-ligne
        prompts_seen.clear()
        cfg_off = AppConfig(routing_policy="auto", surgical_patch_enabled=True, surgical_patch_min_chars=200)
        router_off = HybridRouter(registry=reg, local_engines={"local_llm": _FakeLocalLLM()}, network_probe=lambda: False)
        res_off = router_off.process_text(long_txt, cfg_off.fast_mode, "PROMPT_TEXTE_COMPLET", cfg_off)
        self.assertEqual(res_off.provider, "local_llm")
        self.assertEqual(prompts_seen, ["PROMPT_TEXTE_COMPLET"])
        self.assertFalse(any(a.get("error_code") == "SURGICAL_FALLBACK" for a in res_off.attempts))

        # Repli Cloud -> local_llm (reçoit PROMPT_TEXTE_COMPLET et non le prompt JSON)
        prompts_seen.clear()
        cfg_fb = AppConfig(
            routing_policy="auto",
            surgical_patch_enabled=True,
            surgical_patch_min_chars=200,
            api_key="AIzaFakeKey1234567890",
            provider_api_keys={"gemini": "AIzaFakeKey1234567890"},
        )
        router_fb = HybridRouter(registry=reg, local_engines={"local_llm": _FakeLocalLLM()})
        res_fb = router_fb.process_text(long_txt, cfg_fb.fast_mode, "PROMPT_TEXTE_COMPLET", cfg_fb)
        self.assertEqual(res_fb.provider, "local_llm")
        self.assertEqual(prompts_seen, ["PROMPT_TEXTE_COMPLET"])
        self.assertFalse(any(a.get("error_code") == "SURGICAL_FALLBACK" for a in res_fb.attempts))


if __name__ == "__main__":
    unittest.main()
