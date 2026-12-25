"""Tests unitaires et d'intégration (mockés) pour Tuxthographe v0.2."""

from __future__ import annotations

import ctypes
import os
import queue
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from google.genai import types

from tuxthographe.config import (
    AppConfig,
    DEFAULT_FAST_PROMPT,
    DEFAULT_REFORMULATE_PROMPT,
    DPAPI_PREFIX,
    V01_DEFAULT_FAST_PROMPT,
    V01_DEFAULT_REFORMULATE_PROMPT,
    V02_DEFAULT_REFORMULATE_PROMPT,
    load_config,
    protect_secret,
    render_system_prompt,
    save_config,
    unprotect_secret,
)
from tuxthographe.context import build_window_context, is_browser_exe, resolve_profile
from tuxthographe.controller import TuxthographeController
from tuxthographe.gemini_client import (
    CorrectionResult,
    GeminiEngine,
    build_thinking_config,
    format_gemini_error,
    preserve_surrounding_whitespace,
    should_skip_text,
)
from tuxthographe.ui import parse_dictionary_text
from tuxthographe import win32_ops


class TestConfigV02(unittest.TestCase):
    def test_dpapi_roundtrip_and_plaintext_compat(self) -> None:
        if win32_ops.IS_WINDOWS:
            enc = protect_secret("AQ.TestSecretKey123")
            self.assertTrue(enc.startswith(DPAPI_PREFIX))
            self.assertNotIn("TestSecretKey123", enc)
            self.assertEqual(unprotect_secret(enc), "AQ.TestSecretKey123")
        # Plaintext backward compat
        self.assertEqual(unprotect_secret("AIzaPlainLegacy"), "AIzaPlainLegacy")
        self.assertEqual(unprotect_secret(""), "")

    def test_roundtrip_save_and_load_encrypts_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = AppConfig()
            cfg.api_key = "test-key-123"
            cfg.fast_mode.hotkey = "F8"
            cfg.reformulate_mode.power_level = "high"
            cfg.personal_dictionary = ["Tuxthographe", "Yoann"]
            cfg.zero_selection_mode = "strict_chat"
            cfg.on_window_left = "clipboard"
            cfg.send_window_title_to_ai = True
            cfg.persist_history = False

            save_config(cfg, cfg_path)
            raw_text = cfg_path.read_text(encoding="utf-8")
            if win32_ops.IS_WINDOWS:
                self.assertIn(DPAPI_PREFIX, raw_text)
                self.assertNotIn("test-key-123", raw_text)

            loaded = load_config(cfg_path)
            self.assertEqual(loaded.api_key, "test-key-123")
            self.assertEqual(loaded.fast_mode.hotkey, "F8")
            self.assertEqual(loaded.reformulate_mode.power_level, "high")
            self.assertEqual(loaded.personal_dictionary, ["Tuxthographe", "Yoann"])
            self.assertEqual(loaded.zero_selection_mode, "strict_chat")
            self.assertEqual(loaded.on_window_left, "clipboard")
            self.assertTrue(loaded.send_window_title_to_ai)
            self.assertFalse(loaded.persist_history)

    def test_v01_and_v02_prompt_migration_preserves_custom_prompts(self) -> None:
        migrated = AppConfig.from_dict(
            {
                "fast_mode": {"system_prompt": V01_DEFAULT_FAST_PROMPT},
                "reformulate_mode": {"system_prompt": V01_DEFAULT_REFORMULATE_PROMPT},
            }
        )
        self.assertEqual(migrated.fast_mode.system_prompt, DEFAULT_FAST_PROMPT)
        self.assertEqual(migrated.reformulate_mode.system_prompt, DEFAULT_REFORMULATE_PROMPT)

        migrated_v02 = AppConfig.from_dict(
            {
                "reformulate_mode": {"system_prompt": V02_DEFAULT_REFORMULATE_PROMPT},
            }
        )
        self.assertEqual(migrated_v02.reformulate_mode.system_prompt, DEFAULT_REFORMULATE_PROMPT)

        custom = AppConfig.from_dict(
            {
                "fast_mode": {"system_prompt": "Mon prompt perso unique."},
                "reformulate_mode": {"system_prompt": "Autre prompt perso."},
            }
        )
        self.assertEqual(custom.fast_mode.system_prompt, "Mon prompt perso unique.")
        self.assertEqual(custom.reformulate_mode.system_prompt, "Autre prompt perso.")

    def test_env_api_key_fallback(self) -> None:
        cfg = AppConfig(api_key="")
        old = os.environ.get("GEMINI_API_KEY")
        try:
            os.environ["GEMINI_API_KEY"] = "env-secret-key"
            self.assertEqual(cfg.get_effective_api_key(), "env-secret-key")
        finally:
            if old is None:
                os.environ.pop("GEMINI_API_KEY", None)
            else:
                os.environ["GEMINI_API_KEY"] = old

    def test_render_system_prompt_privacy_default(self) -> None:
        cfg = AppConfig()
        chat_prof = cfg.get_profile_by_id("chat")
        rendered_priv = render_system_prompt(
            mode_cfg=cfg.fast_mode,
            profile=chat_prof,
            personal_dictionary=["Tuxthographe", "MonPseudo"],
            app_name="chrome.exe",
            window_title="Conversation secrète avec Bob",
            url="https://www.instagram.com/direct/t/999999",
            include_window_title=False,
        )
        self.assertIn("chat informel", rendered_priv)
        self.assertIn("Tuxthographe, MonPseudo", rendered_priv)
        self.assertIn("chrome.exe", rendered_priv)
        self.assertIn("domaine=www.instagram.com", rendered_priv)
        self.assertNotIn("Conversation secrète avec Bob", rendered_priv)
        self.assertNotIn("999999", rendered_priv)

        rendered_full = render_system_prompt(
            mode_cfg=cfg.fast_mode,
            profile=chat_prof,
            personal_dictionary=["Tuxthographe"],
            app_name="chrome.exe",
            window_title="Conversation secrète avec Bob",
            url="https://www.instagram.com/direct/t/999999",
            include_window_title=True,
        )
        self.assertIn("Conversation secrète avec Bob", rendered_full)
        self.assertIn("https://www.instagram.com/direct/t/999999", rendered_full)

    def test_parse_dictionary_text(self) -> None:
        raw = "Tuxthographe, Yoann; Discord\npython\nyoann,  "
        self.assertEqual(parse_dictionary_text(raw), ["Tuxthographe", "Yoann", "Discord", "python"])


