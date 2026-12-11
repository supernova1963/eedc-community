#!/usr/bin/env bash
# Gate des Repos eedc-community — je Schritt von «Community-Site: Neu» (Bau-Konzept §6), vor jedem Commit.
#
#   1  pytest am Server (backend/venv, SQLite im Speicher)
#   2  Nachmessung an der lokalen PostgreSQL-Kopie (backend/tools/dz_nachmessung.py):
#        dz               Route «Lage» über das ganze Raster der Filterwerte
#        alt-vergleichen  alte Routen (die Routen der App) bytegleich gegen die Aufnahme von heute (nur, wenn es sie gibt)
#      Läuft die Kopie nicht, bricht das Gate ab — es überspringt die Nachmessung nicht.
#   3  Oberfläche: tsc --noEmit · vitest run · npm run build (die Seite nach backend/static/; seit dem Umschalten,
#      Schritt A8, die einzige Oberfläche) — scharf seit Schritt A2; fehlt frontend/node_modules: cd frontend && npm ci
#
# Umgebung: backend/venv (Anleitung im Kopf von backend/requirements-dev.txt).
set -uo pipefail
cd "$(dirname "$0")/.."
PY=backend/venv/bin/python
KOPIE_START="bash ~/claude/eedc-werkzeug/community-kopie/kopie-ziehen.sh start"

if [ ! -x "$PY" ]; then
  echo "backend/venv fehlt — Anleitung im Kopf von backend/requirements-dev.txt" >&2
  exit 2
fi

ergebnis=0

echo "== 1 · pytest (Server)"
(
  cd backend
  find . -path ./venv -prune -o -name __pycache__ -prune -exec rm -rf {} +
  DATABASE_URL="sqlite+aiosqlite:///:memory:" venv/bin/python -m pytest tests -q -p no:cacheprovider
) || ergebnis=1

echo "== 2 · Nachmessung an der Kopie"
(cd backend && venv/bin/python -m tools.dz_nachmessung dz)
status=$?
if [ "$status" -eq 2 ]; then
  echo "Gate abgebrochen: die Kopie läuft nicht. Start: $KOPIE_START" >&2
  exit 2
fi
[ "$status" -eq 0 ] || ergebnis=1
heute="$HOME/claude/eedc-werkzeug-daten/community-kopie/alt-aufnahme-$(date +%F).json"
if [ -f "$heute" ]; then
  (cd backend && venv/bin/python -m tools.dz_nachmessung alt-vergleichen) || ergebnis=1
else
  echo "alte Routen: übersprungen — keine Aufnahme von heute (alt-aufnehmen am unveränderten Stand, vor dem ersten Schreiben)"
fi

echo "== 3 · Oberfläche"
if [ ! -d frontend/node_modules ]; then
  echo "frontend/node_modules fehlt — cd frontend && npm ci" >&2
  ergebnis=1
else
  (cd frontend && npx --no-install tsc --noEmit && npx --no-install vitest run && npm run build) || ergebnis=1
fi

if [ "$ergebnis" -eq 0 ]; then echo "== Gate grün"; else echo "== Gate ROT"; fi
exit "$ergebnis"
