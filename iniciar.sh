#!/usr/bin/env bash
# Inicia o sistema no macOS/Linux. Na primeira vez, cria o ambiente e instala as dependências.
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  . .venv/bin/activate
  pip install -r requirements.txt
else
  . .venv/bin/activate
fi
[ -f .env ] || cp .env.example .env
echo "Abrindo em http://localhost:8000"
exec uvicorn app.main:app --host 127.0.0.1 --port 8000