class TestContext(unittest.TestCase):
    def setUp(self) -> None:
        self.profiles = AppConfig().profiles

    def test_is_browser_exe(self) -> None:
        self.assertTrue(is_browser_exe("chrome.exe"))
        self.assertTrue(is_browser_exe("FIREFOX.EXE"))
        self.assertFalse(is_browser_exe("Discord.exe"))

    def test_profile_matching_matrix(self) -> None:
        cases = [
            ("chrome.exe", "Instagram • Direct - Google Chrome", "", "chat"),
            ("firefox.exe", "Boîte de réception - Gmail - Mozilla Firefox", "", "mail_pro"),
            ("Discord.exe", "#general - Discord", "", "chat"),
            ("WhatsApp.exe", "WhatsApp", "", "chat"),
            ("OUTLOOK.EXE", "Nouveau message - Outlook", "", "mail_pro"),
            ("chrome.exe", "Discussion intéressante - Reddit", "", "forum"),
            ("notepad.exe", "notes.txt - Bloc-notes", "", "default"),
            ("msedge.exe", "Nouvel onglet", "https://mail.google.com/mail/u/0/#inbox", "mail_pro"),
        ]
        for exe, title, url, expected in cases:
            with self.subTest(exe=exe, title=title, url=url):
                prof = resolve_profile(exe, title, url, self.profiles)
                self.assertEqual(prof.id, expected)

    def test_display_source_prefers_url_host(self) -> None:
        ctx = build_window_context(
            hwnd=1,
            exe_name="chrome.exe",
            window_title="Instagram",
            url="https://www.instagram.com/direct/inbox/",
            profiles=self.profiles,
        )
        self.assertEqual(ctx.display_source, "www.instagram.com")

    def test_display_source_browser_uses_profile_label_without_url(self) -> None:
        ctx = build_window_context(
            hwnd=2,
            exe_name="firefox.exe",
            window_title="Boîte de réception - Gmail - Mozilla Firefox",
            url="",
            profiles=self.profiles,
        )
        self.assertEqual(ctx.display_source, "Mail / Pro")


class TestWin32Ops(unittest.TestCase):
    def test_input_struct_size_64bit(self) -> None:
        if win32_ops.IS_WINDOWS and win32_ops.IS_64BIT:
            self.assertEqual(ctypes.sizeof(win32_ops.INPUT), 40)

    def test_parse_and_format_hotkey_including_standalone(self) -> None:
        mods, vk = win32_ops.parse_hotkey("Ctrl+Shift+Space")
        self.assertTrue(mods & win32_ops.MOD_CONTROL)
        self.assertTrue(mods & win32_ops.MOD_SHIFT)
        self.assertTrue(mods & win32_ops.MOD_NOREPEAT)
        self.assertEqual(vk, win32_ops.VK_SPACE)
        self.assertEqual(win32_ops.format_hotkey(mods, vk), "Ctrl+Shift+Space")

        # Standalone F-keys & Pause
        mods_f8, vk_f8 = win32_ops.parse_hotkey("F8")
        self.assertEqual(mods_f8, win32_ops.MOD_NOREPEAT)
        self.assertEqual(win32_ops.format_hotkey(mods_f8, vk_f8), "F8")

        mods_p, vk_p = win32_ops.parse_hotkey("Pause")
        self.assertEqual(vk_p, win32_ops.VK_PAUSE)
        self.assertEqual(win32_ops.format_hotkey(mods_p, vk_p), "Pause")

    def test_parse_hotkey_validation_errors(self) -> None:
        with self.assertRaises(ValueError):
            win32_ops.parse_hotkey("")
        with self.assertRaises(ValueError):
            win32_ops.parse_hotkey("Space")  # Pas de modificateur et pas F-key/Pause
        with self.assertRaises(ValueError):
            win32_ops.parse_hotkey("Ctrl+Alt")
        with self.assertRaises(ValueError):
            win32_ops.parse_hotkey("Ctrl+ToucheInconnue")

    def test_live_active_window_smoke(self) -> None:
        if not win32_ops.IS_WINDOWS:
            self.skipTest("Windows uniquement")
        hwnd, exe, title, url = win32_ops.get_active_window_info(read_url=False)
        self.assertIsInstance(hwnd, int)
        self.assertIsInstance(exe, str)
        self.assertIsInstance(title, str)
        self.assertEqual(url, "")


