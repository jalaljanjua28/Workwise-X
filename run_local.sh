#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "$0")"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if [[ ! -d .venv ]]; then
  "$PYTHON_BIN" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt

if [[ ! -f .env ]]; then
  cp .env.example .env
  SESSION_VALUE="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
  python - "$SESSION_VALUE" <<'PY'
from pathlib import Path
import sys
path = Path('.env')
text = path.read_text(encoding='utf-8')
text = text.replace('SESSION_SECRET=replace-with-a-long-random-string', f'SESSION_SECRET={sys.argv[1]}')
path.write_text(text, encoding='utf-8')
PY
  echo "Created .env. Add OPENAI_API_KEY only if you want live AI and voice."
fi

mkdir -p local-data
exec uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8080}" --reload
