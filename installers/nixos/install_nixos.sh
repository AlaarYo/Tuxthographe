#!/usr/bin/env bash
# Tuxthographe — Installateur / Updater / Désinstalleur pour Linux & NixOS
set -euo pipefail

MODE="install"
SOURCE_ARG=""
PROVIDER="claude"
NO_AUTOSTART=0
NO_LAUNCH=0
GIT_PULL=0
PURGE=0

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_SOURCE="$(cd "$SCRIPT_DIR/../.." && pwd)"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/tuxthographe"
META_FILE="$CONFIG_DIR/install_source.json"
LOCAL_SHARE="$HOME/.local/share/tuxthographe"
LOCAL_BIN="$HOME/.local/bin"
LOCAL_APPS="$HOME/.local/share/applications"
SYSTEMD_USER_DIR="$CONFIG_DIR/../systemd/user"
if [ -n "${XDG_CONFIG_HOME:-}" ]; then
    SYSTEMD_USER_DIR="$XDG_CONFIG_HOME/systemd/user"
else
    SYSTEMD_USER_DIR="$HOME/.config/systemd/user"
fi
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
SERVICE_FILE="$SYSTEMD_USER_DIR/tuxthographe.service"
AUTOSTART_FILE="$AUTOSTART_DIR/tuxthographe.desktop"
UPDATE_CMD="$LOCAL_BIN/tuxthographe-update"
UPDATE_DESKTOP="$LOCAL_APPS/tuxthographe-update.desktop"
LOCAL_WRAPPER="$LOCAL_BIN/tuxthographe"

info() { printf '\033[36m[Tuxthographe]\033[0m %s\n' "$*"; }
ok()   { printf '\033[32m[OK]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[ATTENTION]\033[0m %s\n' "$*"; }

while [ $# -gt 0 ]; do
    case "$1" in
        --install)      MODE="install"; shift ;;
        --update)       MODE="update"; shift ;;
        --uninstall)    MODE="uninstall"; shift ;;
        --provider)     PROVIDER="${2:-claude}"; shift 2 ;;
        --no-autostart) NO_AUTOSTART=1; shift ;;
        --no-launch)    NO_LAUNCH=1; shift ;;
        --git-pull)     GIT_PULL=1; shift ;;
        --purge)        PURGE=1; shift ;;
        -h|--help)
            cat <<EOF
Usage: $0 [--install | --update [source_dir] | --uninstall] [options]

Options:
  --provider <claude|gemini|openai_compatible>  Fournisseur par défaut (défaut: claude)
  --no-autostart                                Ne configure pas le démarrage automatique
  --no-launch                                   Ne lance pas l'application à la fin
  --git-pull                                    Lance git pull --ff-only avant installation
  --purge                                       Supprime aussi ~/.config/tuxthographe (--uninstall)
EOF
            exit 0
            ;;
        *)
            if [ -z "$SOURCE_ARG" ]; then
                SOURCE_ARG="$1"
            fi
            shift
            ;;
    esac
done

read_meta_field() {
    local field="$1"
    [ -f "$META_FILE" ] || return 0
    python3 - "$META_FILE" "$field" <<'PY' 2>/dev/null || true
import json, sys
try:
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    print(data.get(sys.argv[2], ""))
except Exception:
    pass
PY
}

stop_running() {
    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user stop tuxthographe.service >/dev/null 2>&1 || true
    fi
    pkill -f "tuxthographe.*main\.py" >/dev/null 2>&1 || true
    pkill -x "tuxthographe" >/dev/null 2>&1 || true
    sleep 0.3
}

# ─── MODE DÉSINSTALLATION ────────────────────────────────────────────────────

if [ "$MODE" = "uninstall" ]; then
    info "Désinstallation de Tuxthographe..."
    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user disable --now tuxthographe.service >/dev/null 2>&1 || true
    fi
    stop_running

    rm -f "$SERVICE_FILE" "$AUTOSTART_FILE" "$UPDATE_CMD" "$UPDATE_DESKTOP" "$LOCAL_WRAPPER"
    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user daemon-reload >/dev/null 2>&1 || true
    fi

    if command -v nix >/dev/null 2>&1; then
        nix --extra-experimental-features 'nix-command flakes' profile remove tuxthographe >/dev/null 2>&1 || true
    fi
    rm -rf "$LOCAL_SHARE"

    if [ "$PURGE" -eq 1 ]; then
        rm -rf "$CONFIG_DIR"
        ok "Configuration utilisateur supprimée (--purge)."
    else
        rm -f "$META_FILE"
        info "Tes réglages, clés API et rapports sont conservés dans : $CONFIG_DIR"
    fi
    ok "Tuxthographe a été désinstallé proprement."
    exit 0
