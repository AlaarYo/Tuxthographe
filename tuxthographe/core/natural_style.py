"""Style naturel anti-tics IA, post-nettoyage typographique, métriques & empreinte Few-Shot.

Module 100 % bibliothèque standard (zéro dépendance à `config` ou `telemetry` afin
d'éviter toute importation circulaire). Exécution déterministe < 5 ms.
"""

from __future__ import annotations

import copy
import difflib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from typing import Any

STYLE_FOOTPRINT_MIN_EXAMPLES = 3
STYLE_FOOTPRINT_MAX_EXAMPLES = 5
STYLE_FOOTPRINT_MAX_EXAMPLE_CHARS = 500

# Textes pédagogiques prêts pour l'interface (Mode Simple, zéro jargon développeur)
STYLE_UI_COPY: dict[str, dict[str, str]] = {
    "natural_style": {
        "title": "Style naturel (éviter les tournures IA)",
        "summary": (
            "Privilégie des phrases simples, directes et humaines, et retire les tics "
            "typographiques ajoutés automatiquement quand ils n'étaient pas dans votre texte."
        ),
        "when_on": (
            "Activé (recommandé) : garde votre rythme naturel (mélange de phrases courtes "
            "et longues) et évite les formules toutes faites trop guindées."
        ),
        "when_off": (
            "Désactivé : revient à un style plus classique et soutenu, avec davantage de "
            "formules de rédaction traditionnelles."
        ),
        "apply_prompt_button": "Appliquer le nouveau prompt naturel",
        "custom_prompt_notice": (
            "Vous utilisez un prompt de reformulation personnalisé : il a été conservé tel quel. "
            "Vous pouvez appliquer le nouveau style naturel à tout moment."
        ),
    },
    "surgical_patch": {
        "title": "Correction chirurgicale (textes moyens et longs)",
        "summary": (
            "Ne modifie que les fautes repérées et laisse tout le reste de votre texte "
            "intact au caractère près."
        ),
        "detail": (
            "Sur les textes d'au moins 200 caractères en Correction rapide, seules les "
            "petites corrections nécessaires sont appliquées. Si la réponse est ambiguë "
            "ou incomplète, l'application bascule automatiquement vers la correction "
            "habituelle sans perdre votre texte."
        ),
    },
    "style_footprint": {
        "title": "Empreinte de mon style",
        "summary": (
            "Ajoutez 3 à 5 de vos vrais messages pour que la reformulation reprenne votre "
            "ton et votre rythme, tout en gardant une orthographe irréprochable."
        ),
        "detail": (
            "Vos exemples servent uniquement de modèle de ton : leur contenu n'est jamais "
            "recopié. Vous pouvez aussi ajouter un ancien texte en 1 clic depuis "
            "l'Historique. Contrairement à la Correction chirurgicale (qui ne touche "
            "qu'aux fautes), l'Empreinte de mon style accompagne la reformulation avec "
            "vos propres mots."
        ),
    },
    "style_metrics": {
        "preserved_label": "Style préservé",
        "modified_label": "% modifié",
        "cliches_avoided_label": "Tournures IA évitées",
        "visibility_note": "Affiché uniquement lorsque les options avancées sont activées.",
    },
}


def get_style_ui_copy() -> dict[str, dict[str, str]]:
    """Retourne une copie des textes pédagogiques UI (zéro jargon développeur)."""
    return copy.deepcopy(STYLE_UI_COPY)


# ─── Sanitisation autonome (sans importer telemetry.py) ──────────────────────

_INLINE_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),
    re.compile(r"\bAQ\.[0-9A-Za-z_\-]{16,}\b"),
    re.compile(r"\bgsk_[0-9A-Za-z_\-]{16,}\b"),
    re.compile(r"\bghp_[0-9A-Za-z]{20,}\b"),
    re.compile(r"\bgithub_pat_[0-9A-Za-z_]{20,}\b"),
    re.compile(r"\bdpapi:[A-Za-z0-9+/=]{12,}"),
)