class TestGeminiClientV02(unittest.TestCase):
    def test_should_skip_text(self) -> None:
        self.assertTrue(should_skip_text("")[0])
        self.assertTrue(should_skip_text("https://google.com/test")[0])
        self.assertTrue(should_skip_text("123456 !")[0])
        self.assertFalse(should_skip_text("salut ça va")[0])

    def test_format_gemini_error(self) -> None:
        self.assertIn("Quota", format_gemini_error(Exception("429 RESOURCE_EXHAUSTED")))
        self.assertIn("surchargé", format_gemini_error(Exception("503 UNAVAILABLE")))
        err_504 = format_gemini_error(Exception("504 DEADLINE_EXCEEDED"))
        self.assertIn("Délai", err_504)
        self.assertIn("surchargé", err_504)
        self.assertIn("invalide", format_gemini_error(Exception("401 API_KEY_INVALID")))
        self.assertIn("introuvable", format_gemini_error(Exception("404 model not found")))
        self.assertIn("Délai", format_gemini_error(Exception("Read timed out")))
        self.assertIn("réseau", format_gemini_error(Exception("getaddrinfo failed")))

    def test_overload_fallback_to_flash_caps_power_and_min_10s_deadline(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_resp = SimpleNamespace(
            text="Bonjour, j'aimerais savoir si le cours est déplacé.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=30,
                candidates_token_count=12,
                thoughts_token_count=0,
            ),
        )
        mock_client.models.generate_content.side_effect = [
            Exception("503 UNAVAILABLE: high demand"),
            mock_resp,
        ]
        engine._client = mock_client

        mode_cfg = AppConfig().reformulate_mode
        mode_cfg.model = "gemini-4-hydrogen"
        mode_cfg.power_level = "high"

        # Passing 4s should clamp up to Gemini's 10_000ms minimum deadline
        res = engine.process_text("bonjour j aimerai savoir", mode_cfg, "prompt", timeout_s=4)
        self.assertEqual(res.model, "gemini-3.6-flash")
        self.assertIn("gemini-3.6-flash", res.fallback_note)
        self.assertEqual(mock_client.models.generate_content.call_count, 2)
        first_call = mock_client.models.generate_content.call_args_list[0]
        second_call = mock_client.models.generate_content.call_args_list[1]
        self.assertEqual(first_call.kwargs["config"].http_options.timeout, 10_000)
        self.assertEqual(second_call.kwargs["model"], "gemini-3.6-flash")
        self.assertEqual(
            second_call.kwargs["config"].thinking_config.thinking_level,
            types.ThinkingLevel.LOW,
        )
        self.assertNotEqual(
            second_call.kwargs["config"].thinking_config.thinking_level,
            types.ThinkingLevel.HIGH,
        )

    def test_reformulate_low_power_gets_25s_primary_timeout(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = SimpleNamespace(
            text="Message reformulé.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=20,
                candidates_token_count=5,
                thoughts_token_count=10,
            ),
        )
        engine._client = mock_client

        mode_cfg = AppConfig().reformulate_mode
        mode_cfg.model = "gemini-helium"
        mode_cfg.power_level = "low"
        engine.process_text("message pas top", mode_cfg, "prompt", timeout_s=35)
        call_cfg = mock_client.models.generate_content.call_args_list[0].kwargs["config"]
        self.assertEqual(call_cfg.http_options.timeout, 25_000)

    def test_overload_and_quota_multi_step_fallback_chain(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_resp = SimpleNamespace(
            text="Message reformulé en secours.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=20,
                candidates_token_count=6,
                thoughts_token_count=0,
            ),
        )
        mock_client.models.generate_content.side_effect = [
            Exception("504 DEADLINE_EXCEEDED: deadline expired"),
            Exception("429 RESOURCE_EXHAUSTED: quota exceeded"),
            mock_resp,
        ]
        engine._client = mock_client

        mode_cfg = AppConfig().reformulate_mode
        mode_cfg.model = "gemini-helium"
        mode_cfg.power_level = "low"
        res = engine.process_text("message test", mode_cfg, "prompt", timeout_s=35)
        self.assertEqual(res.model, "gemini-3.5-flash")
        self.assertIn("gemini-3.5-flash", res.fallback_note)
        self.assertIn("délai dépassé", res.fallback_note)
        self.assertEqual(mock_client.models.generate_content.call_count, 3)
        calls = mock_client.models.generate_content.call_args_list
        self.assertEqual(calls[0].kwargs["model"], "gemini-helium")
        self.assertEqual(calls[1].kwargs["model"], "gemini-3.6-flash")
        self.assertEqual(calls[2].kwargs["model"], "gemini-3.5-flash")
        self.assertEqual(
            calls[2].kwargs["config"].thinking_config.thinking_level,
            types.ThinkingLevel.LOW,
        )

    def test_quota_429_triggers_fallback_to_other_model(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_resp = SimpleNamespace(
            text="Texte reformulé.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=15,
                candidates_token_count=5,
                thoughts_token_count=0,
            ),
        )
        mock_client.models.generate_content.side_effect = [
            Exception("429 RESOURCE_EXHAUSTED: Free Tier daily limit exceeded"),
            mock_resp,
        ]
        engine._client = mock_client

        mode_cfg = AppConfig().reformulate_mode
        mode_cfg.model = "gemini-helium"
        mode_cfg.power_level = "low"
        res = engine.process_text("texte", mode_cfg, "prompt", timeout_s=35)
        self.assertEqual(res.model, "gemini-3.6-flash")
        self.assertIn("quota", res.fallback_note)

    def test_fallback_retries_without_thinking_on_400(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_resp = SimpleNamespace(
            text="Reformulation OK.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=12,
                candidates_token_count=4,
                thoughts_token_count=0,
            ),
        )
        mock_client.models.generate_content.side_effect = [
            Exception("503 UNAVAILABLE: overloaded"),
            Exception("400 INVALID_ARGUMENT: thinking_level is not supported by this model"),
            mock_resp,
        ]
        engine._client = mock_client

        mode_cfg = AppConfig().reformulate_mode
        mode_cfg.model = "gemini-helium"
        mode_cfg.power_level = "low"
        res = engine.process_text("texte", mode_cfg, "prompt", timeout_s=35)
        self.assertEqual(res.model, "gemini-3.6-flash")
        self.assertEqual(res.text, "Reformulation OK.")
        self.assertIn("gemini-3.6-flash", res.fallback_note)
        self.assertIn("réflexion ignoré", res.fallback_note)
        self.assertEqual(mock_client.models.generate_content.call_count, 3)
        third_cfg = mock_client.models.generate_content.call_args_list[2].kwargs["config"]
        self.assertIsNone(third_cfg.thinking_config)

    def test_rest_path_falls_back_on_504_and_429(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_session = MagicMock()

        def _fake_resp(status_code: int, payload: dict | None = None, text: str = ""):
            return SimpleNamespace(
                status_code=status_code,
                text=text,
                json=lambda: payload or {},
            )

        mock_session.post.side_effect = [
            _fake_resp(504, text="DEADLINE_EXCEEDED"),
            _fake_resp(429, text="RESOURCE_EXHAUSTED"),
            _fake_resp(
                200,
                payload={
                    "candidates": [{"content": {"parts": [{"text": "Reformulé REST."}]}}],
                    "usageMetadata": {
                        "promptTokenCount": 14,
                        "candidatesTokenCount": 4,
                        "thoughtsTokenCount": 0,
                    },
                },
            ),
        ]
        engine._session = mock_session

        mode_cfg = AppConfig().reformulate_mode
        mode_cfg.model = "gemini-helium"
        mode_cfg.power_level = "low"
        res = engine._process_text_rest("texte", mode_cfg, "prompt", timeout_s=35.0)
        self.assertEqual(res.model, "gemini-3.5-flash")
        self.assertEqual(res.text, "Reformulé REST.")
        self.assertIn("gemini-3.5-flash", res.fallback_note)
        self.assertIn("délai dépassé", res.fallback_note)
        self.assertEqual(mock_session.post.call_count, 3)
        self.assertIn("gemini-helium", mock_session.post.call_args_list[0].args[0])
        self.assertIn("gemini-3.6-flash", mock_session.post.call_args_list[1].args[0])
        self.assertIn("gemini-3.5-flash", mock_session.post.call_args_list[2].args[0])

    def test_deep_reformulate_primary_timeout_25s(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = SimpleNamespace(
            text="Message soigné.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=20,
                candidates_token_count=5,
                thoughts_token_count=100,
            ),
        )
        engine._client = mock_client

        mode_cfg = AppConfig().reformulate_mode
        mode_cfg.model = "gemini-4-hydrogen"
        mode_cfg.power_level = "high"
        engine.process_text("message pas top", mode_cfg, "prompt", timeout_s=35)
        call_cfg = mock_client.models.generate_content.call_args_list[0].kwargs["config"]
        self.assertEqual(call_cfg.http_options.timeout, 25_000)

    def test_overload_fallback_fast_mode_uses_flash_lite_31(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_resp = SimpleNamespace(
            text="Salut !",
            usage_metadata=SimpleNamespace(
                prompt_token_count=10,
                candidates_token_count=2,
                thoughts_token_count=0,
            ),
        )
        mock_client.models.generate_content.side_effect = [
            Exception("ReadTimeout: The read operation timed out"),
            mock_resp,
        ]
        engine._client = mock_client

        mode_cfg = AppConfig().fast_mode
        res = engine.process_text("salut", mode_cfg, "prompt", timeout_s=12)
        self.assertEqual(res.model, "gemini-3.1-flash-lite")
        self.assertIn("gemini-3.1-flash-lite", res.fallback_note)

    def test_thinking_config_gemini_3_and_4(self) -> None:
        cfg = build_thinking_config("gemini-3.5-flash-lite", "minimal")
        self.assertIsNotNone(cfg)
        self.assertEqual(cfg.thinking_level, types.ThinkingLevel.MINIMAL)
        self.assertIsNone(cfg.thinking_budget)
        self.assertFalse(cfg.include_thoughts)

        cfg_med = build_thinking_config("gemini-3.8-flash", "medium")
        self.assertEqual(cfg_med.thinking_level, types.ThinkingLevel.MEDIUM)

        cfg_4 = build_thinking_config("gemini-4-hydrogen", "high")
        self.assertEqual(cfg_4.thinking_level, types.ThinkingLevel.HIGH)

        cfg_4x = build_thinking_config("gemini-4-hydrogen", "xhigh")
        self.assertEqual(cfg_4x.thinking_level, types.ThinkingLevel.XHIGH)

    def test_thinking_config_gemini_25(self) -> None:
        cfg_flash = build_thinking_config("gemini-2.5-flash-lite", "off")
        self.assertEqual(cfg_flash.thinking_budget, 0)

        cfg_pro = build_thinking_config("gemini-2.5-pro", "off")
        self.assertEqual(cfg_pro.thinking_budget, 128)

        cfg_med = build_thinking_config("gemini-2.5-flash", "medium")
        self.assertEqual(cfg_med.thinking_budget, 4096)

    def test_thinking_config_legacy_returns_none(self) -> None:
        self.assertIsNone(build_thinking_config("gemini-2.0-flash", "high"))

    def test_preserve_surrounding_whitespace(self) -> None:
        self.assertEqual(preserve_surrounding_whitespace("  salut  ", "salut"), "  salut  ")
        self.assertEqual(preserve_surrounding_whitespace("\nbonjour\n", "Bonjour"), "\nBonjour\n")

    def test_wrap_tags_timeout_and_fallback_retry(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_resp = SimpleNamespace(
            text="<texte>\nTexte corrigé.\n</texte>",
            usage_metadata=SimpleNamespace(
                prompt_token_count=20,
                candidates_token_count=5,
                thoughts_token_count=0,
            ),
        )
        mock_client.models.generate_content.side_effect = [
            Exception("400 INVALID_ARGUMENT: thinking_level is not supported by this model"),
            mock_resp,
        ]
        engine._client = mock_client

        mode_cfg = AppConfig().fast_mode
        res = engine.process_text("text corigé", mode_cfg, "prompt", timeout_s=11)
        self.assertEqual(res.text, "Texte corrigé.")
        self.assertEqual(mock_client.models.generate_content.call_count, 2)
        self.assertTrue(res.fallback_note)

        first_call = mock_client.models.generate_content.call_args_list[0]
        self.assertEqual(first_call.kwargs["contents"], "<texte>\ntext corigé\n</texte>")
        self.assertEqual(first_call.kwargs["config"].http_options.timeout, 11000)

        second_cfg = mock_client.models.generate_content.call_args_list[1].kwargs["config"]
        self.assertIsNone(second_cfg.thinking_config)

    def test_no_thinking_model_remembered_avoids_repeat_400(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_resp_1 = SimpleNamespace(
            text="Première réponse OK.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=10,
                candidates_token_count=4,
                thoughts_token_count=0,
            ),
        )
        mock_resp_2 = SimpleNamespace(
            text="Deuxième réponse OK.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=10,
                candidates_token_count=4,
                thoughts_token_count=0,
            ),
        )
        mock_client.models.generate_content.side_effect = [
            Exception("400 INVALID_ARGUMENT: thinking_level is not supported by this model"),
            mock_resp_1,
            mock_resp_2,
        ]
        engine._client = mock_client

        mode_cfg = AppConfig().reformulate_mode
        mode_cfg.model = "gemini-3.6-flash"
        mode_cfg.power_level = "low"
        res1 = engine.process_text("premier texte", mode_cfg, "prompt", timeout_s=35)
        res2 = engine.process_text("deuxième texte", mode_cfg, "prompt", timeout_s=35)

        self.assertEqual(res1.text, "Première réponse OK.")
        self.assertEqual(res2.text, "Deuxième réponse OK.")
        self.assertEqual(mock_client.models.generate_content.call_count, 3)
        third_cfg = mock_client.models.generate_content.call_args_list[2].kwargs["config"]
        self.assertIsNone(third_cfg.thinking_config)

    def test_cooldown_routes_directly_to_healthy_fallback(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_resp_1 = SimpleNamespace(
            text="Premier secours OK.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=12,
                candidates_token_count=4,
                thoughts_token_count=0,
            ),
        )
        mock_resp_2 = SimpleNamespace(
            text="Deuxième routage direct OK.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=12,
                candidates_token_count=4,
                thoughts_token_count=0,
            ),
        )
        mock_client.models.generate_content.side_effect = [
            Exception("504 DEADLINE_EXCEEDED: timeout"),
            mock_resp_1,
            mock_resp_2,
        ]
        engine._client = mock_client

        mode_cfg = AppConfig().reformulate_mode
        mode_cfg.model = "gemini-helium"
        mode_cfg.power_level = "low"
        res1 = engine.process_text("texte un", mode_cfg, "prompt", timeout_s=35)
        res2 = engine.process_text("texte deux", mode_cfg, "prompt", timeout_s=35)

        self.assertEqual(res1.model, "gemini-3.6-flash")
        self.assertEqual(res2.model, "gemini-3.6-flash")
        self.assertIn("Routage direct", res2.fallback_note)
        self.assertEqual(mock_client.models.generate_content.call_count, 3)
        self.assertEqual(
            mock_client.models.generate_content.call_args_list[2].kwargs["model"],
            "gemini-3.6-flash",
        )

    def test_not_found_404_model_skipped_on_subsequent_calls(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_resp_1 = SimpleNamespace(
            text="Réponse secours 3.5.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=12,
                candidates_token_count=4,
                thoughts_token_count=0,
            ),
        )
        mock_resp_2 = SimpleNamespace(
            text="Deuxième réponse secours 3.5.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=12,
                candidates_token_count=4,
                thoughts_token_count=0,
            ),
        )
        mock_client.models.generate_content.side_effect = [
            Exception("503 UNAVAILABLE: overloaded"),
            Exception("404 model not found"),
            mock_resp_1,
            Exception("503 UNAVAILABLE: overloaded"),
            mock_resp_2,
        ]
        engine._client = mock_client

        mode_cfg = AppConfig().reformulate_mode
        mode_cfg.model = "gemini-helium"
        mode_cfg.power_level = "low"
        res1 = engine.process_text("texte un", mode_cfg, "prompt", timeout_s=35)
        self.assertEqual(res1.model, "gemini-3.5-flash")
        self.assertEqual(mock_client.models.generate_content.call_count, 3)

        engine._clear_model_cooldown("gemini-helium")
        res2 = engine.process_text("texte deux", mode_cfg, "prompt", timeout_s=35)
        self.assertEqual(res2.model, "gemini-3.5-flash")
        self.assertEqual(mock_client.models.generate_content.call_count, 5)
        called_models = [c.kwargs["model"] for c in mock_client.models.generate_content.call_args_list[3:]]
        self.assertEqual(called_models, ["gemini-helium", "gemini-3.5-flash"])

    def test_fast_mode_local_cache_and_reformulate_not_cached(self) -> None:
        engine = GeminiEngine("fake-key")
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [
            SimpleNamespace(
                text="Bonjour",
                usage_metadata=SimpleNamespace(
                    prompt_token_count=10,
                    candidates_token_count=2,
                    thoughts_token_count=0,
                ),
            ),
            SimpleNamespace(
                text="Réécriture un.",
                usage_metadata=SimpleNamespace(
                    prompt_token_count=15,
                    candidates_token_count=3,
                    thoughts_token_count=0,
                ),
            ),
            SimpleNamespace(
                text="Réécriture deux.",
                usage_metadata=SimpleNamespace(
                    prompt_token_count=15,
                    candidates_token_count=3,
                    thoughts_token_count=0,
                ),
            ),
        ]
        engine._client = mock_client

        fast_cfg = AppConfig().fast_mode
        res_fast_1 = engine.process_text("  bonjour  ", fast_cfg, "prompt", timeout_s=12)
        res_fast_2 = engine.process_text("\nbonjour\n", fast_cfg, "prompt", timeout_s=12)

        self.assertEqual(res_fast_1.text, "  Bonjour  ")
        self.assertEqual(res_fast_2.text, "\nBonjour\n")
        self.assertEqual(res_fast_2.latency_ms, 0)
        self.assertIn("Cache local", res_fast_2.fallback_note)
        self.assertEqual(mock_client.models.generate_content.call_count, 1)

        ref_cfg = AppConfig().reformulate_mode
        res_ref_1 = engine.process_text("bonjour", ref_cfg, "prompt", timeout_s=35)
        res_ref_2 = engine.process_text("bonjour", ref_cfg, "prompt", timeout_s=35)
        self.assertEqual(res_ref_1.text, "Réécriture un.")
        self.assertEqual(res_ref_2.text, "Réécriture deux.")
        self.assertEqual(mock_client.models.generate_content.call_count, 3)


