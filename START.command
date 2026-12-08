#!/bin/bash
set -u

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

# Percorsi Homebrew standard: Apple Silicon e Mac Intel.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
export PYTHONUTF8=1
export PYTHONUNBUFFERED=1

if [[ -t 1 && -n "${TERM:-}" ]]; then clear || true; fi
printf '\n============================================================\n'
printf '  SPOTIFY TO MP3 - AVVIO macOS\n'
printf '============================================================\n\n'
printf 'Cartella progetto:\n%s\n\n' "$ROOT"

# Avvio rapidissimo dopo la prima configurazione. Prima verifichiamo che
# l'ambiente appartenga davvero a macOS (un .venv copiato da Linux/Windows
# non è riutilizzabile).
if [[ "${1:-}" != "--repair" && -x "$ROOT/.venv/bin/python" ]]; then
  if "$ROOT/.venv/bin/python" -c 'import sys; raise SystemExit(0 if sys.platform == "darwin" else 1)' >/dev/null 2>&1; then
    exec "$ROOT/.venv/bin/python" "$ROOT/bootstrap.py"
  fi
fi

PYTHON=""
for candidate in python3.13 python3.14 python3.12 python3.11 python3.10 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" - <<'PY' >/dev/null 2>&1
import sys
ok = sys.platform == "darwin" and (3, 10) <= sys.version_info[:2] < (3, 15)
raise SystemExit(0 if ok else 1)
PY
    then
      PYTHON="$(command -v "$candidate")"
      break
    fi
  fi
done

if [[ -z "$PYTHON" ]]; then
  printf '[ERRORE] Non trovo Python 3.10, 3.11, 3.12, 3.13 o 3.14 per macOS.\n\n'
  if command -v brew >/dev/null 2>&1; then
    printf 'Homebrew è disponibile. Installa Python con:\n\n'
    printf '  brew install python@3.13\n\n'
  else
    printf 'Installa Python 3.13 dal sito python.org oppure installa Homebrew e poi esegui:\n\n'
    printf '  brew install python@3.13\n\n'
  fi
  printf 'Dopo l\x27installazione riapri START.command.\n\n'
  if [[ -t 0 ]]; then read -r -p "Premi Invio per chiudere…"; fi
  exit 1
fi

printf '[OK] Python selezionato:\n%s\n' "$PYTHON"
"$PYTHON" --version
printf '\n'

exec "$PYTHON" "$ROOT/bootstrap.py" "$@"