def _mask_inline_secrets(text: str) -> str:
    out = text or ""
    if not out:
        return out
    for pattern in _INLINE_SECRET_PATTERNS:
        out = pattern.sub("[SECRET_MASQUÉ]", out)
    return out


# ─── Détection des clichés & tournures IA en français ────────────────────────

_WORD_LEFT = r"(?<![A-Za-zÀ-ÖØ-öø-ÿ])"
_WORD_RIGHT = r"(?![A-Za-zÀ-ÖØ-öø-ÿ])"


def _fr_phrase_pattern(phrase: str) -> re.Pattern[str]:
    return re.compile(f"{_WORD_LEFT}{phrase}{_WORD_RIGHT}", re.IGNORECASE)


FRENCH_AI_CLICHES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("il convient de", _fr_phrase_pattern(r"il\s+convient\s+de|il\s+convient\s+d['’]")),
    ("il est essentiel de", _fr_phrase_pattern(r"il\s+est\s+essentiel\s+(?:de|d['’]|que)")),
    ("il est crucial de", _fr_phrase_pattern(r"il\s+est\s+crucial\s+(?:de|d['’]|que)")),
    ("il est important de noter", _fr_phrase_pattern(r"il\s+est\s+important\s+de\s+noter")),
    ("il va sans dire", _fr_phrase_pattern(r"il\s+va\s+sans\s+dire")),
    ("en somme", _fr_phrase_pattern(r"en\s+somme")),
    ("en outre", _fr_phrase_pattern(r"en\s+outre")),
    ("de surcroît", _fr_phrase_pattern(r"de\s+surcro[îi]t")),
    ("par conséquent", _fr_phrase_pattern(r"par\s+cons[ée]quent")),
    ("force est de constater", _fr_phrase_pattern(r"force\s+est\s+de\s+constater")),
    ("dans le paysage de", _fr_phrase_pattern(r"dans\s+le\s+paysage\s+(?:de|du|des|d['’])")),
    ("dans un monde où", _fr_phrase_pattern(r"dans\s+un\s+monde\s+o[ùu]")),
    ("rôle crucial", _fr_phrase_pattern(r"r[ôo]le\s+crucial")),
    ("incontournable", _fr_phrase_pattern(r"incontournables?")),
    ("primordial", _fr_phrase_pattern(r"primordia(?:l|le|ls|les|ux)")),
    ("à l'ère de", _fr_phrase_pattern(r"[àa]\s+l['’][èe]re\s+(?:de|du|des|d['’])")),
    ("plonger dans", _fr_phrase_pattern(r"plonger\s+dans")),
    ("explorer les nuances", _fr_phrase_pattern(r"explorer\s+les\s+nuances")),
    ("véritablement", _fr_phrase_pattern(r"v[ée]ritablement")),
    ("remarquablement", _fr_phrase_pattern(r"remarquablement")),
    ("s'avère être", _fr_phrase_pattern(r"s['’]av[èe]re\s+[êe]tre")),
    ("mettre en lumière", _fr_phrase_pattern(r"met(?:tre|tant|tent)?\s+en\s+lumi[èe]re")),
    ("tapisserie", _fr_phrase_pattern(r"tapisserie")),
    ("en guise de conclusion", _fr_phrase_pattern(r"en\s+guise\s+de\s+conclusion")),
    ("n'hésitez pas à me faire savoir", _fr_phrase_pattern(r"n['’]h[ée]sitez\s+pas\s+[àa]\s+me\s+faire\s+savoir")),
    ("je reste à votre entière disposition", _fr_phrase_pattern(r"je\s+reste\s+[àa]\s+votre\s+enti[èe]re\s+disposition")),
)


def detect_ai_cliches(text: str) -> list[str]:
    """Détecte les clichés / tournures IA français présents dans un texte (sans doublons)."""
    if not text:
        return []
    found: list[str] = []
    for label, pattern in FRENCH_AI_CLICHES:
        if pattern.search(text):
            found.append(label)
    return found