class FakeOps:
    """Double Win32 déterministe pour tester tous les flux v0.2 du contrôleur."""

    VK_RIGHT = win32_ops.VK_RIGHT

    def __init__(
        self,
        hwnd: int = 100,
        fg_after: int | None = None,
        exe_name: str = "Discord.exe",
        title: str = "#general - Discord",
        title_after: str | None = None,
        selected_text: str = "",
        all_text: str = "",
        editable: tuple[bool, str] = (True, "uia_edit"),
        send_ctrl_ok: bool = True,
    ) -> None:
        self.hwnd = hwnd
        self.fg_current = hwnd if fg_after is None else fg_after
        self.exe_name = exe_name
        self.title = title
        self.title_current = title if title_after is None else title_after
        self.selected_text = selected_text
        self.all_text = all_text
        self.editable = editable
        self.send_ctrl_ok = send_ctrl_ok
        self._seq = 1
        self._clipboard = "ORIGINAL_CLIP"
        self.backup_restored = False
        self.keys_sent: list[str] = []
        self.pasted_text: str | None = None
        self.pending_all = False

    def get_active_window_info(self, read_url: bool = False, profiles=None):
        return (self.hwnd, self.exe_name, self.title, "")

    def get_foreground_window(self) -> int:
        return self.fg_current

    def get_window_title(self, hwnd: int) -> str:
        return self.title_current if hwnd == self.hwnd else "Autre fenêtre"

    def wait_modifiers_released(self, timeout_s: float = 0.45) -> None:
        pass

    def save_clipboard(self):
        return {"saved": self._clipboard}

    def restore_clipboard(self, backup) -> bool:
        self._clipboard = backup["saved"]
        self.backup_restored = True
        return True

    def restore_clipboard_if_unchanged(self, backup, expected_seq: int) -> bool:
        if self._seq != expected_seq:
            return False
        return self.restore_clipboard(backup)

    def get_clipboard_sequence(self) -> int:
        return self._seq

    def get_clipboard_text(self) -> str:
        return self._clipboard

    def set_clipboard_text(self, text: str) -> bool:
        self._clipboard = text
        self._seq += 1
        return True

    def send_ctrl_key(self, char: str) -> bool:
        if not self.send_ctrl_ok:
            return False
        c = char.upper()
        self.keys_sent.append(f"Ctrl+{c}")
        if c == "A":
            self.pending_all = True
        elif c == "C":
            if self.pending_all:
                self.pending_all = False
                if self.all_text:
                    self._clipboard = self.all_text
                    self._seq += 1
            elif self.selected_text:
                self._clipboard = self.selected_text
                self._seq += 1
        elif c == "V":
            self.pasted_text = self._clipboard
        return True

    def send_key(self, vk: int) -> bool:
        self.keys_sent.append(f"KEY_{vk}")
        return True

    def wait_for_clipboard_change(self, prev_seq: int, timeout_s: float = 0.13) -> bool:
        return self._seq != prev_seq

    def is_focused_element_editable(self) -> tuple[bool, str]:
        return self.editable


