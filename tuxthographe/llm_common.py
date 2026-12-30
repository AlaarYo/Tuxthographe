"""Utilitaires et modèles communs à tous les fournisseurs LLM (Gemini, Claude, OpenAI-compat)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from tuxthographe.core.natural_style import clean_llm_typography

_BARE_URL_RE = re.compile(r"^(https?://|www\.)\S+$", re.IGNORECASE)
_WRAP_TAG_START_RE = re.compile(r"^\s*<texte>\s*\r?\n?", re.IGNORECASE)
_WRAP_TAG_END_RE = re.compile(r"\r?\n?\s*</texte>\s*$", re.IGNORECASE)

PRESET_GEMINI_MODELS: list[str] = [
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-4-hydrogen",
    "gemini-4-helium",
    "gemini-helium",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
]

PRESET_CLAUDE_MODELS: list[str] = [
    "claude-haiku-5-5",
    "claude-sonnet-5-6",
    "claude-opus-5-6",
    "claude-haiku-4-5",
    "claude-sonnet-4-6",
    "claude-opus-4-6",
]

PRESET_OPENAI_COMPAT_MODELS: list[str] = [
    "mistral-small-latest",
    "llama-3.1-8b-instant",
    "llama-3.3-70b-versatile",
    "qwen/qwen3-32b",
    "gpt-4o-mini",
    "gpt-4o",
    "gpt-4.1-mini",
    "gpt-4.1",
    "llama3.2",
]

OPENAI_COMPAT_PRESETS: dict[str, dict[str, str]] = {
    "mistral": {
        "id": "mistral",
        "label": "Mistral AI",
        "short_label": "Mistral",
        "base_url": "https://api.mistral.ai/v1",
        "fast_model": "mistral-small-latest",
        "reformulate_model": "mistral-small-latest",
        "console_url": "https://console.mistral.ai/api-keys",
        "privacy_note": "Entreprise française (RGPD). Pense à désactiver le partage d'amélioration dans Admin → Privacy.",
    },
    "groq": {
        "id": "groq",
        "label": "Groq",
        "short_label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "fast_model": "llama-3.1-8b-instant",
        "reformulate_model": "llama-3.3-70b-versatile",
        "console_url": "https://console.groq.com/keys",
        "privacy_note": "Gratuit sans carte. N'entraîne pas sur tes textes (option zéro conservation dispo).",
    },
    "openai": {
        "id": "openai",
        "label": "OpenAI",
        "short_label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "fast_model": "gpt-4o-mini",
        "reformulate_model": "gpt-4o",
        "console_url": "https://platform.openai.com/api-keys",
        "privacy_note": "Payant (carte bancaire requise).",
    },
}


def detect_openai_compat_preset(raw_key: str) -> str:
    """Détecte le sous-service compatible OpenAI probable à partir du préfixe de clé."""
    key = (raw_key or "").strip()
    if key.startswith("gsk_"):
        return "groq"
    return ""

PROVIDER_SPECS: dict[str, dict[str, object]] = {
    "gemini": {
        "id": "gemini",
        "label": "Google Gemini",
        "short_label": "Gemini",
        "env_var": "GEMINI_API_KEY",
        "key_help": "Clé récupérable sur Google AI Studio (aistudio.google.com/apikey).",
        "default_fast_model": "gemini-3.5-flash-lite",
        "default_reformulate_model": "gemini-3.6-flash",
        "preset_models": PRESET_GEMINI_MODELS,
    },
    "claude": {
        "id": "claude",
        "label": "Anthropic Claude",
        "short_label": "Claude",
        "env_var": "ANTHROPIC_API_KEY",
        "key_help": "Payant (carte bancaire requise) — clé sur Anthropic Console (console.anthropic.com/settings/keys).",
        "default_fast_model": "claude-haiku-5-5",
        "default_reformulate_model": "claude-sonnet-5-6",
        "preset_models": PRESET_CLAUDE_MODELS,
    },
    "openai_compatible": {
        "id": "openai_compatible",
        "label": "OpenAI / Local",
        "short_label": "OpenAI-compat",
        "env_var": "OPENAI_API_KEY",
        "key_help": "Compatible OpenAI, Mistral, Groq, OpenRouter ou Ollama (clé optionnelle en local).",
        "default_fast_model": "gpt-4o-mini",
        "default_reformulate_model": "gpt-4o",
        "preset_models": PRESET_OPENAI_COMPAT_MODELS,
    },
}

PROVIDER_ORDER: tuple[str, ...] = ("gemini", "claude", "openai_compatible")


@dataclass
class CorrectionResult:
    """Résultat complet d'une requête LLM avec métriques."""

    text: str
    model: str
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    thought_tokens: int = 0
    final_system_prompt: str = ""
    fallback_note: str = ""
    provider: str = ""
    raw_output: str = ""
    trace_id: str = ""
    ttft_ms: int = 0
    key_index: int = 0
    attempts: list[dict[str, object]] = field(default_factory=list)
    routing_decision: str = ""
    used_surgical_patch: bool = False
    surgical_patch_count: int = 0
    style_metrics: dict[str, object] = field(default_factory=dict)
    engine_kind: str = "cloud_llm"  # "cloud_llm" | "local_llm" | "classic_no_ai"


