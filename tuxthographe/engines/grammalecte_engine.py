"""Moteur Palier 0 hors-ligne sans IA : Grammalecte FR (orthographe, grammaire, typographie)."""

from __future__ import annotations

import difflib
import importlib
import importlib.util
import re
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from tuxthographe.core.model_downloader import DownloadHandle, DownloadProgress, ModelDownloader
from tuxthographe.llm_common import CorrectionResult, preserve_surrounding_whitespace

GRAMMALECTE_DEFAULT_URL = "https://grammalecte.net/zip/Grammalecte-fr-v2.3.0.zip"
GRAMMALECTE_DEFAULT_SIZE = 6389026
GRAMMALECTE_DEFAULT_SHA256 = "aaa4219704857778038ecc1db18f6a907994c0125b8e762dcecc69130280684f"

_PROTECTED_SPAN_RE = re.compile(
    r"```[\s\S]*?```|`[^`\r\n]+`|https?://\S+|www\.\S+|@[A-Za-z0-9_.\-]+|#[A-Za-z0-9_àâäéèêëïîôöùûüçÀÂÄÉÈÊËÏÎÔÖÙÛÜÇ\-]+",
    re.IGNORECASE,
)
_LINE_SPLIT_RE = re.compile(r"(\r\n|\n|\r)")
_DICT_PROMPT_RE = re.compile(r"Mots\s+à\s+ne\s+jamais\s+modifier\s*:\s*([^\n]+)", re.IGNORECASE)
_SENTENCE_START_CHARS = frozenset(".!?\n\r:«\"'(")
_SAFE_ABBREVIATIONS = frozenset(
    {
        "svp", "stp", "tkt", "mdr", "jsp", "bcp", "rdv", "msg",
        "bjr", "bsr", "dsl", "btw", "asap", "fyi", "pc", "ok",
        "url", "api", "pdf", "jpg", "png", "gif", "zip",
    }
)

_SAFE_NOTE_FAST = "Correction classique sans IA (Grammalecte — orthographe et grammaire uniquement)"
_SAFE_NOTE_REFORMULATE = (
    "Correction classique sans IA (Grammalecte — moins avancé, pas de reformulation possible)"
)

_LOADER_LOCK = threading.Lock()
_CHECKER_LOCK = threading.Lock()
_CHECKER_CACHE: dict[str, Any] = {}


def _extract_dictionary_from_prompt(system_prompt: str) -> list[str]:
    if not system_prompt:
        return []
    m = _DICT_PROMPT_RE.search(system_prompt)
    if not m:
        return []
    raw = m.group(1).strip().rstrip(".")
    return [w.strip() for w in raw.split(",") if w.strip()]


def _safe_extract_grammalecte_zip(zip_path: Path, models_dir: Path) -> Path:
    """Extrait l'archive Grammalecte en toute sécurité (protection Zip Slip)."""
    target_root = Path(models_dir).expanduser().resolve()
    target_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            member_path = Path(info.filename)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise RuntimeError(f"Entrée ZIP dangereuse refusée : {info.filename}")
            dest_file = (target_root / member_path).resolve()
            try:
                dest_file.relative_to(target_root)
            except ValueError as exc:
                raise RuntimeError(f"Extraction ZIP hors du dossier cible refusée : {info.filename}") from exc
            if info.is_dir():
                dest_file.mkdir(parents=True, exist_ok=True)
            else:
                dest_file.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, dest_file.open("wb") as dst:
                    dst.write(src.read())

    pkg_dir = target_root / "grammalecte"
    if not (pkg_dir / "__init__.py").exists():
        # Supporte aussi une archive encapsulée dans un sous-dossier versionné
        for candidate in target_root.glob("*/grammalecte/__init__.py"):
            pkg_dir = candidate.parent
            break
    if not (pkg_dir / "__init__.py").exists():
        raise RuntimeError("Archive Grammalecte invalide : dossier grammalecte/__init__.py introuvable.")

    # Compatibilité Python 3.12–3.14 (évite les erreurs si sys.stdout est redirigé/fermé)
    echo_file = pkg_dir / "graphspell" / "echo.py"
    if echo_file.exists():
        try:
            content = echo_file.read_text(encoding="utf-8", errors="replace")
            patched = content.replace("file=file, ", "")
            if patched != content:
                echo_file.write_text(patched, encoding="utf-8")
        except OSError:
            pass
    return pkg_dir


