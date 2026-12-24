#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  echo "Ambiente virtual .venv não encontrado. Criando com Python 3.12..."
  if command -v python3.12 >/dev/null 2>&1; then
    PY=python3.12
  elif [ -x "/opt/homebrew/bin/python3.12" ]; then
    PY=/opt/homebrew/bin/python3.12
  else
    PY=python3
  fi
  "$PY" -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install --prefer-binary -r requirements.txt
fi

PORT="${BONEAGE_PORT:-8765}"
HOST="${BONEAGE_HOST:-127.0.0.1}"

echo "============================================================"
echo "  BoneAge IO — Idade Óssea (Greulich & Pyle) · 100% Local"
echo "  Acesse: http://${HOST}:${PORT}"
echo "  Para encerrar: Ctrl+C"
echo "============================================================"

# Abre o navegador automaticamente em 2 segundos (macOS / Linux)
(sleep 2 && (open "http://${HOST}:${PORT}" 2>/dev/null || xdg-open "http://${HOST}:${PORT}" 2>/dev/null || true)) &

exec .venv/bin/uvicorn app.main:app --host "$HOST" --port "$PORT"