def normalize_provider_id(provider: str) -> str:
    """Normalise un identifiant de fournisseur LLM."""
    raw = (provider or "").strip().lower()
    if raw in ("claude", "anthropic"):
        return "claude"
    if raw in ("openai_compatible", "openai", "ollama", "local", "compat"):
        return "openai_compatible"
    return "gemini"


def get_provider_spec(provider: str) -> dict[str, object]:
    return PROVIDER_SPECS[normalize_provider_id(provider)]


def get_provider_label(provider: str, short: bool = False) -> str:
    spec = get_provider_spec(provider)
    return str(spec["short_label"] if short else spec["label"])


def default_models_for_provider(provider: str) -> tuple[str, str]:
    """Retourne (fast_model, reformulate_model) par défaut pour un fournisseur."""
    spec = get_provider_spec(provider)
    return (str(spec["default_fast_model"]), str(spec["default_reformulate_model"]))


def preset_models_for_provider(provider: str) -> list[str]:
    """Retourne une copie de la liste des modèles préréglés d'un fournisseur."""
    spec = get_provider_spec(provider)
    return list(spec["preset_models"])  # type: ignore[arg-type]


def model_looks_like_provider(model_name: str) -> str:
    """Devine le fournisseur le plus probable d'un nom de modèle (ou chaîne vide)."""
    low = (model_name or "").strip().lower()
    if not low:
        return ""
    if low.startswith("gemini"):
        return "gemini"
    if low.startswith("claude"):
        return "claude"
    if low.startswith(("gpt-", "o1", "o3", "o4", "mistral", "llama", "qwen", "deepseek")):
        return "openai_compatible"
    return ""


def should_skip_text(text: str) -> tuple[bool, str]:
    """Évite les appels API inutiles (texte vide, URL pure, nombres/symboles seuls)."""
    stripped = (text or "").strip()
    if not stripped:
        return (True, "Texte vide")
    if _BARE_URL_RE.match(stripped):
        return (True, "URL seule — rien à corriger")
    alpha_count = sum(1 for ch in stripped if ch.isalpha())
    if alpha_count < 2:
        return (True, "Pas assez de texte à corriger")
    return (False, "")


def strip_outer_code_fence(original: str, output: str) -> str:
    """Retire d'éventuelles balises ``` ajoutées par le modèle si l'original n'en avait pas."""
    orig_stripped = original.strip()
    out_stripped = output.strip()
    if orig_stripped.startswith("```") or not out_stripped.startswith("```"):
        return output
    lines = out_stripped.splitlines()
    if len(lines) >= 3 and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1])
    return output


def strip_wrapper_tags(original: str, output: str) -> str:
    """Retire d'éventuelles balises <texte>...</texte> recopiées par le modèle."""
    orig_low = original.lower()
    cleaned = output
    if "<texte>" not in orig_low and _WRAP_TAG_START_RE.match(cleaned) and _WRAP_TAG_END_RE.search(cleaned):
        cleaned = _WRAP_TAG_START_RE.sub("", cleaned, count=1)
        cleaned = _WRAP_TAG_END_RE.sub("", cleaned, count=1)
    return cleaned


def preserve_surrounding_whitespace(original: str, corrected: str) -> str:
    """Préserve exactement les espaces/sauts de ligne de tête et de fin de la sélection."""
    if not original:
        return corrected
    stripped_orig = original.strip()
    if not stripped_orig:
        return original
    leading_len = len(original) - len(original.lstrip())
    trailing_len = len(original) - len(original.rstrip())
    leading = original[:leading_len]
    trailing = original[len(original) - trailing_len :] if trailing_len > 0 else ""
    return f"{leading}{corrected.strip()}{trailing}"


def finalize_llm_output(
    original_text: str,
    raw_output: str,
    *,
    natural_style_cleanup: bool = True,
) -> str:
    """Nettoie les balises/tics typographiques parasites et préserve les espaces extérieurs."""
    cleaned_input = original_text.strip()
    stripped = strip_wrapper_tags(cleaned_input, raw_output)
    stripped = strip_outer_code_fence(cleaned_input, stripped)
    stripped = clean_llm_typography(cleaned_input, stripped, enabled=natural_style_cleanup)
    return preserve_surrounding_whitespace(original_text, stripped)