def find_grammalecte_parent(models_dir: Optional[Path] = None) -> Optional[Path]:
    """Localise le dossier parent contenant `grammalecte/__init__.py`."""
    candidates: list[Path] = []
    if models_dir is not None:
        base = Path(models_dir).expanduser()
        candidates.append(base)
        candidates.append(base / "grammalecte_pkg")
    for cand in candidates:
        if (cand / "grammalecte" / "__init__.py").exists():
            return cand
    if models_dir is not None:
        base = Path(models_dir).expanduser()
        if base.exists():
            for cand in base.glob("*/grammalecte/__init__.py"):
                return cand.parent.parent
    return None


def is_grammalecte_installed(models_dir: Optional[Path] = None) -> bool:
    """Retourne True si Grammalecte est présent dans `models_dir` ou dans l'environnement Python."""
    if find_grammalecte_parent(models_dir) is not None:
        return True
    try:
        spec = importlib.util.find_spec("grammalecte")
        return spec is not None
    except Exception:
        return False


def install_grammalecte(
    models_dir: Path,
    *,
    downloader: Optional[ModelDownloader] = None,
    allow_metered: bool = False,
    handle: Optional[DownloadHandle] = None,
    on_progress: Optional[Callable[[DownloadProgress], None]] = None,
    manifest_entry: Optional[dict[str, Any]] = None,
) -> Path:
    """Télécharge et installe Grammalecte FR dans `models_dir/grammalecte` (sans `pip`)."""
    entry = manifest_entry or {}
    url = str(entry.get("url") or GRAMMALECTE_DEFAULT_URL)
    size_bytes = int(entry.get("size_bytes") or GRAMMALECTE_DEFAULT_SIZE)
    sha256 = str(entry.get("sha256") or GRAMMALECTE_DEFAULT_SHA256)
    filename = str(entry.get("filename") or "Grammalecte-fr-v2.3.0.zip")

    base = Path(models_dir).expanduser()
    cache_zip = base / "_cache" / filename
    dl = downloader or ModelDownloader()
    zip_path = dl.download(
        url,
        cache_zip,
        item_id=str(entry.get("id") or "grammalecte-fr-2.3"),
        expected_size_bytes=size_bytes,
        expected_sha256=sha256,
        allow_metered=allow_metered,
        handle=handle,
        on_progress=on_progress,
    )
    pkg_dir = _safe_extract_grammalecte_zip(zip_path, base)
    try:
        zip_path.unlink(missing_ok=True)
        cache_dir = cache_zip.parent
        if cache_dir.exists() and not any(cache_dir.iterdir()):
            cache_dir.rmdir()
    except OSError:
        pass

    with _LOADER_LOCK:
        _CHECKER_CACHE.pop(str(base.resolve()), None)
    return pkg_dir


def _load_grammar_checker(models_dir: Optional[Path] = None) -> Any:
    cache_key = str(Path(models_dir).expanduser().resolve()) if models_dir is not None else "__sys__"
    with _LOADER_LOCK:
        cached = _CHECKER_CACHE.get(cache_key)
        if cached is not None:
            return cached

        parent = find_grammalecte_parent(models_dir)
        if parent is not None:
            parent_str = str(parent.resolve())
            if parent_str not in sys.path:
                sys.path.insert(0, parent_str)

        existing_mod = sys.modules.get("grammalecte")
        if existing_mod is not None:
            mod_file = getattr(existing_mod, "__file__", None)
            if not mod_file or not Path(mod_file).exists():
                for mod_name in [k for k in list(sys.modules) if k == "grammalecte" or k.startswith("grammalecte.")]:
                    sys.modules.pop(mod_name, None)

        import grammalecte  # type: ignore[import-not-found]

        checker = grammalecte.GrammarChecker("fr")
        try:
            checker.getGCEngine().setOptions({"html": False, "latex": False, "apos": False, "nbsp": False})
        except Exception:
            pass
        _CHECKER_CACHE[cache_key] = checker
        return checker


