# EEDC Community Server

Anonymer Datensammel-Server für PV-Anlagen Vergleichsstatistiken.

**Live:** https://energy.raunet.eu

## Features

- **Anonyme Datenübertragung** (nur Bundesland, keine PLZ/Adresse)
- **Spezifischer Ertrag** (kWh/kWp) Vergleich mit Min/Max/Durchschnitt
- **Regionale Statistiken** und Ranking nach Bundesland
- **Web-Seite** mit den Zahlen der Community (Lage, Photovoltaik, Balkonkraftwerk, Prognose & Wetter, Speicher,
  Wärmepumpe, E-Mobilität, Anlage wie meine, Daten & Methode; Routen unter `/api/dz/…`) — die eigene Anlage im
  Vergleich zeigt nur das Add-on; `?anlage=…` zeigt seit dem Umschalten (Schritt A8) nur einen Hinweis
- **Komponenten-Benchmarks** für Speicher, Wärmepumpe, E-Auto, Wallbox, Balkonkraftwerk
- **Performance-Metriken je Bundesland** (`/api/statistics/regional`, ab v2.2.0): Ø Speicher-Ladung/Entladung, Wärme je kWh Strom, Ø E-Auto km, Ø Wallbox-Ladung, Ø BKW-Ertrag pro Bundesland
  - ⚠ **„Wärme je kWh Strom" ist keine Arbeitszahl je Anlage** (bis 07.09.2026 „Ø JAZ" genannt): Der Wert ist energiegewichtet über alle Monatszeilen der Region, Zähler und Nenner stammen also aus verschiedenen Anlagen. Die Arbeitszahl der **typischen Anlage** ist eine andere Größe und steht unter `/api/components/waermepumpe/by-region`. **Beide bleiben bestehen** — sie beantworten verschiedene Fragen; jede nennt die Zahl der Anlagen, aus denen sie entstanden ist.
- **Hell und dunkel** (dunkel voreingestellt, in den Grautönen der eedc-App, umschaltbar; die Wahl bleibt im Browser);
  eedc-Logo im Kopf und als Tab-Symbol; beim Teilen eines Links ein Vorschaubild ohne Zahlen (`og-image.png`)
- **Rate-Limiting** und Plausibilitätsprüfung — ein unplausibler Monat (Ertrag 0, Zukunftsmonat, über 180 kWh/kWp) wird übersprungen und in `hinweise` genannt, die übrigen Monate werden angenommen; erst ohne einen plausiblen Monat antwortet der Server mit 400 (seit 19.09.2026, eedc N-523)
- **Unmögliche Mengen zählen in keiner Auswertung** (seit 3.12.2026, eedc N-832; SoT `backend/core/mengen_plausibel.py`) — gespeichert bleibt alles, geprüft wird bei jeder Auswertung:
  - **Regel W:** Wärme eines Monats über 10 × Wärmepumpen-Strom (auch Wärme ohne Strom) ⇒ Strom, Heizwärme und Warmwasser dieses Monats zählen nicht.
  - **Regel V:** ein Verbraucher (Wärmepumpen-Strom, Wallbox, E-Auto-Heimladung, Sonstiges) über dem **Zehnfachen** von Erzeugung + Netzbezug + Batterieentladung + V2H ⇒ dieses Feld (mit seinem PV-Teil) zählt nicht. Der Abstand, weil Verbraucher mit eigenem Netzzähler (Wärmepumpentarif, §14a) nicht im Netzbezug des Hauszählers stehen.
- **Dashboard** mit Recharts-Visualisierungen

## Projektstruktur

