"""Batterie de tests algorithmique sur corpus français — Style naturel & Voie A Patch JSON.

100 % hors-ligne, zéro modèle PyTorch lourd, exécution < 5 ms/texte.
Usage CLI :
    python tests/benchmark_natural_style.py
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Permet l'exécution directe via `python tests/benchmark_natural_style.py`
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tuxthographe.core.natural_style import (  # noqa: E402
    analyze_style_metrics,
    clean_llm_typography,
)
from tuxthographe.core.surgical_patch import (  # noqa: E402
    apply_surgical_patches,
    parse_surgical_patches,
)


@dataclass(frozen=True)
class StyleCorpusItem:
    id: str
    category: str
    original: str
    v04_slop_output: str
    v05_natural_output: str
    expect_preserve_tokens: tuple[str, ...] = ()
    expect_removed_tokens: tuple[str, ...] = ()


STYLE_CORPUS: tuple[StyleCorpusItem, ...] = (
    StyleCorpusItem(
        id="chat_discord_1",
        category="chat",
        original="tkt jsp si je peut venir ce soir mais je te dis vite mdr",
        v04_slop_output="\"Ne t'inquiète pas — je ne sais pas si je peux venir ce soir — mais je te le dirai rapidement.\"",
        v05_natural_output="tkt jsp si je peux venir ce soir mais je te dis vite mdr",
        expect_preserve_tokens=("tkt", "jsp", "mdr"),
        expect_removed_tokens=("—",),
    ),
    StyleCorpusItem(
        id="chat_discord_2",
        category="chat",
        original="g vu le bug sur `config.py` et https://example.org/doc jv regarder demain",
        v04_slop_output="J'ai vu le bug sur **config.py** — à savoir `config.py` — et https://example.org/doc ; par conséquent, je vais regarder demain.",
        v05_natural_output="J'ai vu le bug sur `config.py` et https://example.org/doc, je vais regarder demain.",
        expect_preserve_tokens=("`config.py`", "https://example.org/doc"),
        expect_removed_tokens=("**", "—"),
    ),
    StyleCorpusItem(
        id="mail_pro_retour3",
        category="mail_pro",
        original=(
            "Bonjour Marc, je vous ecris pour savoir si on peut decaler la reunion de jeudi a vendredi matin. "
            "J'ai un imprevu perso. Merci d'avance, bonne journee !"
        ),
        v04_slop_output=(
            "Bonjour Marc,\n"
            "### Objet de ma demande\n"
            "Il convient de noter que, dans le paysage de notre collaboration actuelle, il est essentiel de reporter "
            "la réunion de jeudi à vendredi matin — en raison d'un **imprévu personnel**. "
            "En somme, je reste à votre entière disposition. N'hésitez pas à me faire savoir."
        ),
        v05_natural_output=(
            "Bonjour Marc,\n"
            "Je vous écris pour savoir si on peut décaler la réunion de jeudi à vendredi matin. "
            "J'ai un imprévu perso. Merci d'avance, bonne journée !"
        ),
        expect_removed_tokens=("—", "**", "###"),
    ),
    StyleCorpusItem(
        id="mail_pro_bullets",
        category="mail_pro",
        original=(
            "Salut Claire, pour le lancement il faut verifier trois choses avant lundi : la page d'accueil, "
            "les tarifs et l'envoi des invites. Dis moi si tu peut gerer la page."
        ),
        v04_slop_output=(
            "Salut Claire,\n"
            "Il est crucial de vérifier les éléments suivants :\n"
            "- La page d'accueil\n"
            "- Les tarifs\n"
            "- L'envoi des invitations\n"
            "En outre, dis-moi si tu peux gérer la page."
        ),
        v05_natural_output=(
            "Salut Claire, pour le lancement il faut vérifier trois choses avant lundi : la page d'accueil, "
            "les tarifs et l'envoi des invitations. Dis-moi si tu peux gérer la page."
        ),
    ),
    StyleCorpusItem(
        id="mail_pro_court",
        category="mail_pro",
        original="Merci pour votre retour rapide. On valide cette version ? Tenez-moi au courant.",
        v04_slop_output="Je vous remercie véritablement pour votre retour remarquablement rapide. Force est de constater que nous validons cette version — n'hésitez pas à me faire savoir.",
        v05_natural_output="Merci pour votre retour rapide. On valide cette version ? Tenez-moi au courant.",
        expect_removed_tokens=("—",),
    ),
    StyleCorpusItem(
        id="long_note_1",
        category="long",
        original=(
            "Hier on a fait un long point sur la nouvelle version du site et tout le monde etait d'accord pour simplifier le menu. "
            "C'est mieux. Les utilisateurs se perdait dans les sous-menus depuis plusieurs mois, surtout sur telephone ou les boutons etait trop petit. "
            "On va garder quatre entrees principales bien claires et deplacer les options techniques dans un coin discret. "
            "Si tout se passe bien, la mise en ligne aura lieu mardi."
        ),
        v04_slop_output=(
            "Hier, dans le paysage de notre refonte numérique, il est important de noter que l'équipe a convenu de simplifier le menu. "
            "En outre, force est de constater que les utilisateurs rencontraient des difficultés majeures sur mobile. "
            "Par conséquent, nous mettons en lumière une approche incontournable reposant sur quatre entrées primordiales. "
            "En guise de conclusion, le déploiement s'avère être prévu pour mardi."
        ),
        v05_natural_output=(
            "Hier on a fait un long point sur la nouvelle version du site et tout le monde était d'accord pour simplifier le menu. "
            "C'est mieux. Les utilisateurs se perdaient dans les sous-menus depuis plusieurs mois, surtout sur téléphone où les boutons étaient trop petits. "
            "On va garder quatre entrées principales bien claires et déplacer les options techniques dans un coin discret. "
            "Si tout se passe bien, la mise en ligne aura lieu mardi."
        ),
    ),
    StyleCorpusItem(
        id="long_forum_2",
        category="forum",
        original=(
            "Franchement j'ai tester la derniere mise a jour pendant deux heures. "
            "Ca tourne bien. Au debut j'avais un bug bizarre sur Wayland quand je fermais la fenetre, "
            "mais apres avoir remis le bon raccourci tout a fonctionne du premier coup sans ralentissement."
        ),
        v04_slop_output=(
            "Il convient de souligner que cette mise à jour joue un rôle crucial — une véritable tapisserie d'améliorations. "
            "En somme, après exploration des nuances techniques sur Wayland, l'expérience s'avère être incontournable."
        ),
        v05_natural_output=(
            "Franchement j'ai testé la dernière mise à jour pendant deux heures. "
            "Ça tourne bien. Au début j'avais un bug bizarre sur Wayland quand je fermais la fenêtre, "
            "mais après avoir remis le bon raccourci tout a fonctionné du premier coup sans ralentissement."
        ),
        expect_removed_tokens=("—",),
    ),
    StyleCorpusItem(
        id="typo_volontaire_1",
        category="typo_guard",
        original="Le résultat — même surprenant — est **très clair** dans `main.py` (__init__) pour 2020–2025.",
        v04_slop_output="Le résultat — même surprenant — est **très clair** dans `main.py` (__init__) pour 2020–2025.",
        v05_natural_output="Le résultat — même surprenant — est **très clair** dans `main.py` (__init__) pour 2020–2025.",
        expect_preserve_tokens=("—", "**très clair**", "`main.py`", "__init__", "2020–2025"),
    ),
    StyleCorpusItem(
        id="typo_volontaire_liste",
        category="typo_guard",
        original="Liste des tâches :\n- Corriger #urgent\n- Tester https://tux.local/app\n- Valider __init__",
        v04_slop_output="Liste des tâches :\n- Corriger #urgent\n- Tester https://tux.local/app\n- Valider __init__",
        v05_natural_output="Liste des tâches :\n- Corriger #urgent\n- Tester https://tux.local/app\n- Valider __init__",
        expect_preserve_tokens=("- Corriger #urgent", "https://tux.local/app", "__init__"),
    ),
    StyleCorpusItem(
        id="typo_apostrophe_droite",
        category="typo_guard",
        original="J'arrive demain et j'apporte l'ordi pour qu'on regarde ensemble.",
        v04_slop_output="J’arrive demain et j’apporte l’ordi pour qu’on regarde ensemble.",
        v05_natural_output="J'arrive demain et j'apporte l'ordi pour qu'on regarde ensemble.",
        expect_removed_tokens=("’",),
        expect_preserve_tokens=("J'arrive", "l'ordi"),
    ),
)


@dataclass(frozen=True)
class SurgicalCorpusItem:
    id: str
    model_profile: str
    original: str
    raw_llm_json: str
    expected_text: str
    expect_patch_ok: bool
    expected_applied_count: int = 0


SURGICAL_CORPUS: tuple[SurgicalCorpusItem, ...] = (
    SurgicalCorpusItem(
        id="valid_multi_edits",
        model_profile="flash-lite",
        original=(
            "Bonjour a toute l'equipe, merci pour votre aide hier soir pendant la mise en production. "
            "Les tests ont bien tourner mais j'ai remarquer deux petit problemes sur l'affichage des boutons "
            "quand l'ecran est reduit. Je corrige ca avant midi et je vous envoi un message."
        ),
        raw_llm_json=json.dumps(
            [
                {"find": "Bonjour a toute l'equipe", "replace": "Bonjour à toute l'équipe"},
                {"find": "ont bien tourner", "replace": "ont bien tourné"},
                {"find": "j'ai remarquer deux petit problemes", "replace": "j'ai remarqué deux petits problèmes"},
                {"find": "l'ecran est reduit", "replace": "l'écran est réduit"},
                {"find": "je corrige ca".replace("je", "Je"), "replace": "Je corrige ça"},
                {"find": "je vous envoi", "replace": "je vous envoie"},
            ],
            ensure_ascii=False,
        ),
        expected_text=(
            "Bonjour à toute l'équipe, merci pour votre aide hier soir pendant la mise en production. "
            "Les tests ont bien tourné mais j'ai remarqué deux petits problèmes sur l'affichage des boutons "
            "quand l'écran est réduit. Je corrige ça avant midi et je vous envoie un message."
        ),
        expect_patch_ok=True,
        expected_applied_count=6,
    ),
    SurgicalCorpusItem(
        id="valid_fenced_json",
        model_profile="haiku",
        original=(
            "Nous avons valider le nouveau planning avec le client ce matin et tout le monde semble content "
            "de la direction prise. Il reste juste a confirmer la date exacte de livraison pour le mois prochain "
            "afin que chacun puisse s'organiser tranquillement."
        ),
        raw_llm_json=(
            "```json\n"
            '[{"find": "avons valider", "replace": "avons validé"}, '
            '{"find": "reste juste a confirmer", "replace": "reste juste à confirmer"}]\n'
            "```"
        ),
        expected_text=(
            "Nous avons validé le nouveau planning avec le client ce matin et tout le monde semble content "
            "de la direction prise. Il reste juste à confirmer la date exacte de livraison pour le mois prochain "
            "afin que chacun puisse s'organiser tranquillement."
        ),
        expect_patch_ok=True,
        expected_applied_count=2,
    ),
    SurgicalCorpusItem(
        id="valid_object_wrapper",
        model_profile="local-slm",
        original=(
            "Ce document resume les principaux choix techniques retenus pour la version suivante du logiciel. "
            "L'objectif principal reste la simplicite d'utilisation et la fiabilite sur tous les ordinateurs, "
            "sans jamais compromettre la confidentialite des donnees."
        ),
        raw_llm_json=json.dumps(
            {
                "edits": [
                    {"find": "resume", "replace": "résume"},
                    {"find": "simplicite", "replace": "simplicité"},
                    {"find": "fiabilite", "replace": "fiabilité"},
                    {"find": "confidentialite des donnees", "replace": "confidentialité des données"},
                ]
            },
            ensure_ascii=False,
        ),
        expected_text=(
            "Ce document résume les principaux choix techniques retenus pour la version suivante du logiciel. "
            "L'objectif principal reste la simplicité d'utilisation et la fiabilité sur tous les ordinateurs, "
            "sans jamais compromettre la confidentialité des données."
        ),
        expect_patch_ok=True,
        expected_applied_count=4,
    ),
    SurgicalCorpusItem(
        id="valid_no_errors_empty_array",
        model_profile="flash-lite",
        original=(
            "Ce texte est déjà parfaitement écrit. Aucune faute d'orthographe, aucun accord bancal et une "
            "ponctuation équilibrée du début jusqu'à la fin. Il doit être renvoyé strictement à l'identique "
            "sans aucune retouche superflue."
        ),
        raw_llm_json="[]",
        expected_text=(
            "Ce texte est déjà parfaitement écrit. Aucune faute d'orthographe, aucun accord bancal et une "
            "ponctuation équilibrée du début jusqu'à la fin. Il doit être renvoyé strictement à l'identique "
            "sans aucune retouche superflue."
        ),
        expect_patch_ok=True,
        expected_applied_count=0,
    ),
    SurgicalCorpusItem(
        id="disambiguated_multiple_occurrence",
        model_profile="haiku",
        original=(
            "Le chat est sur le tapis et un autre chat est dans le jardin. "
            "Je crois que les enfants aiment beaucoup jouer dehors quand il fait beau et que le soleil "
            "chauffe la terrasse toute la matinée sans aucun nuage à l'horizon."
        ),
        raw_llm_json='[{"find": "est", "replace": "dort", "occurrence": 2}]',
        expected_text=(
            "Le chat est sur le tapis et un autre chat dort dans le jardin. "
            "Je crois que les enfants aiment beaucoup jouer dehors quand il fait beau et que le soleil "
            "chauffe la terrasse toute la matinée sans aucun nuage à l'horizon."
        ),
        expect_patch_ok=True,
        expected_applied_count=1,
    ),
    SurgicalCorpusItem(
        id="ambiguous_multiple_fallback",
        model_profile="local-slm",
        original=(
            "Il a dit bonjour et elle a dit bonjour aussi. "
            "Puis toute la salle a souri et nous avons commencé la réunion à l'heure prévue, "
            "avec un ordre du jour très simple qui permettait d'avancer vite sans rien oublier d'essentiel."
        ),
        raw_llm_json='[{"find": "bonjour", "replace": "bonsoir"}]',
        expected_text="",
        expect_patch_ok=False,
    ),
    SurgicalCorpusItem(
        id="truncated_json_fallback",
        model_profile="local-slm",
        original=(
            "Voici un message assez long contenant quelques petites fautes comme je vais allez au bureau demain "
            "pour recuperer les dossiers importants avant le depart en deplacement et verifier que tout est pret "
            "pour la presentation de lundi matin."
        ),
        raw_llm_json='[{"find": "je vais allez", "replace": "je vais aller"',
        expected_text="",
        expect_patch_ok=False,
    ),
    SurgicalCorpusItem(
        id="find_not_found_fallback",
        model_profile="local-slm",
        original=(
            "Merci pour le fichier envoyé hier soir, je l'ai parcouru attentivement ce matin et j'ai noté "
            "trois points à éclaircir avant la validation finale avec les responsables du projet cette semaine."
        ),
        raw_llm_json='[{"find": "ficher envoyer", "replace": "fichier envoyé"}]',
        expected_text="",
        expect_patch_ok=False,
    ),
    SurgicalCorpusItem(
        id="overlapping_patches_fallback",
        model_profile="local-slm",
        original=(
            "Les nouvelle regles de gestion seront appliquees des lundi matin dans l'ensemble des equipes "
            "afin d'eviter les doublons et de faciliter le suivi quotidien des demandes clients les plus urgentes."
        ),
        raw_llm_json=json.dumps(
            [
                {"find": "nouvelle regles", "replace": "nouvelles règles"},
                {"find": "regles de gestion", "replace": "règles de gestion"},
            ],
            ensure_ascii=False,
        ),
        expected_text="",
        expect_patch_ok=False,
    ),
)


def run_benchmark() -> dict[str, Any]:
    """Exécute la batterie de tests corpus français et retourne les métriques agrégées."""
    t_start = time.perf_counter()

    style_rows: list[dict[str, Any]] = []
    v04_cliches_total = 0
    v05_cliches_total = 0
    cleaned_tics_removed = 0
    preserve_failures: list[str] = []
    removal_failures: list[str] = []
    v04_edit_pcts: list[float] = []
    v05_edit_pcts: list[float] = []
    v04_burst_preserved = 0
    v05_burst_preserved = 0
    v04_scores: list[float] = []
    v05_scores: list[float] = []

    for item in STYLE_CORPUS:
        cleaned_v04 = clean_llm_typography(item.original, item.v04_slop_output, enabled=True)
        cleaned_v05 = clean_llm_typography(item.original, item.v05_natural_output, enabled=True)

        m_raw_v04 = analyze_style_metrics(item.original, item.v04_slop_output)
        m_clean_v04 = analyze_style_metrics(item.original, cleaned_v04)
        m_v05 = analyze_style_metrics(item.original, cleaned_v05)

        v04_cliches_total += len(m_raw_v04.added_cliches)
        v05_cliches_total += len(m_v05.added_cliches)
        cleaned_tics_removed += max(0, len(m_raw_v04.added_typographic_tics) - len(m_clean_v04.added_typographic_tics))

        v04_edit_pcts.append(m_raw_v04.edit_percent)
        v05_edit_pcts.append(m_v05.edit_percent)
        v04_burst_preserved += int(m_raw_v04.burstiness_preserved)
        v05_burst_preserved += int(m_v05.burstiness_preserved)
        v04_scores.append(m_raw_v04.preservation_score)
        v05_scores.append(m_v05.preservation_score)

        for tok in item.expect_preserve_tokens:
            if tok not in cleaned_v05:
                preserve_failures.append(f"{item.id}: missing {tok!r} in v05")
            if item.category == "typo_guard" and item.id != "typo_apostrophe_droite" and tok not in cleaned_v04:
                preserve_failures.append(f"{item.id}: missing {tok!r} in cleaned_v04")
        for tok in item.expect_removed_tokens:
            if tok in cleaned_v04:
                removal_failures.append(f"{item.id}: {tok!r} not removed from cleaned_v04")

        style_rows.append(
            {
                "id": item.id,
                "category": item.category,
                "v04_edit_pct": m_raw_v04.edit_percent,
                "v05_edit_pct": m_v05.edit_percent,
                "v04_cliches": len(m_raw_v04.added_cliches),
                "v05_cliches": len(m_v05.added_cliches),
                "tics_removed": max(0, len(m_raw_v04.added_typographic_tics) - len(m_clean_v04.added_typographic_tics)),
                "v04_burst_ok": m_raw_v04.burstiness_preserved,
                "v05_burst_ok": m_v05.burstiness_preserved,
                "v04_score": m_raw_v04.preservation_score,
                "v05_score": m_v05.preservation_score,
            }
        )

    # Benchmark Voie A : Patch JSON chirurgical
    surgical_rows: list[dict[str, Any]] = []
    valid_expected = 0
    valid_succeeded = 0
    exact_matches = 0
    fallback_expected = 0
    fallback_caught = 0
    corruptions = 0
    json_leaks = 0
    patch_edit_pcts: list[float] = []

    for case in SURGICAL_CORPUS:
        patches, parse_err = parse_surgical_patches(case.raw_llm_json)
        if patches is None:
            patch_ok = False
            out_text = case.original
            applied_count = 0
            reason = parse_err
        else:
            apply_res = apply_surgical_patches(case.original, patches)
            patch_ok = apply_res.ok
            out_text = apply_res.text if apply_res.ok else case.original
            applied_count = apply_res.applied_count
            reason = apply_res.reason

        if '"find":' in out_text or '"replace":' in out_text:
            json_leaks += 1

        if case.expect_patch_ok:
            valid_expected += 1
            if patch_ok:
                valid_succeeded += 1
                if out_text == case.expected_text and applied_count == case.expected_applied_count:
                    exact_matches += 1
                else:
                    corruptions += 1
                patch_edit_pcts.append(analyze_style_metrics(case.original, out_text).edit_percent)
        else:
            fallback_expected += 1
            if not patch_ok and out_text == case.original:
                fallback_caught += 1
            else:
                corruptions += 1

        surgical_rows.append(
            {
                "id": case.id,
                "profile": case.model_profile,
                "expect_ok": case.expect_patch_ok,
                "got_ok": patch_ok,
                "applied": applied_count,
                "reason": reason or "ok",
            }
        )

    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    total_items = len(STYLE_CORPUS) + len(SURGICAL_CORPUS)
    avg_ms_per_item = elapsed_ms / max(1, total_items)

    n_style = max(1, len(STYLE_CORPUS))
    fallback_safety_pct = (fallback_caught / max(1, fallback_expected)) * 100.0
    valid_rate_pct = (valid_succeeded / max(1, valid_expected)) * 100.0
    exact_rate_pct = (exact_matches / max(1, valid_expected)) * 100.0
    avg_patch_edit_pct = sum(patch_edit_pcts) / max(1, len(patch_edit_pcts))

    recommend_default = (
        corruptions == 0
        and json_leaks == 0
        and fallback_safety_pct == 100.0
        and valid_rate_pct == 100.0
        and avg_patch_edit_pct < 15.0
    )

    return {
        "style": {
            "count": len(STYLE_CORPUS),
            "v04_avg_edit_pct": round(sum(v04_edit_pcts) / n_style, 1),
            "v05_avg_edit_pct": round(sum(v05_edit_pcts) / n_style, 1),
            "v04_cliches_total": v04_cliches_total,
            "v05_cliches_total": v05_cliches_total,
            "cleaned_tics_removed": cleaned_tics_removed,
            "v04_burstiness_preserved": f"{v04_burst_preserved}/{len(STYLE_CORPUS)}",
            "v05_burstiness_preserved": f"{v05_burst_preserved}/{len(STYLE_CORPUS)}",
            "v04_avg_score": round(sum(v04_scores) / n_style, 1),
            "v05_avg_score": round(sum(v05_scores) / n_style, 1),
            "preserve_failures": preserve_failures,
            "removal_failures": removal_failures,
            "rows": style_rows,
        },
        "surgical": {
            "count": len(SURGICAL_CORPUS),
            "valid_expected": valid_expected,
            "valid_succeeded": valid_succeeded,
            "valid_rate_pct": round(valid_rate_pct, 1),
            "exact_rate_pct": round(exact_rate_pct, 1),
            "fallback_expected": fallback_expected,
            "fallback_caught": fallback_caught,
            "fallback_safety_pct": round(fallback_safety_pct, 1),
            "corruptions": corruptions,
            "json_leaks": json_leaks,
            "avg_patch_edit_pct": round(avg_patch_edit_pct, 1),
            "recommend_default": recommend_default,
            "rows": surgical_rows,
        },
        "perf": {
            "total_ms": round(elapsed_ms, 2),
            "avg_ms_per_item": round(avg_ms_per_item, 3),
        },
    }


def _print_report(report: dict[str, Any]) -> None:
    s = report["style"]
    p = report["surgical"]
    perf = report["perf"]

    print("=== BENCHMARK STYLE NATUREL (CORPUS FRANÇAIS) ===")
    print(f"Textes évalués             : {s['count']}")
    print(f"Distance d'édition moyenne : v0.4={s['v04_avg_edit_pct']}%  vs  v0.5={s['v05_avg_edit_pct']}%")
    print(f"Clichés IA ajoutés         : v0.4={s['v04_cliches_total']}  vs  v0.5={s['v05_cliches_total']}")
    print(f"Tics typographiques retirés: {s['cleaned_tics_removed']} (tirets cadratins, **gras**, ###, puces)")
    print(f"Burstiness préservée       : v0.4={s['v04_burstiness_preserved']}  vs  v0.5={s['v05_burstiness_preserved']}")
    print(f"Score préservation moyen   : v0.4={s['v04_avg_score']}/100  vs  v0.5={s['v05_avg_score']}/100")
    if s["preserve_failures"] or s["removal_failures"]:
        print(f"ALERTES préservation       : {s['preserve_failures']}")
        print(f"ALERTES suppression        : {s['removal_failures']}")
    print()

    print("=== BENCHMARK VOIE A (PATCH JSON CHIRURGICAL) ===")
    print(f"Scénarios évalués          : {p['count']} ({p['valid_expected']} valides, {p['fallback_expected']} dégradés)")
    print(f"Taux succès chirurgical    : {p['valid_rate_pct']}% ({p['valid_succeeded']}/{p['valid_expected']})")
    print(f"Exactitude grammaticale    : {p['exact_rate_pct']}%")
    print(f"Sécurité repli transparent : {p['fallback_safety_pct']}% ({p['fallback_caught']}/{p['fallback_expected']})")
    print(f"Corruptions / fuites JSON  : {p['corruptions']} / {p['json_leaks']}")
    print(f"Modification moyenne       : {p['avg_patch_edit_pct']}% (textes moyens/longs)")
    print(f"Verdict défaut Voie A      : {'ACTIVER PAR DÉFAUT' if p['recommend_default'] else 'OPTIONNELLE'}")
    print()
    print(f"Performance algorithmique  : {perf['total_ms']} ms total ({perf['avg_ms_per_item']} ms / texte)")


if __name__ == "__main__":
    result = run_benchmark()
    _print_report(result)
    ok = (
        not result["style"]["preserve_failures"]
        and not result["style"]["removal_failures"]
        and result["surgical"]["corruptions"] == 0
        and result["surgical"]["json_leaks"] == 0
        and result["surgical"]["fallback_safety_pct"] == 100.0
    )
    raise SystemExit(0 if ok else 1)