def _overlaps_any(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    for s, e in spans:
        if start < e and end > s:
            return True
    return False


def _is_sentence_start(text: str, pos: int) -> bool:
    i = pos - 1
    while i >= 0 and text[i] in " \t":
        i -= 1
    if i < 0:
        return True
    return text[i] in _SENTENCE_START_CHARS


def _match_case(original: str, suggestion: str) -> str:
    if not original or not suggestion:
        return suggestion
    if original.isupper() and len(original) > 1:
        return suggestion.upper()
    if original[0].isupper() and suggestion[0].islower():
        return suggestion[0].upper() + suggestion[1:]
    return suggestion


def _pick_safe_spell_suggestion(word: str, suggestions: list[Any], *, at_start: bool) -> str:
    if not suggestions:
        return ""
    # Ne touche pas aux acronymes, abréviations courantes ni aux mots contenant des chiffres
    if len(word) <= 1 or any(ch.isdigit() for ch in word):
        return ""
    if word.lower() in _SAFE_ABBREVIATIONS:
        return ""
    if word.isupper() and len(word) >= 2:
        return ""
    # Ignore les tokens courts sans voyelle (abréviations type "svp", "stp", "tkt", "dsl")
    if len(word) <= 4 and not any(ch in "aeiouyàâäéèêëîïôöùûü" for ch in word.lower()):
        return ""
    # Évite de corriger les noms propres en milieu de phrase
    if not at_start and word[0].isupper() and not word[1:].isupper():
        return ""

    # Aplatit d'éventuelles listes imbriquées retournées par `oSpellChecker.suggest()`
    flat_cands: list[str] = []
    for item in suggestions:
        if isinstance(item, (list, tuple)):
            for sub in item:
                val = str(sub or "").strip()
                if val:
                    flat_cands.append(val)
        else:
            val = str(item or "").strip()
            if val:
                flat_cands.append(val)

    for cand in flat_cands[:5]:
        if cand == word:
            return ""
        # Ne remplace pas un mot minuscule par un nom propre arbitraire (ex. 'reunion' -> préfère 'réunion' à 'Réunion')
        if word[0].islower() and cand[0].isupper():
            continue
        ratio = difflib.SequenceMatcher(None, word.lower(), cand.lower()).ratio()
        if ratio >= 0.60:
            return _match_case(word, cand)
    return ""


def _apply_replacements_right_to_left(text: str, edits: list[tuple[int, int, str]]) -> str:
    if not edits:
        return text
    ordered = sorted(edits, key=lambda item: (item[0], item[1]), reverse=True)
    out = text
    for start, end, repl in ordered:
        if 0 <= start <= end <= len(out):
            out = out[:start] + repl + out[end:]
    return out


class GrammalecteEngine:
    """Wrapper compatible HybridRouter pour la correction classique sans IA (Palier 0)."""

    provider_id = "grammalecte"
    engine_kind = "classic_no_ai"

    def __init__(
        self,
        models_dir: Optional[Path] = None,
        *,
        checker: Any = None,
        enabled: bool = True,
    ) -> None:
        self.models_dir = Path(models_dir).expanduser() if models_dir is not None else None
        self._injected_checker = checker
        self.enabled = bool(enabled)

    def set_models_dir(self, models_dir: Optional[Path]) -> None:
        self.models_dir = Path(models_dir).expanduser() if models_dir is not None else None

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)

    def is_available(self) -> bool:
        if not self.enabled:
            return False
        if self._injected_checker is not None:
            return True
        return is_grammalecte_installed(self.models_dir)

    def _get_checker(self) -> Any:
        if self._injected_checker is not None:
            return self._injected_checker
        return _load_grammar_checker(self.models_dir)

    def _correct_paragraph(
        self,
        checker: Any,
        paragraph: str,
        protected_words: set[str],
    ) -> str:
        if not paragraph.strip():
            return paragraph

        current = paragraph
        for _pass in range(2):
            protected_spans = [(m.start(), m.end()) for m in _PROTECTED_SPAN_RE.finditer(current)]
            with _CHECKER_LOCK:
                try:
                    gram_errs, spell_errs = checker.getParagraphErrors(current, bSpellSugg=True)
                except TypeError:
                    gram_errs, spell_errs = checker.getParagraphErrors(current)

            edits: list[tuple[int, int, str]] = []
            occupied: list[tuple[int, int]] = []

            # 1. Priorité aux règles grammaticales (accords, homophones, conjugaisons, typographie)
            for err in list(gram_errs or []):
                if not isinstance(err, dict):
                    continue
                start = int(err.get("nStart", -1))
                end = int(err.get("nEnd", -1))
                suggs = err.get("aSuggestions") or []
                if not suggs or start < 0 or end <= start or end > len(current):
                    continue
                orig_span = current[start:end]
                if orig_span.strip().lower() in protected_words:
                    continue
                if _overlaps_any(start, end, protected_spans) or _overlaps_any(start, end, occupied):
                    continue
                repl = str(suggs[0])
                # Protège les mots du dictionnaire personnel contenus dans un span grammatical multi-mots
                if repl and orig_span != repl and protected_words:
                    breaks_protected = False
                    for pw in protected_words:
                        pat = re.compile(
                            rf"(?<![A-Za-zÀ-ÖØ-öø-ÿ]){re.escape(pw)}(?![A-Za-zÀ-ÖØ-öø-ÿ])",
                            re.IGNORECASE,
                        )
                        if pat.search(orig_span) and not pat.search(repl):
                            breaks_protected = True
                            break
                    if breaks_protected:
                        continue
                # Garde la casse de début de phrase si Grammalecte propose en minuscule
                if repl and orig_span != repl:
                    if orig_span[:1].isupper() and repl[:1].islower() and _is_sentence_start(current, start):
                        repl = repl[0].upper() + repl[1:]
                    edits.append((start, end, repl))
                    occupied.append((start, end))

            # 2. Orthographe prudente (sans écraser les corrections grammaticales ni noms propres)
            spell_checker = getattr(checker, "oSpellChecker", None)
            for err in list(spell_errs or []):
                if not isinstance(err, dict):
                    continue
                start = int(err.get("nStart", -1))
                end = int(err.get("nEnd", -1))
                if start < 0 or end <= start or end > len(current):
                    continue
                word = str(err.get("sValue") or current[start:end] or "")
                if word.lower() in protected_words:
                    continue
                if _overlaps_any(start, end, protected_spans) or _overlaps_any(start, end, occupied):
                    continue
                suggs = err.get("aSuggestions") or []
                if not suggs and spell_checker is not None:
                    try:
                        with _CHECKER_LOCK:
                            raw_suggs = spell_checker.suggest(word)
                        suggs = list(raw_suggs) if raw_suggs else []
                    except Exception:
                        suggs = []
                repl = _pick_safe_spell_suggestion(word, suggs, at_start=_is_sentence_start(current, start))
                if repl and repl != word:
                    edits.append((start, end, repl))
                    occupied.append((start, end))

            if not edits:
                break
            updated = _apply_replacements_right_to_left(current, edits)
            if updated == current:
                break
            current = updated

        return current

    def process_text(
        self,
        text: str,
        mode_cfg: Any = None,
        system_prompt: str = "",
        timeout_s: Optional[float] = None,
        *,
        personal_dictionary: Optional[Iterable[str]] = None,
    ) -> CorrectionResult:
        """Corrige `text` ligne par ligne en préservant les retours à la ligne et espaces."""
        del timeout_s
        t0 = time.monotonic()
        checker = self._get_checker()

        protected: set[str] = set()
        if personal_dictionary:
            for w in personal_dictionary:
                clean = str(w or "").strip().lower()
                if clean:
                    protected.add(clean)
        for w in _extract_dictionary_from_prompt(system_prompt):
            protected.add(w.lower())

        tokens = _LINE_SPLIT_RE.split(text.strip())
        out_parts: list[str] = []
        for idx, tok in enumerate(tokens):
            if idx % 2 == 1:
                out_parts.append(tok)
            else:
                out_parts.append(self._correct_paragraph(checker, tok, protected))

        corrected = preserve_surrounding_whitespace(text, "".join(out_parts))
        latency_ms = int((time.monotonic() - t0) * 1000)
        mode_name = str(getattr(mode_cfg, "name", "fast") or "fast")
        note = _SAFE_NOTE_REFORMULATE if mode_name == "reformulate" else _SAFE_NOTE_FAST

        return CorrectionResult(
            text=corrected,
            model="grammalecte-fr-2.3",
            latency_ms=latency_ms,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            final_system_prompt="",
            fallback_note=note,
            provider="grammalecte",
            raw_output=corrected,
            ttft_ms=latency_ms,
            key_index=0,
            engine_kind="classic_no_ai",
        )