fi

# ─── RÉSOLUTION DE LA SOURCE ─────────────────────────────────────────────────

SOURCE_DIR="$SOURCE_ARG"
if [ -z "$SOURCE_DIR" ] && [ "$MODE" = "update" ]; then
    SAVED_SRC="$(read_meta_field source_dir)"
    if [ -n "$SAVED_SRC" ] && [ -d "$SAVED_SRC" ]; then
        SOURCE_DIR="$SAVED_SRC"
    fi
    SAVED_PROV="$(read_meta_field provider)"
    if [ -n "$SAVED_PROV" ]; then
        PROVIDER="$SAVED_PROV"
    fi
fi
if [ -z "$SOURCE_DIR" ]; then
    SOURCE_DIR="$DEFAULT_SOURCE"
fi

if [ ! -f "$SOURCE_DIR/main.py" ]; then
    echo "Erreur : main.py introuvable dans '$SOURCE_DIR'." >&2
    exit 1
fi
SOURCE_DIR="$(cd "$SOURCE_DIR" && pwd)"

if [ "$GIT_PULL" -eq 1 ] && [ -d "$SOURCE_DIR/.git" ] && command -v git >/dev/null 2>&1; then
    if [ -z "$(git -C "$SOURCE_DIR" status --porcelain)" ]; then
        info "Mise à jour Git (pull --ff-only)..."
        git -C "$SOURCE_DIR" pull --ff-only || warn "git pull a échoué — poursuite avec les fichiers locaux."
    else
        warn "Modifications locales détectées — git pull ignoré."
    fi
fi

# ─── DÉTECTION FLAKES VS NON-FLAKES ──────────────────────────────────────────

INSTALL_MODE="nix_shell"
STABLE_BIN="$LOCAL_WRAPPER"

if command -v nix >/dev/null 2>&1 && nix --extra-experimental-features 'nix-command flakes' profile list >/dev/null 2>&1; then
    INSTALL_MODE="nix_flake"
    STABLE_BIN="$HOME/.nix-profile/bin/tuxthographe"
fi

info "Mode : $MODE ($INSTALL_MODE)"
info "Source : $SOURCE_DIR"
info "Fournisseur par défaut : $PROVIDER"

stop_running

if [ "$INSTALL_MODE" = "nix_flake" ]; then
    info "Installation via nix profile (peut prendre quelques secondes)..."
    # Remplace proprement toute entrée existante quel que soit son index Nix
    nix --extra-experimental-features 'nix-command flakes' profile remove tuxthographe >/dev/null 2>&1 || true
    nix --extra-experimental-features 'nix-command flakes' profile remove '.*tuxthographe.*' >/dev/null 2>&1 || true
    nix --extra-experimental-features 'nix-command flakes' profile install "path:$SOURCE_DIR#default"
    ok "Paquet installé : $STABLE_BIN"
else
    info "Flakes indisponibles — installation locale via nix-shell..."
    mkdir -p "$LOCAL_SHARE" "$LOCAL_BIN"
    rm -rf "$LOCAL_SHARE/tuxthographe" "$LOCAL_SHARE/assets" "$LOCAL_SHARE/docs"
    cp -r "$SOURCE_DIR/main.py" "$SOURCE_DIR/models_manifest.json" "$SOURCE_DIR/CREDITS.md" "$SOURCE_DIR/docs" "$SOURCE_DIR/tuxthographe" "$SOURCE_DIR/assets" "$SOURCE_DIR/shell.nix" "$LOCAL_SHARE/"
    cat > "$LOCAL_WRAPPER" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export TUXTHOGRAPHE_BIN="$LOCAL_WRAPPER"
