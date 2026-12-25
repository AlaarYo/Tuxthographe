"""Tests unitaires et d'intégration pour Tuxthographe v0.3-test (Claude, OpenAI-compat, Linux/NixOS, Télémétrie, Logo)."""

from __future__ import annotations

import json
import os
import queue
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from tuxthographe import linux_ops, win32_ops
from tuxthographe.claude_client import (
    ClaudeAPIError,
    ClaudeEngine,
    build_claude_request_payload,
    format_claude_error,
)
from tuxthographe.config import (
    AppConfig,
    DPAPI_PREFIX,
    ModeConfig,
    PROFILES_SCHEMA_VERSION,
    default_profiles,
    load_config,
    render_system_prompt,
    save_config,
)
from tuxthographe.context import build_window_context, is_browser_exe, resolve_profile_with_match
from tuxthographe.controller import TuxthographeController
from tuxthographe.icon_art import create_tux_icon, export_brand_assets, render_tux_svg, save_tux_ico
from tuxthographe.llm_common import default_models_for_provider, preset_models_for_provider
from tuxthographe.openai_compat_client import OpenAICompatibleEngine
from tuxthographe.telemetry import (
    OperationTrace,
    TelemetryManager,
    sanitize_secrets,
    sanitize_string,
)
from tuxthographe.tray_icon import TrayManager


