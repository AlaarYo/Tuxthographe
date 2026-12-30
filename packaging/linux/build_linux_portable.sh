#!/usr/bin/env bash
# Tuxthographe — Construit l'archive portable Linux/NixOS (sans droits root, sans /nix/store en dur)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
VERSION="${1:-}"
OUT_DIR="${2:-$REPO_ROOT/release-dist}"

if [ -z "$VERSION" ]; then
    VERSION="$(python3 -c "import re; m=re.search(r'__version__\s*=\s*[\"\x27]([^\"\x27]+)', open('$REPO_ROOT/tuxthographe/__init__.py', encoding='utf-8').read()); print(m.group(1) if m else '0.5.0')")"
fi

STAGE_PARENT="$(mktemp -d)"
trap 'rm -rf "$STAGE_PARENT"' EXIT

PKG_DIR="$STAGE_PARENT/Tuxthographe-$VERSION-linux-portable"
mkdir -p "$PKG_DIR/installers"

cp "$REPO_ROOT/main.py" "$PKG_DIR/"
cp "$REPO_ROOT/models_manifest.json" "$PKG_DIR/"
cp "$REPO_ROOT/CREDITS.md" "$PKG_DIR/"
cp "$REPO_ROOT/README.md" "$PKG_DIR/"
cp "$REPO_ROOT/CHANGELOG.md" "$PKG_DIR/"
cp "$REPO_ROOT/requirements.txt" "$PKG_DIR/"
cp "$REPO_ROOT/flake.nix" "$PKG_DIR/"
cp "$REPO_ROOT/shell.nix" "$PKG_DIR/"
cp -r "$REPO_ROOT/tuxthographe" "$PKG_DIR/"
cp -r "$REPO_ROOT/assets" "$PKG_DIR/"
cp -r "$REPO_ROOT/docs" "$PKG_DIR/"
cp -r "$REPO_ROOT/installers/nixos" "$PKG_DIR/installers/"

# Nettoyage __pycache__ éventuels
find "$PKG_DIR" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find "$PKG_DIR" -type f -name "*.pyc" -delete 2>/dev/null || true
chmod +x "$PKG_DIR/installers/nixos/"*.sh

cat > "$PKG_DIR/tuxthographe-portable.sh" <<'EOF'
#!/usr/bin/env bash
# Lanceur portable Linux / NixOS (sans droits root)
set -euo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

if command -v nix-shell >/dev/null 2>&1 && [ -f "$APP_DIR/shell.nix" ]; then
    CMD="$(printf 'python3 %q' "$APP_DIR/main.py")"
    if [ $# -gt 0 ]; then
        CMD="$CMD $(printf '%q ' "$@")"
    fi
    exec nix-shell "$APP_DIR/shell.nix" --run "$CMD"
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "Erreur : python3 est requis pour lancer Tuxthographe portable." >&2
    exit 1
fi

if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
    echo "[Tuxthographe] Première ouverture : préparation de l'environnement Python local..."
    python3 -m venv "$APP_DIR/.venv"
    "$APP_DIR/.venv/bin/python" -m pip install --disable-pip-version-check -r "$APP_DIR/requirements.txt"
fi

exec "$APP_DIR/.venv/bin/python" "$APP_DIR/main.py" "$@"
EOF
chmod +x "$PKG_DIR/tuxthographe-portable.sh"

cat > "$PKG_DIR/LISEZMOI_PORTABLE.txt" <<EOF
Tuxthographe v$VERSION — Édition Linux / NixOS portable
=======================================================

Lancement rapide :
  ./tuxthographe-portable.sh

Installation complète avec démarrage auto (systemd --user) :
  ./installers/nixos/install_nixos.sh --provider claude

Guide rapide : docs/GUIDE_PROCHES.md
EOF

mkdir -p "$OUT_DIR"
OUT_TAR="$OUT_DIR/Tuxthographe-$VERSION-linux-portable.tar.gz"
tar -czf "$OUT_TAR" -C "$STAGE_PARENT" "Tuxthographe-$VERSION-linux-portable"

if command -v sha256sum >/dev/null 2>&1; then
    (cd "$OUT_DIR" && sha256sum "Tuxthographe-$VERSION-linux-portable.tar.gz")
fi
echo "OK Archive Linux portable : $OUT_TAR"