```
eedc-community/
├── backend/
│   ├── api/
│   │   ├── benchmark.py      # Benchmark-Vergleiche
│   │   ├── components.py     # Komponenten-Benchmarks (Speicher, WP, E-Auto)
│   │   ├── statistics.py     # Erweiterte Statistiken (Global, Regional, Rankings)
│   │   ├── stats.py          # Community-Basisstatistiken
│   │   ├── submit.py         # Daten einreichen/löschen
│   │   └── trends.py         # Trend-Analysen (Zeitreihen, Degradation)
│   ├── core/
│   │   ├── config.py         # Einstellungen
│   │   ├── database.py       # DB-Verbindung
│   │   └── zugriffe_zaehler.py  # Zähler der Zugriffe je Tag und Variante (ohne Adresse, ohne Kennung)
│   ├── static/               # Gebautes Frontend (wird von vite build erzeugt; nicht im Git)
│   ├── main.py               # FastAPI App
│   ├── models.py             # SQLAlchemy Modelle
│   ├── schemas.py            # Pydantic Schemas
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── index.html            # Einstieg der Seite
│   ├── src/dz/               # die Seite (React), Tabelle der Seiten in seiten.json
│   ├── public/               # robots.txt, favicon.png, eedc-logo.png, og-image.png (Vorschaubild beim Teilen),
│   │                         #   Bestätigungs-Datei der Google Search Console
│   ├── vorschaubild/         # Quelle von public/og-image.png (Befehl im Kopf der Datei)
│   ├── vite.config.ts        # Build nach ../backend/static
│   └── package.json
├── docker-compose.yml
└── docs/archive/                   # Archivierte Planungsdokumente
```

## API Endpoints (19 Endpoints)

| Endpoint | Methode | Beschreibung |
|----------|---------|--------------|
| `/api/health` | GET | Health Check |
| **Submit** |||
| `/api/submit` | POST | Anlagendaten einreichen/aktualisieren |
| `/api/submit/{hash}` | DELETE | Eigene Daten löschen (Eintrag samt früherer Kennungen) |
| **Stats** |||
| `/api/stats` | GET | Aggregierte Community-Statistiken |
| `/api/stats/regionen` | GET | Alle Regionen mit Anlagenzahl |
| `/api/stats/monat/{jahr}/{monat}` | GET | Detail-Statistiken für einen Monat |
| **Benchmark** |||
| `/api/benchmark/anlage/{hash}` | GET | Personalisierter Benchmark (mit Zeitraum-Filter) |
| `/api/benchmark/vergleich` | GET | Was-wäre-wenn Vergleich ohne Speicherung |
| **Statistics** |||
| `/api/statistics/global` | GET | Globale Community-Kennzahlen |
| `/api/statistics/monthly-averages` | GET | Monatliche Ø-Erträge (Community-Trend) |
| `/api/statistics/regional` | GET | Performance-Metriken pro Bundesland/Land |
| `/api/statistics/regional/{region}` | GET | Detail-Statistiken für eine Region |
| `/api/statistics/distributions/{metric}` | GET | Verteilungshistogramm (kwp, spez_ertrag, speicher_kwh, autarkie, neigung) |
| `/api/statistics/rankings/{category}` | GET | Rankings (spez_ertrag, autarkie, speicher_effizienz, jaz, eauto_pv_anteil) |
| **Components** |||
| `/api/components/speicher/by-class` | GET | Speicher-Benchmark nach Kapazitätsklasse |
| `/api/components/waermepumpe/by-region` | GET | Wärmepumpen-Benchmark (JAZ) nach Region |
| `/api/components/eauto/by-usage` | GET | E-Auto-Benchmark nach Nutzungsintensität |
| **Trends** |||
| `/api/trends/{period}` | GET | Community-Trend (12_monate, 24_monate, gesamt) |
| `/api/trends/degradation` | GET | Degradations-Analyse (Ertrag nach Anlagenalter) |

## Entwicklung

### Voraussetzungen
- Python 3.11+
- Node.js 20+
- PostgreSQL (oder Docker)

### Backend starten (lokal)
```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8080
```

### Frontend entwickeln
```bash
cd frontend
npm install
npm run dev    # Entwicklungsserver auf Port 5173
```

### Frontend bauen (für Produktion)
```bash
cd frontend
npm run build  # Baut nach ../backend/static/
```

**Wichtig:** Das Frontend wird nach `backend/static/` gebaut (siehe `vite.config.ts`).
Diese Dateien werden dann vom FastAPI-Server ausgeliefert.

## Deployment

### Automatisch via GitHub Actions

1. Code pushen zu `main`
2. GitHub Actions baut Docker-Image
3. Image wird zu Docker Hub gepusht: `supernova1963/eedc-community:latest`
4. In Portainer: Stacks → eedc-community → Reiter «Editor» → «Update the stack», im Rückfrage-Fenster
   «Re-pull image and redeploy» → «Update»