class _FakeResp:
    def __init__(self, status_code: int = 200, json_data: dict | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._json = json_data or {}
        self.text = text or json.dumps(self._json)

    def json(self) -> dict:
        return self._json


class TestClaudeClient(unittest.TestCase):
    def test_payload_without_thinking_includes_temperature(self) -> None:
        mode = ModeConfig(
            name="fast",
            label="Rapide",
            hotkey="F8",
            model="claude-haiku-5-5",
            power_level="minimal",
            temperature=0.1,
            max_output_tokens=1024,
        )
        payload = build_claude_request_payload("salut cv", mode, "sys")
        self.assertEqual(payload["model"], "claude-haiku-5-5")
        self.assertEqual(payload["temperature"], 0.1)
        self.assertEqual(payload["max_tokens"], 1024)
        self.assertNotIn("thinking", payload)
        self.assertNotIn("output_config", payload)
        self.assertEqual(payload["messages"], [{"role": "user", "content": "<texte>\nsalut cv\n</texte>"}])

    def test_payload_adaptive_thinking_omits_temperature_and_raises_max_tokens(self) -> None:
        mode = ModeConfig(
            name="reformulate",
            label="Reformulation",
            hotkey="F9",
            model="claude-sonnet-5-6",
            power_level="xhigh",
            temperature=0.5,
            max_output_tokens=1024,
        )
        payload = build_claude_request_payload("bonjour", mode, "sys")
        self.assertNotIn("temperature", payload)
        self.assertEqual(payload["thinking"], {"type": "adaptive"})
        self.assertEqual(payload["output_config"], {"effort": "max"})
        self.assertGreaterEqual(payload["max_tokens"], 4096)

    def test_process_text_parses_content_and_thinking_tokens(self) -> None:
        engine = ClaudeEngine("sk-ant-test-key-12345")
        mock_session = MagicMock()
        mock_session.post.return_value = _FakeResp(
            200,
            {
                "model": "claude-sonnet-5-6",
                "content": [
                    {"type": "thinking", "thinking": "Réflexion interne..."},
                    {"type": "text", "text": "<texte>\nBonjour, comment allez-vous ?\n</texte>"},
                ],
                "usage": {
                    "input_tokens": 55,
                    "output_tokens": 22,
                    "output_tokens_details": {"thinking_tokens": 12},
                },
            },
        )
        engine._session = mock_session

        mode = ModeConfig(
            name="reformulate",
            label="Reformulation",
            hotkey="F9",
            model="claude-sonnet-5-6",
            power_level="medium",
            provider="claude",
        )
        res = engine.process_text("bonjour cv", mode, "sys prompt")
        self.assertEqual(res.provider, "claude")
        self.assertEqual(res.text, "Bonjour, comment allez-vous ?")
        self.assertEqual(res.input_tokens, 55)
        self.assertEqual(res.output_tokens, 22)
        self.assertEqual(res.thought_tokens, 12)
        headers = mock_session.post.call_args.kwargs["headers"]
        self.assertEqual(headers["x-api-key"], "sk-ant-test-key-12345")
        self.assertIn("anthropic-version", headers)

    def test_retry_without_thinking_on_400(self) -> None:
        engine = ClaudeEngine("sk-ant-test-key-12345")
        mock_session = MagicMock()
        mock_session.post.side_effect = [
            _FakeResp(400, {"error": {"type": "invalid_request_error", "message": "thinking not supported"}}),
            _FakeResp(200, {"model": "claude-haiku-4-5", "content": [{"type": "text", "text": "Salut !"}], "usage": {}}),
        ]
        engine._session = mock_session
        mode = ModeConfig(
            name="fast",
            label="Rapide",
            hotkey="F8",
            model="claude-haiku-4-5",
            power_level="low",
            provider="claude",
        )
        res = engine.process_text("salut", mode, "sys")
        self.assertEqual(res.text, "Salut !")
        self.assertTrue(res.fallback_note)
        self.assertEqual(mock_session.post.call_count, 2)
        second_payload = mock_session.post.call_args_list[1].kwargs["json"]
        self.assertNotIn("thinking", second_payload)

    def test_overload_529_fallback_model(self) -> None:
        engine = ClaudeEngine("sk-ant-test-key-12345")
        mock_session = MagicMock()
        mock_session.post.side_effect = [
            _FakeResp(529, {"error": {"type": "overloaded_error", "message": "Overloaded"}}),
            _FakeResp(200, {"model": "claude-haiku-4-5", "content": [{"type": "text", "text": "OK."}], "usage": {}}),
        ]
        engine._session = mock_session
        mode = ModeConfig(
            name="fast",
            label="Rapide",
            hotkey="F8",
            model="claude-haiku-5-5",
            power_level="minimal",
            provider="claude",
        )
        res = engine.process_text("ok", mode, "sys")
        self.assertEqual(res.model, "claude-haiku-4-5")
        self.assertIn("claude-haiku-4-5", res.fallback_note)

    def test_list_models_and_test_connection(self) -> None:
        engine = ClaudeEngine("sk-ant-test-key-12345")
        mock_session = MagicMock()
        mock_session.get.return_value = _FakeResp(
            200,
            {"data": [{"id": "claude-sonnet-5-6"}, {"id": "claude-haiku-5-5"}]},
        )
        engine._session = mock_session
        ok, msg = engine.test_connection("claude-haiku-5-5")
        self.assertTrue(ok)
        self.assertIn("claude-haiku-5-5", msg)

    def test_format_claude_error(self) -> None:
        self.assertIn("Crédits", format_claude_error(ClaudeAPIError("credit balance too low", 400)))
        self.assertIn("Limite", format_claude_error(ClaudeAPIError("429 rate_limit_error", 429)))
        self.assertIn("surchargé", format_claude_error(ClaudeAPIError("529 overloaded_error", 529)))
        self.assertIn("invalide", format_claude_error(ClaudeAPIError("401 authentication_error", 401)))


class TestOpenAICompatClient(unittest.TestCase):
    def test_process_text_and_models_local_without_key(self) -> None:
        engine = OpenAICompatibleEngine(api_key="", base_url="http://localhost:11434/v1/")
        mock_session = MagicMock()
        mock_session.post.return_value = _FakeResp(
            200,
            {
                "model": "llama3.2",
                "choices": [{"message": {"content": "Bonjour à tous."}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 4},
            },
        )
        engine._session = mock_session
        mode = ModeConfig(name="fast", label="Rapide", hotkey="F8", model="llama3.2")
        res = engine.process_text("bonjour a tous", mode, "sys")
        self.assertEqual(res.text, "Bonjour à tous.")
        self.assertEqual(res.provider, "openai_compatible")
        self.assertEqual(res.input_tokens, 12)
        self.assertNotIn("Authorization", mock_session.post.call_args.kwargs["headers"])


class TestConfigMultiProvider(unittest.TestCase):
    def test_multi_provider_keys_and_env_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = AppConfig()
            cfg.set_provider_api_key("gemini", "AIzaFakeGeminiKey1234567890")
            cfg.set_provider_api_key("claude", "sk-ant-FakeClaudeKey1234567890")
            cfg.apply_provider_defaults("claude")
            cfg.test_mode = True
            cfg.feedback_hotkey = "Ctrl+Shift+F9"

            self.assertEqual(cfg.active_provider, "claude")
            self.assertEqual(cfg.fast_mode.model, default_models_for_provider("claude")[0])
            self.assertEqual(cfg.reformulate_mode.model, default_models_for_provider("claude")[1])

            save_config(cfg, cfg_path)
            raw = cfg_path.read_text(encoding="utf-8")
            if win32_ops.IS_WINDOWS:
                self.assertIn(DPAPI_PREFIX, raw)
                self.assertNotIn("FakeClaudeKey1234567890", raw)

            loaded = load_config(cfg_path)
            self.assertEqual(loaded.active_provider, "claude")
            self.assertEqual(loaded.get_effective_api_key("gemini"), "AIzaFakeGeminiKey1234567890")
            self.assertEqual(loaded.get_effective_api_key("claude"), "sk-ant-FakeClaudeKey1234567890")
            self.assertTrue(loaded.test_mode)
            self.assertEqual(loaded.feedback_hotkey, "Ctrl+Shift+F9")

    def test_anthropic_env_var_fallback(self) -> None:
        cfg = AppConfig(active_provider="claude")
        old = os.environ.get("ANTHROPIC_API_KEY")
        try:
            os.environ["ANTHROPIC_API_KEY"] = "sk-ant-env-123456789"
            self.assertEqual(cfg.get_effective_api_key("claude"), "sk-ant-env-123456789")
        finally:
            if old is None:
                os.environ.pop("ANTHROPIC_API_KEY", None)
            else:
                os.environ["ANTHROPIC_API_KEY"] = old


class TestLinuxOpsAndContext(unittest.TestCase):
    def test_linux_environment_detection_variants(self) -> None:
        env_hypr = linux_ops.detect_linux_environment(
            {"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-1", "HYPRLAND_INSTANCE_SIGNATURE": "abc"}
        )
        self.assertEqual(env_hypr["session_type"], "wayland")
        self.assertEqual(env_hypr["compositor"], "hyprland")

        env_sway = linux_ops.detect_linux_environment({"WAYLAND_DISPLAY": "wayland-0", "SWAYSOCK": "/tmp/sway.sock"})
        self.assertEqual(env_sway["compositor"], "sway")

        env_niri = linux_ops.detect_linux_environment({"WAYLAND_DISPLAY": "wayland-0", "NIRI_SOCKET": "/tmp/niri.sock"})
        self.assertEqual(env_niri["compositor"], "niri")

        env_kde = linux_ops.detect_linux_environment({"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "KDE"})
        self.assertEqual(env_kde["compositor"], "kde")

        env_x11 = linux_ops.detect_linux_environment({"DISPLAY": ":0"})
        self.assertEqual(env_x11["session_type"], "x11")
        self.assertEqual(env_x11["compositor"], "x11")

    def test_parse_compositor_json_windows(self) -> None:
        hypr = linux_ops._parse_hyprland_window(
            json.dumps({"address": "0x55aa", "pid": 999999, "class": "firefox", "title": "Gmail - Mozilla Firefox"})
        )
        self.assertIsNotNone(hypr)
        self.assertEqual(hypr["wm_class"], "firefox")
        self.assertEqual(hypr["window_title"], "Gmail - Mozilla Firefox")

        sway = linux_ops._parse_sway_i3_tree(
            json.dumps(
                {
                    "focused": False,
                    "nodes": [{"id": 42, "focused": True, "app_id": "vesktop", "name": "#general - Discord"}],
                }
            )
        )
        self.assertIsNotNone(sway)
        self.assertEqual(sway["hwnd"], 42)
        self.assertEqual(sway["wm_class"], "vesktop")

        niri = linux_ops._parse_niri_window(
            json.dumps({"id": 7, "pid": 999999, "app_id": "org.mozilla.Thunderbird", "title": "Inbox"})
        )
        self.assertIsNotNone(niri)
        self.assertEqual(niri["hwnd"], 7)

    def test_linux_editability_heuristic_blocks_terminals_and_ides(self) -> None:
        self.assertFalse(linux_ops._evaluate_editability_heuristic("kitty")[0])
        self.assertFalse(linux_ops._evaluate_editability_heuristic("alacritty")[0])
        self.assertFalse(linux_ops._evaluate_editability_heuristic("code")[0])
        self.assertTrue(linux_ops._evaluate_editability_heuristic("firefox")[0])
        self.assertTrue(linux_ops._evaluate_editability_heuristic("vesktop")[0])
        self.assertFalse(linux_ops._evaluate_editability_heuristic("randomapp")[0])

    def test_wayland_snippets_and_linux_browsers(self) -> None:
        snippets = linux_ops.get_wayland_hotkey_snippets("Ctrl+Shift+Space", "Ctrl+Alt+Space", "Ctrl+Shift+F9")
        self.assertIn("Hyprland (~/.config/hypr/hyprland.conf)", snippets)
        self.assertIn("--trigger fast", snippets["Hyprland (~/.config/hypr/hyprland.conf)"])
        self.assertIn("--feedback", snippets["Niri (~/.config/niri/config.kdl)"])

        self.assertTrue(is_browser_exe("firefox"))
        self.assertTrue(is_browser_exe("chromium-browser"))
        profiles = AppConfig().profiles
        prof, kw = resolve_profile_with_match("vesktop", "#chat", "", profiles, wm_class="vesktop")
        self.assertEqual(prof.id, "chat")
        self.assertEqual(kw, "vesktop")
        ctx = build_window_context(1, "vesktop", "#chat", "", profiles, wm_class="vesktop", pid=123)
        self.assertEqual(ctx.matched_keyword, "vesktop")


class TestTelemetryAndReports(unittest.TestCase):
    def test_secret_sanitization(self) -> None:
        raw = {
            "api_key": "AIzaSySecretValue1234567890123456",
            "provider_api_keys": {"claude": "sk-ant-api03-abcdefghijklmno"},
            "nested": "Erreur avec sk-ant-api03-abcdefghijklmno et dpapi:AAAABBBBCCCCDDDD==",
        }
        cleaned = sanitize_secrets(raw, extra_secrets=["my-super-secret-value"])
        self.assertEqual(cleaned["api_key"], "[MASQUÉ]")
        self.assertEqual(cleaned["provider_api_keys"]["claude"], "[CONFIGURÉE]")
        self.assertNotIn("sk-ant-", cleaned["nested"])
        self.assertNotIn("dpapi:", cleaned["nested"])
        self.assertEqual(sanitize_string("oops my-super-secret-value", ["my-super-secret-value"]), "oops [SECRET_MASQUÉ]")

    def test_record_feedback_and_export_markdown_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp) / "test_reports"
            tm = TelemetryManager(storage_dir=tdir, persist=True, extra_secrets_provider=lambda: ["sk-ant-LIVEKEY99999"])
            tr = tm.record_trace(
                OperationTrace(
                    event_type="hotkey",
                    mode_name="fast",
                    mode_label="Correction Rapide",
                    exe_name="Discord.exe",
                    window_title="#general - Discord",
                    resolved_profile_id="chat",
                    resolved_profile_label="Chat / Messagerie",
                    matched_keyword="discord",
                    provider="claude",
                    requested_model="claude-haiku-5-5",
                    actual_model="claude-haiku-5-5",
                    original_text="salut je vien demain",
                    corrected_text="salut je viens demain",
                    outcome="success",
                    timings_ms={"llm_ms": 420, "total_ms": 510},
                    system_prompt="Prompt secret sk-ant-LIVEKEY99999",
                )
            )
            tm.record_trace(
                OperationTrace(
                    event_type="hotkey",
                    mode_name="fast",
                    exe_name="chrome.exe",
                    outcome="error",
                    error_type="TimeoutError",
                    error_friendly="Délai dépassé",
                )
            )
            fb = tm.record_feedback(
                category="bad_correction",
                comment="Il a changé mon ton",
                severity="Gênant",
                expected_text="salut j'arrive demain",
                linked_trace_id=tr.trace_id,
                include_texts=True,
                include_tech_details=True,
            )
            self.assertEqual(fb.linked_trace_id, tr.trace_id)

            cfg = AppConfig(active_provider="claude")
            env = tm.collect_environment_snapshot(cfg, ops_module=win32_ops, hotkey_errors=[])
            md_path, json_path = tm.export_reports(env)

            self.assertTrue(md_path.exists())
            self.assertTrue(json_path.exists())

            md_text = md_path.read_text(encoding="utf-8")
            self.assertIn("Rapport de test", md_text)
            self.assertIn("Discord.exe", md_text)
            self.assertIn("Il a changé mon ton", md_text)
            self.assertIn("Délai dépassé", md_text)
            self.assertNotIn("sk-ant-LIVEKEY99999", md_text)

            bundle = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(bundle["stats"]["feedbacks"], 1)
            self.assertEqual(bundle["stats"]["anomalies"], 1)
            self.assertNotIn("sk-ant-LIVEKEY99999", json.dumps(bundle))


class TestTuxProfessorIconAndTray(unittest.TestCase):
    def test_icon_generation_all_states_and_assets(self) -> None:
        for state in ("ready", "busy", "paused", "error"):
            img = create_tux_icon(state=state, size=64, show_status_dot=True)
            self.assertEqual(img.size, (64, 64))
            self.assertEqual(img.mode, "RGBA")

        svg = render_tux_svg()
        self.assertIn("<svg", svg)
        self.assertIn("Tux Professeur", svg)

        with tempfile.TemporaryDirectory() as tmp:
            paths = export_brand_assets(Path(tmp))
            for p in paths.values():
                self.assertTrue(p.exists())
                self.assertGreater(p.stat().st_size, 100)
            ico = save_tux_ico(Path(tmp) / "extra.ico")
            self.assertTrue(ico.exists())

    def test_tray_test_mode_default_item_is_feedback(self) -> None:
        q: queue.Queue = queue.Queue()
        tray = TrayManager(q, lambda: False, test_mode=True)
        menu = tray._build_menu()
        if menu is not None:
            items = list(menu.items)
            self.assertTrue(items[0].default)
            self.assertIn("Retour test", items[0].text)
            self.assertFalse(items[1].default)

    def test_controller_traces_aborted_and_error_without_polluting_disk(self) -> None:
        cfg = AppConfig(api_key="", persist_history=False)
        q: queue.Queue = queue.Queue()
        fake_ops = MagicMock()
        fake_ops.VK_RIGHT = win32_ops.VK_RIGHT
        ctrl = TuxthographeController(config=cfg, ui_queue=q, ops_module=fake_ops)
        self.assertFalse(ctrl.telemetry.persist)
        ctrl.handle_hotkey("fast")
        traces = ctrl.telemetry.get_recent_traces(5)
        self.assertEqual(len(traces), 1)
        self.assertEqual(traces[0].outcome, "aborted")


class TestUpdaterAndInstallers(unittest.TestCase):
    def test_updater_reads_version_and_detects_update(self) -> None:
        from tuxthographe import updater

        with tempfile.TemporaryDirectory() as tmp:
            fake_src = Path(tmp) / "new_tux"
            pkg_dir = fake_src / "tuxthographe"
            pkg_dir.mkdir(parents=True)
            (pkg_dir / "__init__.py").write_text('__version__ = "9.9.9-test"\n', encoding="utf-8")

            self.assertEqual(updater.read_version_from_dir(fake_src), "9.9.9-test")

            meta_path = Path(tmp) / "source.json"
            meta_path.write_text(
                json.dumps(
                    {
                        "source_dir": str(fake_src),
                        "install_dir": str(Path(tmp) / "installed"),
                        "installed_version": "0.3.0-test",
                        "mode": "windows_venv",
                    }
                ),
                encoding="utf-8",
            )
            status = updater.get_install_status(metadata_path=meta_path)
            self.assertEqual(status["source_version"], "9.9.9-test")
            self.assertTrue(status["update_available"])

    def test_linux_scripts_and_flake_use_lf_only(self) -> None:
        root = Path(__file__).resolve().parent.parent
        for rel in (
            "installers/nixos/install_nixos.sh",
            "installers/nixos/update_nixos.sh",
            "installers/nixos/uninstall_nixos.sh",
            "run_tuxthographe.sh",
            "flake.nix",
            "shell.nix",
        ):
            p = root / rel
            self.assertTrue(p.exists(), f"Manquant : {rel}")
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF détecté dans {rel} (doit être LF pour Linux)")

    def test_windows_installer_has_utf8_bom(self) -> None:
        root = Path(__file__).resolve().parent.parent
        ps1 = root / "installers" / "windows" / "install_windows.ps1"
        self.assertTrue(ps1.exists())
        self.assertTrue(ps1.read_bytes().startswith(b"\xef\xbb\xbf"), "install_windows.ps1 doit avoir un BOM UTF-8")
        for bat in (
            "installers/windows/Installer_Tuxthographe.bat",
            "installers/windows/Mettre_a_jour_Tuxthographe.bat",
            "installers/windows/Desinstaller_Tuxthographe.bat",
        ):
            self.assertTrue((root / bat).exists(), f"Manquant : {bat}")


class TestAIPromptProfile(unittest.TestCase):
    def test_default_profiles_contains_ai_prompt_before_default(self) -> None:
        profiles = default_profiles()
        ids = [p.id for p in profiles]
        self.assertIn("ai_prompt", ids)
        self.assertIn("default", ids)
        ai_idx = ids.index("ai_prompt")
        default_idx = ids.index("default")
        self.assertLess(ai_idx, default_idx)
        self.assertEqual(profiles[ai_idx].label, "Prompt IA")

    def test_ai_prompt_matching_and_priority(self) -> None:
        profiles = AppConfig().profiles
        cases = [
            ("chrome.exe", "Nouvelle discussion - Google Chrome", "https://chatgpt.com/c/123", "ai_prompt"),
            ("chrome.exe", "Claude - Google Chrome", "https://claude.ai/new", "ai_prompt"),
            ("Claude.exe", "Claude", "", "ai_prompt"),
            ("firefox.exe", "Gemini - Mozilla Firefox", "https://gemini.google.com/app", "ai_prompt"),
            ("Cursor.exe", "tuxthographe - Cursor", "", "ai_prompt"),
            ("Antigravity.exe", "Tuxthographe - Antigravity", "", "ai_prompt"),
            ("chrome.exe", "Message de Claude - Gmail - Google Chrome", "", "mail_pro"),
        ]
        for exe, title, url, expected in cases:
            with self.subTest(exe=exe, title=title, url=url):
                prof, _ = resolve_profile_with_match(exe, title, url, profiles)
                self.assertEqual(prof.id, expected)

    def test_legacy_config_migration_and_respects_user_deletion(self) -> None:
        legacy = {
            "profiles": [
                {"id": "chat", "label": "Chat / Messagerie", "keywords": ["discord"], "instruction": "Chat."},
                {"id": "default", "label": "Général", "keywords": [], "instruction": "Général."},
            ]
        }
        migrated = AppConfig.from_dict(legacy)
        ids = [p.id for p in migrated.profiles]
        self.assertEqual(ids, ["chat", "ai_prompt", "default"])
        self.assertEqual(migrated.profiles_schema_version, PROFILES_SCHEMA_VERSION)

        deleted_by_user = {
            "profiles_schema_version": PROFILES_SCHEMA_VERSION,
            "profiles": [
                {"id": "chat", "label": "Chat / Messagerie", "keywords": ["discord"], "instruction": "Chat."},
                {"id": "default", "label": "Général", "keywords": [], "instruction": "Général."},
            ],
        }
        loaded = AppConfig.from_dict(deleted_by_user)
        self.assertEqual([p.id for p in loaded.profiles], ["chat", "default"])

    def test_render_system_prompt_includes_ai_prompt_rules(self) -> None:
        cfg = AppConfig()
        ai_prof = cfg.get_profile_by_id("ai_prompt")
        rendered = render_system_prompt(
            mode_cfg=cfg.reformulate_mode,
            profile=ai_prof,
            personal_dictionary=cfg.personal_dictionary,
            app_name="chrome.exe",
            url="https://chatgpt.com/c/abc",
            include_window_title=False,
        )
        self.assertIn("ne réponds JAMAIS à la demande", rendered)
        self.assertIn("aussi concis que possible", rendered)
        self.assertIn("domaine=chatgpt.com", rendered)

    def test_auto_submit_ai_prompt_config_and_vk_return_constants(self) -> None:
        self.assertEqual(win32_ops.VK_RETURN, 0x0D)
        self.assertEqual(linux_ops.VK_RETURN, 0x0D)
        cfg = AppConfig()
        self.assertTrue(cfg.auto_submit_ai_prompt)
        data = cfg.to_dict(encrypt_api_key=False)
        self.assertTrue(data["auto_submit_ai_prompt"])
        data["auto_submit_ai_prompt"] = False
        self.assertFalse(AppConfig.from_dict(data).auto_submit_ai_prompt)
        # Ancienne config sans le champ -> True par défaut
        self.assertTrue(AppConfig.from_dict({}).auto_submit_ai_prompt)

    def test_controller_auto_submits_only_on_reformulate_ai_prompt(self) -> None:
        from tuxthographe.llm_common import CorrectionResult

        def _run_case(
            *,
            auto_submit: bool,
            mode_name: str,
            exe_name: str,
            url: str,
            paste_ok: bool = True,
        ) -> list[int]:
            cfg = AppConfig(
                api_key="AIzaFakeKey1234567890",
                persist_history=False,
                auto_submit_ai_prompt=auto_submit,
            )
            q: queue.Queue = queue.Queue()
            sent_keys: list[int] = []
            fake_ops = MagicMock()
            fake_ops.VK_RIGHT = win32_ops.VK_RIGHT
            fake_ops.VK_RETURN = win32_ops.VK_RETURN
            fake_ops.get_active_window_info.return_value = (101, exe_name, "Test Window", url)
            fake_ops.get_active_window_details.return_value = {
                "hwnd": 101,
                "pid": 99999,
                "exe_name": exe_name,
                "window_title": "Test Window",
                "url": url,
                "wm_class": "",
            }
            fake_ops.get_foreground_window.return_value = 101
            fake_ops.get_window_title.return_value = "Test Window"
            fake_ops.save_clipboard.return_value = None
            fake_ops.get_clipboard_sequence.side_effect = [1, 2, 3, 4]
            fake_ops.get_clipboard_text.return_value = "mon prompt brut"
            fake_ops.wait_for_clipboard_change.return_value = True
            fake_ops.send_ctrl_key.side_effect = lambda ch: paste_ok if ch == "V" else True
            fake_ops.send_key.side_effect = lambda vk: (sent_keys.append(vk) or True)

            fake_gemini = MagicMock()
            fake_gemini.process_text.return_value = CorrectionResult(
                text="Mon prompt amélioré.",
                model="gemini-3.6-flash",
                latency_ms=120,
                provider="gemini",
            )
            ctrl = TuxthographeController(
                config=cfg,
                ui_queue=q,
                gemini_engine=fake_gemini,
                ops_module=fake_ops,
                async_restore=False,
            )
            ctrl.handle_hotkey(mode_name)
            return sent_keys

        # Cas positif : reformulate + ai_prompt + auto_submit=True -> Entrée envoyée
        self.assertEqual(
            _run_case(auto_submit=True, mode_name="reformulate", exe_name="chrome.exe", url="https://chatgpt.com/c/1"),
            [win32_ops.VK_RETURN],
        )
        # Cas négatifs : jamais Entrée
        self.assertEqual(
            _run_case(auto_submit=False, mode_name="reformulate", exe_name="chrome.exe", url="https://chatgpt.com/c/1"),
            [],
        )
        self.assertEqual(
            _run_case(auto_submit=True, mode_name="fast", exe_name="chrome.exe", url="https://chatgpt.com/c/1"),
            [],
        )
        self.assertEqual(
            _run_case(auto_submit=True, mode_name="reformulate", exe_name="Discord.exe", url=""),
            [],
        )
        self.assertEqual(
            _run_case(auto_submit=True, mode_name="reformulate", exe_name="chrome.exe", url="https://chatgpt.com/c/1", paste_ok=False),
            [],
        )


if __name__ == "__main__":
    unittest.main()
