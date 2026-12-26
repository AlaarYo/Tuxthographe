"""Tests unitaires et d'accessibilité WCAG pour Tuxthographe v0.4.0."""

from __future__ import annotations

import json
import os
import queue
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from tuxthographe import __version__, audio, linux_ops, logging_setup, win32_ops
from tuxthographe.claude_client import ClaudeEngine
from tuxthographe.config import (
    AppConfig,
    DPAPI_PREFIX,
    ModeConfig,
    export_portable_config,
    import_portable_config,
    load_config,
    save_config,
)
from tuxthographe.controller import TuxthographeController
from tuxthographe.llm_common import CorrectionResult
from tuxthographe.llm_factory import LLMEngineRegistry
from tuxthographe.theme import (
    ALL_PALETTES,
    DARK_PALETTE,
    HIGH_CONTRAST_PALETTE,
    LIGHT_PALETTE,
    contrast_ratio,
    resolve_theme_palette,
)
from tuxthographe.ui import render_diff_into_textbox


class _FakeResp:
    def __init__(self, status_code: int = 200, json_data: dict | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._json = json_data or {}
        self.text = text or json.dumps(self._json)

    def json(self) -> dict:
        return self._json


class TestThemeAndWCAG(unittest.TestCase):
    def test_all_palettes_meet_wcag_contrast_targets(self) -> None:
        for name, p in ALL_PALETTES.items():
            target = 7.0 if name == "high_contrast" else 4.5
            pairs = [
                ("text_primary/window_bg", p.text_primary, p.window_bg),
                ("text_primary/surface", p.text_primary, p.surface),
                ("text_primary/surface_alt", p.text_primary, p.surface_alt),
                ("text_primary/input_bg", p.text_primary, p.input_bg),
                ("text_secondary/window_bg", p.text_secondary, p.window_bg),
                ("text_secondary/surface", p.text_secondary, p.surface),
                ("text_muted/window_bg", p.text_muted, p.window_bg),
                ("text_muted/surface", p.text_muted, p.surface),
                ("text_muted/sidebar_bg", p.text_muted, p.sidebar_bg),
                ("text_on_accent/accent", p.text_on_accent, p.accent),
                ("text_on_accent/accent_hover", p.text_on_accent, p.accent_hover),
                ("accent_text/surface", p.accent_text, p.surface),
                ("accent_text/accent_subtle", p.accent_text, p.accent_subtle),
                ("btn_secondary_text/btn_secondary_bg", p.btn_secondary_text, p.btn_secondary_bg),
                ("nav_active_text/nav_active_bg", p.nav_active_text, p.nav_active_bg),
                ("nav_inactive_text/sidebar_bg", p.nav_inactive_text, p.sidebar_bg),
                ("success_text/success_bg", p.success_text, p.success_bg),
                ("success_text/surface", p.success_text, p.surface),
                ("warning_text/warning_bg", p.warning_text, p.warning_bg),
                ("warning_text/surface", p.warning_text, p.surface),
                ("danger_text/danger_bg", p.danger_text, p.danger_bg),
                ("danger_text/surface", p.danger_text, p.surface),
                ("danger_btn_text/danger_btn_bg", p.danger_btn_text, p.danger_btn_bg),
                ("diff_del_fg/diff_del_bg", p.diff_del_fg, p.diff_del_bg),
                ("diff_ins_fg/diff_ins_bg", p.diff_ins_fg, p.diff_ins_bg),
                ("diff_eq_fg/input_bg", p.diff_eq_fg, p.input_bg),
            ]
            for kind, (acc, bg, _brd, fg) in p.toast_styles.items():
                pairs.append((f"toast_{kind}_fg/bg", fg, bg))
                pairs.append((f"toast_{kind}_acc/bg", acc, bg))

            for label, fg, bg in pairs:
                with self.subTest(palette=name, pair=label):
                    ratio = contrast_ratio(fg, bg)
                    self.assertGreaterEqual(
                        ratio,
                        target,
                        f"{name} {label} contrast={ratio:.2f} < {target}",
                    )

    def test_resolve_theme_palette_variants(self) -> None:
        self.assertIs(resolve_theme_palette("light"), LIGHT_PALETTE)
        self.assertIs(resolve_theme_palette("dark"), DARK_PALETTE)
        self.assertIs(resolve_theme_palette("high_contrast"), HIGH_CONTRAST_PALETTE)
        sys_pal = resolve_theme_palette("system")
        self.assertIn(sys_pal, (LIGHT_PALETTE, DARK_PALETTE))
        unknown_pal = resolve_theme_palette("neon-purple")
        self.assertIn(unknown_pal, (LIGHT_PALETTE, DARK_PALETTE))


class TestConfigV04AndPortability(unittest.TestCase):
    def test_version_is_stable_040(self) -> None:
        parts = tuple(int(x) for x in __version__.split("-", 1)[0].split(".")[:2])
        self.assertGreaterEqual(parts, (0, 4))

    def test_accessibility_defaults_clamping_and_roundtrip(self) -> None:
        cfg = AppConfig()
        self.assertFalse(cfg.test_mode)
        self.assertEqual(cfg.theme_mode, "system")
        self.assertEqual(cfg.ui_scale, 1.0)
        self.assertEqual(cfg.toast_duration_scale, 1.0)
        self.assertFalse(cfg.sound_feedback)
        self.assertFalse(cfg.accessible_diff_markers)
        self.assertFalse(cfg.reduced_motion)

        clamped = AppConfig.from_dict(
            {
                "theme_mode": "invalid",
                "ui_scale": 5.0,
                "toast_duration_scale": 0.1,
            }
        )
        self.assertEqual(clamped.theme_mode, "system")
        self.assertEqual(clamped.ui_scale, 1.5)
        self.assertEqual(clamped.toast_duration_scale, 0.75)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            cfg.theme_mode = "high_contrast"
            cfg.ui_scale = 1.15
            cfg.toast_duration_scale = 1.75
            cfg.sound_feedback = True
            cfg.accessible_diff_markers = True
            cfg.reduced_motion = True
            save_config(cfg, path)
            loaded = load_config(path)
            self.assertEqual(loaded.theme_mode, "high_contrast")
            self.assertEqual(loaded.ui_scale, 1.15)
            self.assertEqual(loaded.toast_duration_scale, 1.75)
            self.assertTrue(loaded.sound_feedback)
            self.assertTrue(loaded.accessible_diff_markers)
            self.assertTrue(loaded.reduced_motion)

    def test_portable_export_and_import_never_leaks_or_clobbers_keys(self) -> None:
        src = AppConfig(active_provider="claude", theme_mode="light", ui_scale=1.15)
        src.set_provider_api_key("gemini", "AIzaSourceGemini1234567890")
        src.set_provider_api_key("claude", "sk-ant-SourceClaude1234567890")
        src.personal_dictionary = ["Tuxthographe", "NixOS"]

        exported = export_portable_config(src)
        self.assertEqual(exported["api_key"], "")
        self.assertEqual(exported["provider_api_keys"], {})
        self.assertEqual(exported["personal_dictionary"], ["Tuxthographe", "NixOS"])

        current = AppConfig(start_with_windows=True)
        current.set_provider_api_key("gemini", "AIzaExistingLocal1234567890")

        incoming_with_foreign_dpapi = dict(exported)
        incoming_with_foreign_dpapi["provider_api_keys"] = {
            "claude": f"{DPAPI_PREFIX}AAAAABBBBBCCCCC==",
            "openai_compatible": "sk-plain-imported-123456",
        }
        incoming_with_foreign_dpapi["api_key"] = f"{DPAPI_PREFIX}DDDDDEEEEEFFFFF=="

        merged, ignored = import_portable_config(current, incoming_with_foreign_dpapi)
        self.assertEqual(ignored, 2)
        self.assertEqual(merged.active_provider, "claude")
        self.assertEqual(merged.theme_mode, "light")
        self.assertEqual(merged.ui_scale, 1.15)
        self.assertTrue(merged.start_with_windows)
        self.assertEqual(merged.get_stored_api_key("gemini"), "AIzaExistingLocal1234567890")
        self.assertEqual(merged.get_stored_api_key("openai_compatible"), "sk-plain-imported-123456")
        self.assertEqual(merged.get_stored_api_key("claude"), "")


class TestEngineIsolationAndClaude(unittest.TestCase):
    def test_registry_does_not_mutate_singleton_on_override(self) -> None:
        cfg = AppConfig(api_key="AIzaLiveKey1234567890")
        reg = LLMEngineRegistry(config=cfg)
        reg.gemini._fast_cache[("m", "p", "s", "t")] = (9999999999.0, "m", "cached")

        ephemeral = reg.get_engine("gemini", config=cfg, api_key_override="AIzaTempKey9876543210")
        self.assertIsNot(ephemeral, reg.gemini)
        self.assertEqual(reg.gemini._api_key, "AIzaLiveKey1234567890")
        self.assertEqual(len(reg.gemini._fast_cache), 1)
        self.assertEqual(ephemeral._api_key, "AIzaTempKey9876543210")

    def test_controller_sandbox_override_does_not_mutate_active_gemini(self) -> None:
        cfg = AppConfig(api_key="AIzaLiveKey1234567890", persist_history=False)
        q: queue.Queue = queue.Queue()
        fake_ops = MagicMock()
        fake_ops.VK_RIGHT = win32_ops.VK_RIGHT
        ctrl = TuxthographeController(config=cfg, ui_queue=q, ops_module=fake_ops)

        override_cfg = AppConfig(api_key="AIzaOtherTempKey999999", persist_history=False)
        mock_ephemeral = MagicMock()
        mock_ephemeral.process_text.return_value = CorrectionResult(
            text="Texte amélioré.",
            model="gemini-3.6-flash",
            latency_ms=110,
            provider="gemini",
        )
        with patch("tuxthographe.controller.create_ephemeral_engine", return_value=mock_ephemeral) as mock_factory:
            res = ctrl.run_sandbox_test("mon prompt brut", "reformulate", "ai_prompt", config_override=override_cfg)

        self.assertTrue(mock_factory.called)
        self.assertEqual(ctrl.gemini._api_key, "AIzaLiveKey1234567890")
        self.assertTrue(res.trace_id)
        trace = ctrl.telemetry.get_trace_by_id(res.trace_id)
        self.assertIsNotNone(trace)
        self.assertIn("chatgpt.com", trace.url)

    def test_claude_remembers_no_thinking_models(self) -> None:
        engine = ClaudeEngine("sk-ant-test-key-12345")
        mock_session = MagicMock()
        mock_session.post.side_effect = [
            _FakeResp(400, {"error": {"type": "invalid_request_error", "message": "thinking not supported"}}),
            _FakeResp(200, {"model": "claude-haiku-4-5", "content": [{"type": "text", "text": "Salut."}], "usage": {}}),
            _FakeResp(200, {"model": "claude-haiku-4-5", "content": [{"type": "text", "text": "Re-salut."}], "usage": {}}),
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
        res1 = engine.process_text("salut", mode, "sys")
        res2 = engine.process_text("re salut", mode, "sys")
        self.assertEqual(res1.text, "Salut.")
        self.assertEqual(res2.text, "Re-salut.")
        self.assertEqual(mock_session.post.call_count, 3)
        third_payload = mock_session.post.call_args_list[2].kwargs["json"]
        self.assertNotIn("thinking", third_payload)


class TestPlatformParityAndHelpers(unittest.TestCase):
    REQUIRED_OPS_SYMBOLS = (
        "IS_PLATFORM_MODULE",
        "VK_RIGHT",
        "parse_hotkey",
        "format_hotkey",
        "get_live_modifiers",
        "GlobalHotkeyManager",
        "SingleInstanceMutex",
        "get_foreground_window",
        "get_window_title",
        "get_active_window_info",
        "get_active_window_details",
        "try_focus_window",
        "is_focused_element_editable",
        "get_focused_element_diagnostics",
        "save_clipboard",
        "restore_clipboard",
        "restore_clipboard_if_unchanged",
        "get_clipboard_sequence",
        "get_clipboard_text",
        "set_clipboard_text",
        "wait_for_clipboard_change",
        "wait_modifiers_released",
        "send_ctrl_key",
        "send_key",
        "get_platform_diagnostics",
        "get_last_io_diagnostics",
        "get_wayland_hotkey_snippets",
    )

    def test_win32_and_linux_ops_parity(self) -> None:
        for mod in (win32_ops, linux_ops):
            self.assertIs(mod.IS_PLATFORM_MODULE, True)
            for sym in self.REQUIRED_OPS_SYMBOLS:
                with self.subTest(module=mod.__name__, symbol=sym):
                    self.assertTrue(hasattr(mod, sym), f"{mod.__name__} missing {sym}")

    def test_linux_hotkey_roundtrip_named_keys(self) -> None:
        for combo in ("Ctrl+Shift+Space", "Ctrl+Alt+Enter", "Ctrl+Shift+Tab", "F8", "Pause"):
            with self.subTest(combo=combo):
                mods, vk = linux_ops.parse_hotkey(combo)
                self.assertEqual(linux_ops.format_hotkey(mods, vk), combo)

    def test_logging_setup_respects_xdg_config_home(self) -> None:
        env_patch = {
            "TUXTHOGRAPHE_CONFIG_PATH": "",
            "APPDATA": "",
            "XDG_CONFIG_HOME": "/tmp/custom-xdg-cfg",
        }
        with patch.dict(os.environ, env_patch, clear=False):
            path = logging_setup.get_log_path()
            self.assertIn("custom-xdg-cfg", path.as_posix())
            self.assertEqual(path.name, "tuxthographe.log")

    def test_controller_tracks_undo_only_when_text_changes(self) -> None:
        cfg = AppConfig(api_key="AIzaFakeKey1234567890", persist_history=False)
        q: queue.Queue = queue.Queue()
        ops = MagicMock()
        ops.VK_RIGHT = win32_ops.VK_RIGHT
        ops.VK_RETURN = win32_ops.VK_RETURN
        ops.get_active_window_details.return_value = {
            "hwnd": 10, "pid": 123, "exe_name": "Discord.exe", "window_title": "#chat", "url": "", "wm_class": ""
        }
        ops.get_foreground_window.return_value = 10
        ops.get_window_title.return_value = "#chat"
        ops.get_clipboard_sequence.side_effect = [1, 2, 3, 4, 5, 6]
        ops.wait_for_clipboard_change.return_value = True
        ops.get_clipboard_text.return_value = "bonjour tout le monde"
        ops.send_ctrl_key.return_value = True

        fake_gemini = MagicMock()
        fake_gemini.process_text.side_effect = [
            CorrectionResult(text="bonjour tout le monde", model="m", latency_ms=50),
            CorrectionResult(text="Bonjour tout le monde.", model="m", latency_ms=60),
        ]
        ctrl = TuxthographeController(
            config=cfg, ui_queue=q, gemini_engine=fake_gemini, ops_module=ops, async_restore=False
        )
        ctrl.handle_hotkey("fast")
        self.assertIsNone(ctrl.get_last_undo())
        ctrl.handle_hotkey("fast")
        undo = ctrl.get_last_undo()
        self.assertIsNotNone(undo)
        self.assertEqual(undo["original_text"], "bonjour tout le monde")
        self.assertEqual(undo["corrected_text"], "Bonjour tout le monde.")

    def test_audio_feedback_is_safe_when_disabled_or_unknown(self) -> None:
        audio.play_feedback_sound("success", enabled=False)
        audio.play_feedback_sound("unknown_kind", enabled=True)

    def test_render_diff_accessible_markers_across_palettes(self) -> None:
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError:
            self.skipTest("Affichage Tk indisponible")
        try:
            txt = tk.Text(root)
            for pal in ALL_PALETTES.values():
                render_diff_into_textbox(
                    txt,
                    "salut vien demain",
                    "salut viens demain",
                    palette=pal,
                    accessible_markers=True,
                )
                content = txt.get("1.0", "end-1c")
                self.assertIn("[-vien-]", content)
                self.assertIn("[+viens+]", content)
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