Nie der Container-Knopf «Recreate»: er übernimmt die MAC-Adresse des alten Containers als festen Wert;
nach einem Neustart der VM kann die Datenbank diese Adresse zuerst bekommen, und die API startet nicht
(so geschehen 11.12.2026).

Der Stack-Name muss «eedc-community» bleiben: der Volume-Name `eedc-community_eedc_community_postgres`
hängt am Projektnamen; unter anderem Namen legt Docker ein leeres Volume an.

### Build-Workflow

```yaml
# .github/workflows/docker-publish.yml
# Trigger: Push auf main Branch
# 1. Checkout
# 2. Docker Buildx Setup
# 3. Docker Hub Login
# 4. Build & Push Image
```

### Mit Docker Compose (lokal)

```bash
docker compose up -d
```

### Portainer Stack

Stack-Name `eedc-community`, Stack-Text = `docker-compose.yml`. Umgebungsvariablen in Portainer setzen:
- `POSTGRES_PASSWORD`: Datenbank-Passwort
- `SECRET_KEY`: Geheimer Schlüssel für Hashing

```yaml
services:
  api:
    image: supernova1963/eedc-community:latest
    container_name: eedc-community-api
    restart: unless-stopped
    environment:
      - DATABASE_URL=postgresql+asyncpg://eedc:${POSTGRES_PASSWORD}@db:5432/eedc_community
      - SECRET_KEY=${SECRET_KEY}
      - ALLOWED_ORIGINS=${ALLOWED_ORIGINS:-https://energy.raunet.eu}
      - DZ_WETTERDIENST_ABRUF=${DZ_WETTERDIENST_ABRUF:-an}
    depends_on:
      db:
        condition: service_healthy
    networks:
      internal:
        ipv4_address: 172.31.8.3
      proxy: {}
    ports:
      - "192.168.40.3:8080:8080"

  db:
    image: postgres:16-alpine
    container_name: eedc-community-db
    restart: unless-stopped
    environment:
      - POSTGRES_USER=eedc
      - POSTGRES_PASSWORD=${POSTGRES_PASSWORD}
      - POSTGRES_DB=eedc_community
    volumes:
      - eedc_community_postgres:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U eedc -d eedc_community"]
      interval: 5s
      timeout: 5s
      retries: 5
    networks:
      internal:
        ipv4_address: 172.31.8.2

volumes:
  eedc_community_postgres:

networks:
  internal:
    name: eedc-community_intern
    driver: bridge
    ipam:
      config:
        - subnet: 172.31.8.0/24
          gateway: 172.31.8.1
  proxy:
    external: true
```

Feste Adressen für API und Datenbank, damit nach einem Neustart keine Adresse wandert.

### Reverse-Proxy (Node64)

Der Internet-Eingang ist der Reverse-Proxy Node64 (192.168.1.12); der Nginx Proxy Manager ist seit 20.11.2026
gestoppt. Node64 leitet `energy.raunet.eu` und `eedc.raunet.eu` an `http://192.168.40.3:8080` und setzt
`X-Forwarded-For` auf die echte Gegenstelle.

## Frontend-Modi

Seit dem Umschalten (Schritt A8 von «Community-Site: Neu») ein Modus: die Seiten der Tabelle
`frontend/src/dz/seiten.json` unter `https://energy.raunet.eu/` (Lage `/`, `/photovoltaik`, `/balkonkraftwerk`,
`/prognose-und-wetter`, `/speicher`, `/waermepumpe`, `/e-mobilitaet`, `/anlage-wie-meine`, `/daten-und-methode`,
`/datenschutz`, `/impressum`), mit Zeitraum und weiteren Filtern je Seite. Titel, Beschreibung
und `sitemap.xml` kommen aus derselben Tabelle.

Die frühere Ansicht `https://energy.raunet.eu/?anlage=HASH` gibt es nicht mehr: eine solche Adresse zeigt die Seite mit
dem Satz «Die eigene Anlage zeigt eedc in der App.» (der Wert wird nicht gelesen). Die eigene Anlage im Vergleich zeigt
das Add-on im Bereich *Community*.