# ─── Post-nettoyage typographique déterministe ───────────────────────────────

_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```")
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_URL_RE = re.compile(r"https?://[^\s<>)\]]+")
_BARE_URL_ONLY_RE = re.compile(r"^(https?://|www\.)\S+$", re.IGNORECASE)

_MD_HEADING_LINE_RE = re.compile(r"^[ \t]*#{1,6}[ \t]+", re.MULTILINE)
_MD_BOLD_STAR_RE = re.compile(r"\*\*([^*\n]+?)\*\*")
_MD_BOLD_UNDER_RE = re.compile(r"__([^\n_]+?)__")
_LIST_LINE_RE = re.compile(r"^[ \t]*(?:[-*•]|\d+[.)])[ \t]+")
_BULLET_LINE_RE = re.compile(r"^[ \t]*[-*•][ \t]+")
_EN_DASH_SPACED_RE = re.compile(r"[ \t]+–[ \t]+")
_EM_DASH_PAIR_RE = re.compile(r"[ \t]*—[ \t]*([^—\n]{2,140}?)[ \t]*—[ \t]*")
_EM_DASH_LINE_START_RE = re.compile(r"^([ \t]*)—[ \t]+", re.MULTILINE)
_EM_DASH_BEFORE_PUNCT_RE = re.compile(r"[ \t]*—[ \t]*(?=[.,;:!?)\]])")
_EM_DASH_AFTER_PUNCT_RE = re.compile(r"(?<=[,;:(\[])[ \t]*—[ \t]*")
_EM_DASH_SPACED_RE = re.compile(r"[ \t]+—[ \t]+")
_EM_DASH_WORD_JOIN_RE = re.compile(r"(?<=\w)—(?=\w)")
_MULTI_SPACES_RE = re.compile(r"(?<=\S)[ \t]{2,}(?=\S)")
_SPACE_BEFORE_COMMA_RE = re.compile(r"[ \t]+,")
_DOUBLE_COMMA_RE = re.compile(r",[ \t]*,+")
_COMMA_BEFORE_END_PUNCT_RE = re.compile(r",[ \t]*([.!?;:])")


def _looks_like_valid_json(text: str) -> bool:
    stripped = (text or "").strip()
    if not stripped or stripped[0] not in "[{":
        return False
    try:
        json.loads(stripped)
        return True
    except Exception:
        return False


def _protect_spans(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Protège les blocs de code, spans inline `code` et URLs avant nettoyage."""
    placeholders: list[tuple[str, str]] = []

    def _stash(match: re.Match[str]) -> str:
        token = f"\x00TUXPROT{len(placeholders)}\x00"
        placeholders.append((token, match.group(0)))
        return token

    protected = _FENCED_CODE_RE.sub(_stash, text)
    protected = _INLINE_CODE_RE.sub(_stash, protected)
    protected = _URL_RE.sub(_stash, protected)
    return protected, placeholders


def _restore_spans(text: str, placeholders: list[tuple[str, str]]) -> str:
    out = text
    for token, original_chunk in reversed(placeholders):
        out = out.replace(token, original_chunk)
    return out


def _strip_wrapping_quotes_if_added(orig_text: str, candidate: str) -> str:
    orig_s = orig_text.strip()
    cand_s = candidate.strip()
    if len(cand_s) < 2:
        return candidate
    orig_starts_q = orig_s[:1] in ('"', "«", "“")
    orig_ends_q = orig_s[-1:] in ('"', "»", "”")
    if orig_starts_q or orig_ends_q:
        return candidate

    pairs = (('"', '"'), ("«", "»"), ("“", "”"))
    for left, right in pairs:
        if cand_s.startswith(left) and cand_s.endswith(right):
            inner = cand_s[len(left) : -len(right)]
            if left == right:
                if left not in inner:
                    return inner.strip()
            else:
                if left not in inner and right not in inner:
                    return inner.strip()
    return candidate


def _flatten_unrequested_bullets(orig_text: str, candidate: str, *, orig_check_text: str | None = None) -> str:
    check_src = orig_text if orig_check_text is None else orig_check_text
    orig_lines = check_src.splitlines()
    if any(_LIST_LINE_RE.match(ln) for ln in orig_lines):
        return candidate
    lines = candidate.splitlines()
    bullet_indices = [i for i, ln in enumerate(lines) if _BULLET_LINE_RE.match(ln)]
    if len(bullet_indices) < 2:
        return candidate

    cleaned_lines: list[str] = []
    for ln in lines:
        if _BULLET_LINE_RE.match(ln):
            cleaned_lines.append(_BULLET_LINE_RE.sub("", ln, count=1).strip())
        else:
            cleaned_lines.append(ln)

    orig_is_single_line = "\n" not in orig_text.strip()
    if orig_is_single_line:
        # Regroupe les puces non demandées en prose fluide
        intro_parts: list[str] = []
        bullet_parts: list[str] = []
        outro_parts: list[str] = []
        first_b = bullet_indices[0]
        last_b = bullet_indices[-1]
        for idx, ln in enumerate(cleaned_lines):
            s = ln.strip()
            if not s:
                continue
            if idx < first_b:
                intro_parts.append(s)
            elif idx in bullet_indices:
                cleaned_item = s.rstrip(".;,").strip()
                if cleaned_item:
                    bullet_parts.append(cleaned_item)
            elif idx > last_b:
                outro_parts.append(s)
            else:
                cleaned_item = s.rstrip(".;,").strip()
                if cleaned_item:
                    bullet_parts.append(cleaned_item)
        joined_bullets = ", ".join(p[0].lower() + p[1:] if len(p) > 1 and p[0].isupper() and not p[:2].isupper() else p for p in bullet_parts)
        pieces: list[str] = []
        if intro_parts:
            intro = " ".join(intro_parts).rstrip()
            pieces.append(intro)
        if joined_bullets:
            if pieces and pieces[-1].endswith(":"):
                pieces[-1] = f"{pieces[-1]} {joined_bullets}."
            elif pieces:
                pieces.append(f"{joined_bullets}.")
            else:
                first_char = joined_bullets[0].upper() + joined_bullets[1:]
                pieces.append(f"{first_char}.")
        if outro_parts:
            pieces.append(" ".join(outro_parts))
        return " ".join(pieces)

    return "\n".join(cleaned_lines)


def _normalize_em_dash(text: str) -> str:
    out = _EM_DASH_LINE_START_RE.sub(r"\1- ", text)

    def _pair_repl(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        start = match.start()
        end = match.end()
        prev_ch = out[start - 1] if start > 0 else ""
        next_ch = out[end] if end < len(out) else ""
        prefix = "" if (not prev_ch or prev_ch in "\r\n,;:([") else ", "
        if prev_ch in (" ", "\t"):
            prefix = ", "
        suffix = "" if (not next_ch or next_ch in "\r\n.,;:!?)]") else ", "
        return f"{prefix}{inner}{suffix}"

    out = _EM_DASH_PAIR_RE.sub(_pair_repl, out)
    out = _EM_DASH_BEFORE_PUNCT_RE.sub("", out)
    out = _EM_DASH_AFTER_PUNCT_RE.sub(" ", out)
    out = _EM_DASH_SPACED_RE.sub(", ", out)
    out = _EM_DASH_WORD_JOIN_RE.sub(" - ", out)
    out = out.replace("—", "-")
    return out


def clean_llm_typography(
    original_text: str,
    candidate_text: str,
    *,
    enabled: bool = True,
    normalize_apostrophes: bool = False,
) -> str:
    """Nettoie les tics typographiques ajoutés par les LLMs uniquement s'ils étaient absents de l'original.

    Préserve strictement : blocs de code, spans inline, URLs, #hashtags, plages 2020–2025,
    identifiants `__init__`, et toute typographie (`—`, `**gras**`, listes) voulue par l'auteur.
    """
    if not enabled or not candidate_text:
        return candidate_text
    if _looks_like_valid_json(candidate_text):
        return candidate_text

    orig = original_text or ""
    orig_noprot, _ = _protect_spans(orig)
    out = candidate_text

    # 1. Guillemets enveloppants parasites (exécuté avant masquage pour préserver les sentinelles)
    out = _strip_wrapping_quotes_if_added(orig, out)

    # Protection stricte du code et des URLs dans le candidat
    out, placeholders = _protect_spans(out)

    # 2. Titres Markdown non demandés (ne touche jamais aux #hashtags)
    if not _MD_HEADING_LINE_RE.search(orig_noprot):
        out = _MD_HEADING_LINE_RE.sub("", out)

    # 3. Gras Markdown non demandé
    if "**" not in orig_noprot and "**" in out:
        out = _MD_BOLD_STAR_RE.sub(r"\1", out)
    if "__" not in orig_noprot and "__" in out:
        def _unwrap_double_under(match: re.Match[str]) -> str:
            inner = match.group(1)
            # Préserve les identifiants techniques sans espace (__init__, __main__)
            return inner if " " in inner else match.group(0)

        out = _MD_BOLD_UNDER_RE.sub(_unwrap_double_under, out)

    # 4. Listes à puces non demandées
    out = _flatten_unrequested_bullets(orig, out, orig_check_text=orig_noprot)

    # 5. Tirets cadratins — et demi-cadratins espacés – absents de l'original
    if "—" not in orig_noprot and "—" in out:
        out = _normalize_em_dash(out)
    if "–" not in orig_noprot and "–" in out:
        out = _EN_DASH_SPACED_RE.sub(", ", out)

    # 6. Apostrophe typographique ’ -> ' uniquement si explicitement demandé (conservée par défaut selon Q2.6)
    if normalize_apostrophes and "'" in orig_noprot and "’" not in orig_noprot and "’" in out:
        out = out.replace("’", "'")

    # 7. Micro-nettoyage ponctuation/espaces intra-ligne
    out = _SPACE_BEFORE_COMMA_RE.sub(",", out)
    out = _DOUBLE_COMMA_RE.sub(",", out)
    out = _COMMA_BEFORE_END_PUNCT_RE.sub(r"\1", out)
    out = _MULTI_SPACES_RE.sub(" ", out)

    return _restore_spans(out, placeholders)


def detect_added_typographic_tics(original_text: str, output_text: str) -> list[str]:
    """Détecte les tics typographiques ajoutés par un LLM par rapport à l'original."""
    orig = original_text or ""
    out = output_text or ""
    if not out:
        return []
    orig_noprot, _ = _protect_spans(orig)
    out_noprot, _ = _protect_spans(out)
    tics: list[str] = []
    if "—" not in orig_noprot and "—" in out_noprot:
        tics.append("em_dash")
    if "–" not in orig_noprot and _EN_DASH_SPACED_RE.search(out_noprot):
        tics.append("en_dash_spaced")
    if "**" not in orig_noprot and _MD_BOLD_STAR_RE.search(out_noprot):
        tics.append("markdown_bold")
    if not _MD_HEADING_LINE_RE.search(orig_noprot) and _MD_HEADING_LINE_RE.search(out_noprot):
        tics.append("markdown_heading")
    orig_has_list = any(_LIST_LINE_RE.match(ln) for ln in orig_noprot.splitlines())
    if not orig_has_list and sum(1 for ln in out_noprot.splitlines() if _BULLET_LINE_RE.match(ln)) >= 2:
        tics.append("unrequested_bullets")
    return tics


# ─── Métriques objectives de style naturel (burstiness, distance, clichés) ───

_ABBREV_DOT_RE = re.compile(r"\b(?:M|Mme|Mlle|Dr|Pr|etc|ex|cf|av|bd|st|ste|n°)\.", re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+|\r?\n+")
_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]+(?:['’\-][A-Za-zÀ-ÖØ-öø-ÿ0-9]+)*")


def _sentence_word_lengths(text: str) -> list[int]:
    if not (text or "").strip():
        return []
    masked = _ABBREV_DOT_RE.sub(lambda m: m.group(0)[:-1] + "\u2024", text.strip())
    lengths: list[int] = []
    for seg in _SENTENCE_SPLIT_RE.split(masked):
        words = _WORD_RE.findall(seg)
        if words:
            lengths.append(len(words))
    return lengths


def _std_dev(values: list[int]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    return math.sqrt(variance)


@dataclass
class StyleMetrics:
    """Mesures objectives légères (< 1 ms) de préservation du style humain."""

    edit_distance_ratio: float = 0.0
    edit_percent: float = 0.0
    word_change_ratio: float = 0.0
    orig_sentence_lengths: list[int] = field(default_factory=list)
    out_sentence_lengths: list[int] = field(default_factory=list)
    orig_burstiness: float = 0.0
    out_burstiness: float = 0.0
    burstiness_delta: float = 0.0
    burstiness_preserved: bool = True
    orig_cliches: list[str] = field(default_factory=list)
    out_cliches: list[str] = field(default_factory=list)
    added_cliches: list[str] = field(default_factory=list)
    added_typographic_tics: list[str] = field(default_factory=list)
    preservation_score: float = 100.0
    summary_badge: str = "Aucun changement"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_style_metrics(original_text: str, output_text: str) -> StyleMetrics:
    """Calcule distance d'édition, burstiness, clichés IA et score de préservation."""
    orig = original_text or ""
    out = output_text or ""
    if orig == out:
        orig_lens = _sentence_word_lengths(orig)
        orig_b = round(_std_dev(orig_lens), 2)
        orig_c = detect_ai_cliches(orig)
        return StyleMetrics(
            orig_sentence_lengths=orig_lens,
            out_sentence_lengths=list(orig_lens),
            orig_burstiness=orig_b,
            out_burstiness=orig_b,
            burstiness_preserved=True,
            orig_cliches=orig_c,
            out_cliches=list(orig_c),
            preservation_score=100.0,
            summary_badge="Aucun changement",
        )

    char_sim = difflib.SequenceMatcher(None, orig, out).ratio()
    edit_ratio = max(0.0, min(1.0, 1.0 - char_sim))
    edit_pct = round(edit_ratio * 100.0, 1)

    orig_words = _WORD_RE.findall(orig.lower())
    out_words = _WORD_RE.findall(out.lower())
    if orig_words or out_words:
        word_sim = difflib.SequenceMatcher(None, orig_words, out_words).ratio()
        word_change_ratio = round(max(0.0, min(1.0, 1.0 - word_sim)), 3)
    else:
        word_change_ratio = 0.0

    orig_lens = _sentence_word_lengths(orig)
    out_lens = _sentence_word_lengths(out)
    orig_b = round(_std_dev(orig_lens), 2)
    out_b = round(_std_dev(out_lens), 2)
    b_delta = round(out_b - orig_b, 2)
    # Considéré préservé s'il y a < 2 phrases ou si la variance ne s'est pas effondrée (> 55 %)
    if orig_b < 0.5 or len(orig_lens) < 2:
        b_preserved = True
    else:
        b_preserved = out_b >= (orig_b * 0.45)

    orig_cliches = detect_ai_cliches(orig)
    out_cliches = detect_ai_cliches(out)
    orig_cliche_set = set(orig_cliches)
    added_cliches = [c for c in out_cliches if c not in orig_cliche_set]
    added_tics = detect_added_typographic_tics(orig, out)

    penalty = (edit_pct * 0.65) + (len(added_cliches) * 14.0) + (len(added_tics) * 10.0)
    if not b_preserved:
        penalty += 12.0
    score = round(max(0.0, min(100.0, 100.0 - penalty)), 1)

    pct_label = f"{int(round(edit_pct))} %"
    if added_cliches or added_tics:
        badge = f"Tournures détectées · {pct_label} modifié"
    elif score >= 80.0:
        badge = f"Style préservé · {pct_label} modifié"
    else:
        badge = f"Réécriture marquée · {pct_label} modifié"

    return StyleMetrics(
        edit_distance_ratio=round(edit_ratio, 4),
        edit_percent=edit_pct,
        word_change_ratio=word_change_ratio,
        orig_sentence_lengths=orig_lens,
        out_sentence_lengths=out_lens,
        orig_burstiness=orig_b,
        out_burstiness=out_b,
        burstiness_delta=b_delta,
        burstiness_preserved=b_preserved,
        orig_cliches=orig_cliches,
        out_cliches=out_cliches,
        added_cliches=added_cliches,
        added_typographic_tics=added_tics,
        preservation_score=score,
        summary_badge=badge,
    )


# ─── Voie B : Empreinte de mon style (Few-Shot personnel 3–5 exemples) ──────

_XML_TEXT_TAG_RE = re.compile(r"</?\s*texte\b[^>]*>", re.IGNORECASE)


def sanitize_style_examples(
    raw_examples: Any,
    max_examples: int = STYLE_FOOTPRINT_MAX_EXAMPLES,
    max_chars: int = STYLE_FOOTPRINT_MAX_EXAMPLE_CHARS,
) -> list[str]:
    """Nettoie, masque les secrets, tronque, dédoublonne et plafonne les exemples Few-Shot."""
    if not isinstance(raw_examples, (list, tuple)):
        return []
    limit = max(0, int(max_examples))
    char_limit = max(40, int(max_chars))
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw_examples:
        text = str(item or "")
        text = _XML_TEXT_TAG_RE.sub("", text)
        text = _mask_inline_secrets(text)
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue
        if len(text) > char_limit:
            cut = text[:char_limit].rsplit(" ", 1)[0].strip()
            text = (cut if len(cut) >= char_limit // 2 else text[:char_limit]).rstrip() + "…"
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(text)
        if len(cleaned) >= limit:
            break
    return cleaned


def extract_style_example_from_history(entry_or_text: Any) -> str:
    """Extrait un exemple d'écriture original depuis une HistoryEntry, un dict ou un str.

    Retourne une chaîne vide si le texte est vide, une URL pure ou trop court (< 15 car. / < 3 mots).
    """
    if isinstance(entry_or_text, str):
        raw = entry_or_text
    elif isinstance(entry_or_text, dict):
        raw = str(entry_or_text.get("original_text", "") or "")
    else:
        raw = str(getattr(entry_or_text, "original_text", "") or "")

    raw = _XML_TEXT_TAG_RE.sub("", raw).strip()
    if not raw or _BARE_URL_ONLY_RE.match(raw):
        return ""
    if len(raw) < 15 or len(_WORD_RE.findall(raw)) < 3:
        return ""
    sanitized = sanitize_style_examples([raw], max_examples=1)
    return sanitized[0] if sanitized else ""


def build_style_footprint_instruction(examples: list[str]) -> str:
    """Construit le bloc Few-Shot personnel injecté en mode Reformulation."""
    cleaned = sanitize_style_examples(examples)
    if not cleaned:
        return ""
    lines = [
        "Empreinte de style de l'auteur — imite le ton, le rythme de phrases et le niveau de "
        "vocabulaire des exemples authentiques ci-dessous, SANS jamais recopier leur contenu, "
        "tout en garantissant une orthographe et une grammaire irréprochables :"
    ]
    for idx, sample in enumerate(cleaned, start=1):
        lines.append(f"{idx}. « {sample} »")
    return "\n".join(lines)