CMD="\$(printf 'python3 %q' "$LOCAL_SHARE/main.py")"
if [ \$# -gt 0 ]; then
    CMD="\$CMD \$(printf '%q ' "\$@")"
fi
exec nix-shell "$LOCAL_SHARE/shell.nix" --run "\$CMD"
EOF
    chmod +x "$LOCAL_WRAPPER"
    ok "Wrapper local installé : $LOCAL_WRAPPER"
fi

# ─── COMMANDE GLOBALE `tuxthographe-update` ──────────────────────────────────

mkdir -p "$LOCAL_BIN" "$LOCAL_APPS" "$LOCAL_SHARE/installers"
cp -f "$SOURCE_DIR/installers/nixos/install_nixos.sh" "$LOCAL_SHARE/installers/install_nixos.sh"
chmod +x "$LOCAL_SHARE/installers/install_nixos.sh"

cat > "$UPDATE_CMD" <<EOF
#!/usr/bin/env bash
exec "$LOCAL_SHARE/installers/install_nixos.sh" --update --git-pull "\$@"
EOF
chmod +x "$UPDATE_CMD"

cat > "$UPDATE_DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Mettre à jour Tuxthographe
Comment=Met à jour Tuxthographe et redémarre le service
Exec=$UPDATE_CMD
Icon=tuxthographe
Terminal=true
Categories=Utility;
EOF
ok "Commande globale créée : $UPDATE_CMD"

# ─── MÉTADONNÉES D'INSTALLATION ──────────────────────────────────────────────

mkdir -p "$CONFIG_DIR"
VERSION="$(python3 - "$SOURCE_DIR/tuxthographe/__init__.py" <<'PY' 2>/dev/null || echo ""
import re, sys
try:
    txt = open(sys.argv[1], encoding="utf-8").read()
    m = re.search(r'__version__\s*=\s*["\x27]([^"\x27]+)', txt)
    print(m.group(1) if m else "")
except Exception:
    pass
PY
)"
NOW_ISO="$(date -Iseconds)"
python3 - "$META_FILE" "$SOURCE_DIR" "$STABLE_BIN" "$VERSION" "$NOW_ISO" "$INSTALL_MODE" "$PROVIDER" <<'PY'
import json, sys
out_path, src, inst, ver, now_iso, mode, prov = sys.argv[1:8]
data = {
    "source_dir": src,
    "install_dir": inst,
    "installed_version": ver,
    "installed_at": now_iso,
    "mode": mode,
    "provider": prov,
}
with open(out_path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False, indent=2)
    fh.write("\n")
PY
chmod 600 "$META_FILE" || true

# ─── DÉMARRAGE AUTOMATIQUE (systemd --user + XDG autostart) ─────────────────

if [ "$NO_AUTOSTART" -eq 0 ]; then
    mkdir -p "$SYSTEMD_USER_DIR" "$AUTOSTART_DIR"
    cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=Tuxthographe — Correcteur et reformulateur IA
PartOf=graphical-session.target
After=graphical-session.target

[Service]
ExecStart=$STABLE_BIN --minimized --provider $PROVIDER
Restart=on-failure
RestartSec=3

[Install]
WantedBy=graphical-session.target
EOF

    cat > "$AUTOSTART_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Tuxthographe
Comment=Correcteur et reformulateur IA discret
Exec=$STABLE_BIN --minimized --provider $PROVIDER
Icon=tuxthographe
Terminal=false
Categories=Utility;
X-GNOME-Autostart-enabled=true
EOF

    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user daemon-reload >/dev/null 2>&1 || true
        systemctl --user enable tuxthographe.service >/dev/null 2>&1 || true
    fi
    ok "Démarrage automatique configuré (systemd --user + XDG autostart)."
fi

# ─── LANCEMENT / REDÉMARRAGE ─────────────────────────────────────────────────

if [ "$NO_LAUNCH" -eq 0 ]; then
    if [ "$NO_AUTOSTART" -eq 0 ] && command -v systemctl >/dev/null 2>&1 && systemctl --user restart tuxthographe.service >/dev/null 2>&1; then
        ok "Service tuxthographe démarré / redémarré."
    else
        info "Lancement de Tuxthographe en arrière-plan..."
        if [ "$MODE" = "update" ] || [ -f "$CONFIG_DIR/config.json" ]; then
            nohup "$STABLE_BIN" --minimized --provider "$PROVIDER" >/dev/null 2>&1 &
        else
            nohup "$STABLE_BIN" --provider "$PROVIDER" >/dev/null 2>&1 &
        fi
    fi
fi

# ─── RAPPEL WAYLAND ──────────────────────────────────────────────────────────

if [ "${XDG_SESSION_TYPE:-}" = "wayland" ] || [ -n "${WAYLAND_DISPLAY:-}" ]; then
    echo ""
    info "Session Wayland détectée — pense à ajouter ces 3 raccourcis dans ton compositeur :"
    echo "    Correction rapide : $STABLE_BIN --trigger fast"
    echo "    Reformulation     : $STABLE_BIN --trigger reformulate"
    echo "    Retour de test    : $STABLE_BIN --feedback"
    echo "    (Commandes prêtes à copier dans 'Diagnostic' → Options avancées de Tuxthographe.)"
fi

echo ""
ok "Tuxthographe v${VERSION:-0.5.0} installé !"
info "Pour mettre à jour plus tard : lance simplement  tuxthographe-update"
info "Ou depuis un nouveau dossier  :  tuxthographe-update /chemin/vers/nouveau/Tuxthographe"
