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

        self.assertTrue((REPO_ROOT / "installers" / "android" / "setup_release_keystore.ps1").exists())
        self.assertTrue((REPO_ROOT / "docs" / "GUIDE_KEYSTORE_ANDROID.md").exists())


if __name__ == "__main__":
    unittest.main()