## Datenschutz

- Keine persönlichen Daten werden gespeichert
- PLZ wird auf Bundesland reduziert
- Anlage-Hash ist nicht rückführbar
- Eine erneut gesendete Anlage wird an ihren wortgleichen Monaten wiedererkannt, auch wenn
  sich kWp, Installationsjahr oder Region geändert haben; frühere Kennungen gelten weiter
  für Vergleich und Löschen (eedc N-833, `backend/core/anlage_wiedererkennung.py`)
- Der Server nimmt eine mitgeschickte Kennung (für eedc ab 4.3.5: die gespeicherte, sonst eine
  zufällige) als maßgeblich, dazu Version und Herkunft (Add-on oder Standalone) — nur
  gespeichert, nicht ausgewertet. Das Installationsjahr ist freiwillig: ohne
  Installationsdatum soll eedc keins senden statt eines erfundenen Jahres
- Nutzer können ihre Daten jederzeit löschen. Zurück bleibt nur eine Zeile in
  `anlagen_abgaenge` (erstes Senden, Löschen, Herkunft, Version, Grund) ohne Kennung, Region,
  kWp oder Monatswerte — für die Zählung von Neuzugängen und Abgängen; Beispiel-Abfrage je
  Monat in `CLAUDE.md` («Abgänge»)
- Zugriffe werden je Tag und Variante gezählt (`zugriffe_tag`: Anfragen, Sendungen, Zahl der
  Anlagen; Variante aus dem User-Agent) — ohne IP-Adresse, ohne Kennung; die Hilfszeilen mit
  der internen Anlagen-Nummer löscht der Server nach Ablauf des Tages. Keine Route gibt die
  Zähler aus (`backend/core/zugriffe_zaehler.py`, Abfrage in `CLAUDE.md` «Zugriffe je Tag»)

## Tech Stack

- **Backend:** FastAPI + SQLAlchemy 2.0 (async) + PostgreSQL
- **Frontend:** React + Vite + TypeScript (eigenes CSS, kein Tailwind)
- **Charts:** eigene Diagramme (`frontend/src/dz/diagramme/`), dazu Recharts (ComposedChart, LineChart)
- **Deployment:** Docker + GitHub Actions + Docker Hub
- **UI:** hell und dunkel, Responsive Design

## Integration mit EEDC Add-on

Das EEDC Add-on (ab v2.3.0) bietet erweiterte Community-Funktionen:

| Feature | Web (energy.raunet.eu) | EEDC Add-on |
|---------|------------------------|-------------|
| PV-Benchmark (kWh/kWp) | ✓ (Community) | ✓ |
| Regionen-Ranking | ✓ | ✓ |
| Ausstattungs-Vergleich | ✓ (5 Typen) | ✓ |
| Community-Trend Chart (Min/Max/Avg) | - (Jahresgang, ohne Höchst- und Kleinstwerte) | ✓ |
| Dark Mode | ✓ | ✓ |
| Zeitraum-Auswahl | ✓ | ✓ |
| Komponenten-KPIs (Speicher, WP, E-Auto, Wallbox, BKW) | ✓ (Community) | ✓ |
| Monatlicher Ertrag-Vergleich der eigenen Anlage | - | ✓ |
| Detailliertes Ranking | - | ✓ |

**Prinzip:** Die Web-Seite bietet einen schnellen Überblick, das EEDC Add-on
ermöglicht umfassende Analysen (da dort alle Daten lokal vorliegen).

### Architektur

```
EEDC Add-on                          Community Server
┌─────────────────────┐              ┌─────────────────┐
│ CommunityShare.tsx  │ ─ POST ────→ │ /api/submit     │
│                     │              │                 │
│ CommunityVergleich  │ ─ Proxy ───→ │ /api/benchmark/ │
│ .tsx (embedded)     │              │ anlage/{hash}   │
│                     │              │                 │
│ Symbol «Community-  │ ─ Link ────→ │ / (ohne Kennung)│
│ Server im Browser   │              │                 │
│ öffnen»             │              │                 │
└─────────────────────┘              └─────────────────┘
```

## Lizenz

MIT - Teil des EEDC Projekts