class TestControllerFlowsV02(unittest.TestCase):
    def _make_controller(
        self,
        ops: FakeOps,
        corrected: str = "salut tu viens",
        cfg: AppConfig | None = None,
        history_path: Path | None = None,
    ):
        config = cfg or AppConfig(api_key="test-key", persist_history=bool(history_path))
        q: queue.Queue = queue.Queue()
        fake_gemini = MagicMock(spec=GeminiEngine)
        fake_gemini.process_text.return_value = CorrectionResult(
            text=corrected,
            model="gemini-3.5-flash-lite",
            latency_ms=180,
            input_tokens=40,
            output_tokens=6,
        )
        ctrl = TuxthographeController(
            config=config,
            ui_queue=q,
            gemini_engine=fake_gemini,
            ops_module=ops,
            async_restore=False,
            history_path=history_path,
        )
        return ctrl, fake_gemini, q

    def test_selected_text_corrected_and_clipboard_restored(self) -> None:
        ops = FakeOps(selected_text="salut tu vien")
        ctrl, fake_gemini, _ = self._make_controller(ops, corrected="salut tu viens")

        entry = ctrl.handle_hotkey("fast")
        self.assertIsNotNone(entry)
        self.assertEqual(ops.pasted_text, "salut tu viens")
        self.assertTrue(ops.backup_restored)
        self.assertEqual(ops._clipboard, "ORIGINAL_CLIP")
        self.assertFalse(entry.used_zero_selection)
        self.assertEqual(fake_gemini.process_text.call_count, 1)

    def test_zero_selection_in_editable_control(self) -> None:
        ops = FakeOps(selected_text="", all_text="je vien demain", editable=(True, "uia_edit"))
        ctrl, _, _ = self._make_controller(ops, corrected="je viens demain")

        entry = ctrl.handle_hotkey("fast")
        self.assertIsNotNone(entry)
        self.assertTrue(entry.used_zero_selection)
        self.assertIn("Ctrl+A", ops.keys_sent)
        self.assertEqual(ops.pasted_text, "je viens demain")
        self.assertTrue(ops.backup_restored)

    def test_zero_selection_unchanged_clears_highlight(self) -> None:
        ops = FakeOps(selected_text="", all_text="je viens demain", editable=(True, "uia_edit"))
        ctrl, _, _ = self._make_controller(ops, corrected="je viens demain")

        entry = ctrl.handle_hotkey("fast")
        self.assertIsNotNone(entry)
        self.assertTrue(entry.unchanged)
        self.assertIn(f"KEY_{win32_ops.VK_RIGHT}", ops.keys_sent)
        self.assertIsNone(ops.pasted_text)

    def test_zero_selection_api_error_clears_highlight(self) -> None:
        ops = FakeOps(
            exe_name="firefox.exe",
            title="Gmail - Mozilla Firefox",
            selected_text="",
            all_text="bonjour j aimerai savoir si le cours est deplacer",
            editable=(True, "uia_document_editable"),
        )
        ctrl, fake_gemini, _ = self._make_controller(ops)
        fake_gemini.process_text.side_effect = Exception("ReadTimeout: The read operation timed out")

        entry = ctrl.handle_hotkey("reformulate")
        self.assertIsNone(entry)
        self.assertIn(f"KEY_{win32_ops.VK_RIGHT}", ops.keys_sent)
        self.assertTrue(ops.backup_restored)

    def test_zero_selection_aborted_when_not_editable(self) -> None:
        ops = FakeOps(
            exe_name="explorer.exe",
            title="Explorateur de fichiers",
            selected_text="",
            all_text="should not copy",
            editable=(False, "uia_type_50007"),
        )
        ctrl, fake_gemini, _ = self._make_controller(ops)

        entry = ctrl.handle_hotkey("fast")
        self.assertIsNone(entry)
        self.assertNotIn("Ctrl+A", ops.keys_sent)
        self.assertEqual(fake_gemini.process_text.call_count, 0)
        self.assertTrue(ops.backup_restored)

    def test_zero_selection_aborted_in_ide(self) -> None:
        ops = FakeOps(exe_name="Code.exe", title="main.py - VS Code", selected_text="", all_text="print('hi')")
        ctrl, fake_gemini, _ = self._make_controller(ops)

        entry = ctrl.handle_hotkey("fast")
        self.assertIsNone(entry)
        self.assertNotIn("Ctrl+A", ops.keys_sent)
        self.assertEqual(fake_gemini.process_text.call_count, 0)

    def test_zero_selection_aborted_when_too_long(self) -> None:
        long_text = "bonjour " * 500
        ops = FakeOps(selected_text="", all_text=long_text, editable=(True, "uia_edit"))
        ctrl, fake_gemini, _ = self._make_controller(ops)

        entry = ctrl.handle_hotkey("fast")
        self.assertIsNone(entry)
        self.assertIn(f"KEY_{win32_ops.VK_RIGHT}", ops.keys_sent)
        self.assertEqual(fake_gemini.process_text.call_count, 0)
        self.assertTrue(ops.backup_restored)

    def test_uipi_blocked_emits_admin_warning(self) -> None:
        ops = FakeOps(send_ctrl_ok=False)
        ctrl, _, q = self._make_controller(ops)

        entry = ctrl.handle_hotkey("fast")
        self.assertIsNone(entry)
        events = []
        while not q.empty():
            events.append(q.get_nowait())
        toasts = [p[0] for k, p in events if k == "toast"]
        self.assertTrue(any("Administrateur" in t for t in toasts))

    def test_tab_switch_triggers_clipboard_guard(self) -> None:
        cfg = AppConfig(api_key="test-key", on_window_left="clipboard", persist_history=False)
        ops = FakeOps(
            hwnd=200,
            exe_name="chrome.exe",
            title="Instagram - Google Chrome",
            title_after="YouTube - Google Chrome",
            selected_text="salut tu vien",
        )
        ctrl, _, _ = self._make_controller(ops, corrected="salut tu viens", cfg=cfg)

        entry = ctrl.handle_hotkey("fast")
        self.assertIsNotNone(entry)
        self.assertTrue(entry.clipboard_fallback)
        self.assertIsNone(ops.pasted_text)
        self.assertEqual(ops._clipboard, "salut tu viens")

    def test_paste_on_return_watcher_pastes_when_user_returns(self) -> None:
        cfg = AppConfig(api_key="test-key", on_window_left="paste_on_return", persist_history=False)
        ops = FakeOps(hwnd=300, fg_after=999, selected_text="salut tu vien")
        ctrl, _, _ = self._make_controller(ops, corrected="salut tu viens", cfg=cfg)

        entry = ctrl.handle_hotkey("fast")
        self.assertIsNotNone(entry)
        self.assertTrue(entry.clipboard_fallback)
        self.assertIsNone(ops.pasted_text)

        # Simule le retour de l'utilisateur sur la fenêtre d'origine
        ops.fg_current = 300
        if ctrl._return_watch_thread is not None:
            ctrl._return_watch_thread.join(timeout=2.0)

        self.assertEqual(ops.pasted_text, "salut tu viens")
        self.assertTrue(entry.pasted_on_return)

    def test_persistent_history_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hpath = Path(tmp) / "history.json"
            ops = FakeOps(selected_text="salut tu vien")
            ctrl, _, _ = self._make_controller(ops, corrected="salut tu viens", history_path=hpath)
            ctrl.handle_hotkey("fast")
            self.assertTrue(hpath.exists())
            self.assertEqual(ctrl.get_stats()["count"], 1)

            # Nouvelle instance recharge bien l'historique
            ctrl2, _, _ = self._make_controller(ops, history_path=hpath)
            self.assertEqual(len(ctrl2.get_history_snapshot()), 1)
            ctrl2.clear_history()
            self.assertEqual(len(ctrl2.get_history_snapshot()), 0)
            self.assertFalse(hpath.exists())


if __name__ == "__main__":
    unittest.main()
