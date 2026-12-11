FROM python:3.11-slim

WORKDIR /app

# System-Abhängigkeiten
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Python-Abhängigkeiten
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Anwendungscode
COPY . .

# Statische Dateien (Frontend wird hier abgelegt)
RUN mkdir -p /app/static

EXPOSE 8080

# Ohne Zugriffsprotokoll (Gernot 11.12.2026): uvicorn schriebe sonst je Anfrage eine Zeile mit der Adresse des
# Besuchers und dem vollen Pfad (bei Abruf und Löschen samt Kennung der Anlage) — ohne Frist. Die Zahlen je Tag
# stehen in der Tabelle `zugriffe_tag` (core/zugriffe_zaehler.py); Meldungen der App selbst bleiben im Log.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
