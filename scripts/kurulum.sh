#!/usr/bin/env bash
# seotools kurulumu: FreeCrawl (sabit sürüm) + Python bağımlılıkları.
# Tekrar çalıştırılabilir; mevcut kurulumu günceller.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FC_REPO="https://github.com/kemalai/FreeCrawl-SEO-Tool.git"
FC_COMMIT="${FREECRAWL_COMMIT:-87f591c319050b59014c6d126869ad0769a112e9}"   # test edilen sürüm
FC_DIR="${SEOTOOLS_FREECRAWL:-$ROOT/vendor/FreeCrawl-SEO-Tool}"

need() { command -v "$1" >/dev/null || { echo "✗ '$1' bulunamadı. $2"; exit 1; }; }
need node "Node.js 22.19+ kurun (https://nodejs.org)."
need npm  "npm, Node.js ile gelir."
need git  "git kurun."
need python3 "Python 3.11+ kurun."

NODE_MAJOR=$(node -p 'process.versions.node.split(".")[0]')
NODE_MINOR=$(node -p 'process.versions.node.split(".")[1]')
if [ "$NODE_MAJOR" -lt 22 ] || { [ "$NODE_MAJOR" -eq 22 ] && [ "$NODE_MINOR" -lt 19 ]; }; then
  echo "✗ Node.js 22.19+ gerekli (mevcut: $(node -v)); FreeCrawl'ın kullandığı undici 8 bunu istiyor."; exit 1
fi

echo "→ FreeCrawl ($FC_COMMIT) → $FC_DIR"
if [ ! -d "$FC_DIR/.git" ]; then
  mkdir -p "$(dirname "$FC_DIR")"
  git clone --filter=blob:none "$FC_REPO" "$FC_DIR"
fi
git -C "$FC_DIR" fetch --quiet origin
git -C "$FC_DIR" checkout --quiet --force "$FC_COMMIT"   # npm lockfile değişikliği sürüm geçişini engellemesin

# --ignore-scripts: Electron ikili dosyasını indirmeyiz; sadece CLI ve MCP sunucusu derlenir.
(cd "$FC_DIR" && npm ci --ignore-scripts --no-audit --no-fund \
  && npx tsc -b apps/cli packages/db packages/shared-types \
  && npm run build:mcp)
echo "✓ FreeCrawl CLI: $FC_DIR/apps/cli/dist/index.js"
echo "✓ FreeCrawl MCP: $FC_DIR/apps/mcp-server/dist/index.js"

echo "→ Python ortamı (.venv)"
[ -x "$ROOT/.venv/bin/python" ] || python3 -m venv "$ROOT/.venv"
"$ROOT/.venv/bin/pip" install --quiet -r "$ROOT/requirements.txt"
echo "✓ Python bağımlılıkları kuruldu"

mkdir -p "$ROOT/data"
if [ ! -f "$ROOT/config/siteler.yaml" ]; then
  cp "$ROOT/config/siteler.example.yaml" "$ROOT/config/siteler.yaml"
  echo "→ config/siteler.yaml oluşturuldu; sitelerinizi ekleyin."
fi
echo
echo "Sonraki adım: .venv/bin/python -m seotools durum"
