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

        self.assertEqual(__version__, "0.5.0-dev")
        android_ver = (REPO_ROOT / "android" / "version.properties").read_text(encoding="utf-8")
        self.assertIn("VERSION_NAME=0.5.0-android-dev", android_ver)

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


if __name__ == "__main__":
    unittest.main()
