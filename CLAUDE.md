# CLAUDE.md - Entwickler-Kontext für Claude Code

## Projektübersicht

**EEDC Community Server** - Anonymer Datensammel-Server für PV-Anlagen Vergleichsstatistiken.

**Live URL:** https://energy.raunet.eu
**GitHub:** https://github.com/supernova1963/eedc-community
**Docker Hub:** supernova1963/eedc-community:latest

## Git-Workflow (WICHTIG – gilt für alle Sessions und Rechner!)

1. **Immer auf `main` arbeiten** — keine Feature-Branches. Einzelentwickler-Projekt.
2. **`eedc` ist Source of Truth** für shared Code (backend/, frontend/). Dort zuerst ändern.
3. **Nach Push auf `eedc/main`** → sofort `subtree pull` in `eedc-homeassistant`.
4. **Versionsnummern + Release** nur wenn der User es explizit anfordert.
5. **`eedc-community`** (dieses Repo) ist unabhängig, aber bei Datenmodell-Änderungen beide Repos synchron anpassen (Schemas hier + community_service.py in eedc).
6. **Versionen synchron halten** – `eedc` und `eedc-homeassistant` bekommen immer die gleiche Versionsnummer.

### Verboten ohne explizite Aufforderung durch den User!

- **`git push`** (in ALLEN Repos) – niemals eigenständig pushen
- **Releases, Tags, Versionsnummern ändern**
- **Änderungen in anderen Repos** – nur dieses Repo bearbeiten, es sei denn der User fordert es explizit

## Quick Reference

### Lokale Entwicklung

```bash
# Backend
cd backend
source venv/bin/activate  # Falls venv existiert
uvicorn main:app --reload --port 8080

# Frontend (separates Terminal)
cd frontend
npm run dev  # http://localhost:5173

# Frontend bauen (für Produktion)
cd frontend
npm run build  # Baut nach ../backend/static/
```

### Deployment-Workflow

```bash
# 1. Änderungen machen
# 2. Frontend bauen (wenn geändert)
cd frontend && npm run build

# 3. Committen und Pushen
cd /home/gernot/claude/eedc-community
git add -A
git commit -m "beschreibung"
git push

# 4. GitHub Actions baut automatisch Docker-Image
# 5. In Portainer: Stacks → eedc-community → Reiter «Editor» → «Update the stack»,
#    im Rückfrage-Fenster «Re-pull image and redeploy» → «Update»
```

Nie der Container-Knopf «Recreate»: er übernimmt die MAC-Adresse des alten Containers als festen
Wert; nach einem Neustart der VM kann die Datenbank diese Adresse zuerst bekommen, und die API startet
nicht (so geschehen 11.12.2026).

### Wichtige Pfade

```
/home/gernot/claude/eedc-community/
├── backend/
│   ├── api/
│   │   ├── benchmark.py      # GET /api/benchmark/anlage/{hash}, /vergleich
│   │   ├── components.py     # GET /api/components/speicher/by-class, waermepumpe/by-region, eauto/by-usage
│   │   ├── statistics.py     # GET /api/statistics/global, monthly-averages, regional, distributions, rankings
│   │   ├── stats.py          # GET /api/stats, /regionen, /monat/{jahr}/{monat}
│   │   ├── submit.py         # POST/DELETE /api/submit
│   │   └── trends.py         # GET /api/trends/{period}, /degradation
│   ├── static/               # ← Frontend Build-Output (von vite; nicht im Git, der Workflow baut ihn)
│   │   ├── index.html        #   der Server setzt Kopf und <base href="/"> je Adresse (dz/wurzel.py)
│   │   ├── seiten.json       #   Tabelle der Seiten (Titel, Beschreibung, sitemap)
│   │   └── assets/
│   ├── core/anlage_wiedererkennung.py  # Kennung, Alias, wortgleiche Monate (N-833)
│   ├── core/zugriffe_zaehler.py        # Zähler der Zugriffe je Tag und Variante (Middleware, ohne Adresse/Kennung)
│   ├── tools/doppelte_bereinigen.py    # einmalige Bereinigung der Doppel (Trockenlauf-Voreinstellung)
│   ├── api/dz*.py, dz/       # Routen und Auswertungen der Seite unter /api/dz/… («Community-Site: Neu»)
│   ├── main.py               # FastAPI Entry Point (6 Router der App + Router der Seite)
│   ├── models.py             # Anlage, AnlageAlias, AnlageAbgang, Monatswert, ZugriffeTag, ZugriffeAnlageTag, RateLimit
│   └── schemas.py            # Pydantic Input/Output
├── frontend/
│   ├── index.html            # Einstieg der Seite
│   ├── src/dz/               # die Seite (React; Tabelle der Seiten in src/dz/seiten.json)
│   ├── public/               # robots.txt, favicon.png (Tab-Symbol), eedc-logo.png (Kopf), og-image.png
│   │                         #   (Vorschaubild beim Teilen), Bestätigungs-Datei der Google Search Console
│   ├── vorschaubild/         # og-image.html — Quelle von public/og-image.png (Befehl im Kopf der Datei)
│   └── vite.config.ts        # outDir: ../backend/static
└── docs/archive/             # Archivierte Planungsdokumente
```

## Regeln der Seite

Die Fachregeln der Seite (`/api/dz/…`, `frontend/src/dz/`) stehen in `eedc-homeassistant/docs/FACHREGELN.md`, Bereich
«Community» (C-1 bis C-7); das ganze Konzept im Bau-Konzept «Community-Site: Neu» §2. Vor einem Bau an der Seite lesen:

- **Mehrere Monate (Bau-Konzept §2 Regel 20, C-1):** Für «12 Monate», ein Jahr und «Gesamt» zählt jede Anlage mit den
  Monaten, die sie im Zeitraum hat und die die Kennzahl tragen. Quote = Summe Zähler ÷ Summe Nenner dieser Monate; Menge =
  Mittel je Monat (Beschriftung «… je Monat»). Kein Wert verlangt jeden Monat, nichts wird hochgerechnet, Monatsprozente
  werden nicht gemittelt, keine Sonderregel je Wert. Bei «Gesamt» gibt es kein Vorjahr. Ort: `dz/komponenten.py::wert_je_anlage`
  (`QUOTE`/`MENGE`), `dz/seite.py::ertrag_je_kwp_im_zeitraum` und `::quote_je_anlage`. Unverändert: der einzelne Monat,
  die Monatsreihen, der Jahresertrag je kWp, die Summen der Gruppe. Die Rechenregel steht für Leser einmal auf «Daten &
  Methode» (C-2), die Ausnahmen darunter.
- **«Prognose & Wetter», Fläche «Jahr» (C-7):** jede Anlage zählt in den Monaten, für die sie Ertrag und Soll gesendet hat;
  ein fehlender Monat wirkt neutral. Ertrag und Soll seit Januar = laufende Summe der Monatswerte (Median der Anlagen des
  Monats, je kWp; ungerundet summiert, einmal gerundet). Hochrechnung = aufgelaufener Ertrag + (Soll des Jahres −
  aufgelaufenes Soll) aus den Werten der Fläche; «Ertrag gegen Soll» nach C-1. Kein Soll für fehlende Monate schätzen,
  kein neues Feld dafür vom Add-on verlangen. Ort: `api/dz_wetter.py::_jahr`, Formel in `dz/kennzahlen.py`.
- **Autarkie und Eigenverbrauch (Regel 21, C-3):** über mehrere Monate je Anlage Autarkie = Σ Eigenverbrauch ÷
  Σ (Eigenverbrauch + Netzbezug), Eigenverbrauch = Σ Eigenverbrauch ÷ Σ Ertrag, höchstens 100 % — aus den gesendeten kWh.
  Ein Monat trägt, wenn die kWh da sind und der Nenner über null liegt; der gesendete Prozentwert ist keine Bedingung und
  wird nicht geprüft. Der einzelne Monat zeigt den gesendeten Prozentwert. Ort: `dz/kennzahlen.py::autarkie`,
  `::eigenverbrauchsquote`, `dz/komponenten.py::AUTARKIE`, `::EIGENVERBRAUCH`.
- **Netzladung des Speichers (Regel 22, C-4):** «Anlagen mit Netzladung» = Anteil der Anlagen mit Speicher mit mindestens
  einem Monat Netzladung über null; «Anteil der Netzladung an der Ladung» = je Anlage Σ Netzladung ÷ Σ Ladung über die
  Monate mit Netzladung über null, gezeigt als Median mit Quartilen, ohne Durchschnitt. Kein Band, kein Ausschluss: eine
  Netzladung über der Ladung zählt wie gesendet, die Quote darf über 100 % liegen. Wortwahl «Netzladung des Speichers»,
  nie «Arbitrage». Ort: `dz/komponenten.py::NETZLADUNG_ANTEIL`, `::anlagen_mit_netzladung`, `api/dz_speicher.py`.
- **Datenqualität (C-5):** die Seite prüft und berichtigt gesendete Werte nicht; eine neue Kennzahl bekommt keine eigene
  Plausibilitätsprüfung. Fehler zeigt und löst eedc (Daten-Checker).
- **Senden (C-6, entschieden, im Add-on noch nicht gebaut):** eedc sendet den ganzen Datensatz beim Monatsabschluss und
  einmal nach jedem Update, wenn das Teilen eingeschaltet ist; kein nächtlicher Versand. Der Server verlangt nichts nach.

## Datenmodell

### Anlage
```python
class Anlage(Base):
    id: int
    anlage_hash: str          # SHA256, unique
    region: str               # BY, NW, BW, etc. (2 Zeichen)
    kwp: float
    ausrichtung: str          # süd, ost, west, ost-west, gemischt
    neigung_grad: int
    speicher_kwh: float | None
    installation_jahr: int | None  # None = ohne Installationsdatum (N-833, Add-on ab 4.3.5)
    hat_waermepumpe: bool
    hat_eauto: bool
    hat_wallbox: bool
    hat_balkonkraftwerk: bool
    hat_sonstiges: bool
    wallbox_kw: float | None
    bkw_wp: float | None
    sonstiges_bezeichnung: str | None
    eedc_version: str | None  # Version des letzten Senders, z. B. "4.3.5" (N-833, nur gespeichert)
    herkunft: str | None      # addon · standalone (N-833, nur gespeichert)
    update_count: int         # default: 0
```

### Wiedererkennung einer Anlage (N-833, 3.12.2026)

Der Server bildet die Kennung je Sendung aus kWp (eine Stelle), Installationsjahr und Region
(`api/submit.py::generate_anlage_hash`); das Add-on schickt bis 4.3.4 keine mit. Bis zum
3.12.2026 entstand bei jeder Änderung dieser drei Angaben ein zweiter Eintrag. Seitdem löst
`POST /api/submit` (`api/submit.py::anlage_aufloesen`) in dieser Reihenfolge auf:

1. **Kennung mitgeschickt und bekannt** (Eintrag oder Alias) → dieser Eintrag.
2. **Kennung mitgeschickt, aber unbekannt** → die abgeleitete Kennung wird **nicht** benutzt
   (zwei Haushalte mit gleichem kWp, Jahr und gleicher Region bleiben getrennt); genau ein
   Eintrag mit wortgleichen Monaten → weitergeführt, die Kennung wird Alias `gesendet`; sonst
   neuer Eintrag **mit der mitgeschickten Kennung**.
3. **Keine Kennung** (Add-on bis 4.3.4) → abgeleitete Kennung (Eintrag oder Alias) → genau ein
   Eintrag mit wortgleichen Monaten (die abgeleitete wird Alias `monate`) → neuer Eintrag.

«Wortgleich»: Ertrag, Einspeisung, Netzbezug gleich; mindestens einer und mindestens 50 % der
gemeinsamen Monate — Messung und Begründung im Docstring von `core/anlage_wiedererkennung.py`. **Jede Route mit Kennung löst über `finde_anlage` auf** (Senden,
`GET /api/benchmark/anlage/{hash}`, `GET /api/statistics/rankings/{category}?anlage_hash=`,
`DELETE /api/submit/{hash}` — Löschen nimmt die Aliasse mit). Die Antwort auf das Senden trägt
immer die Kennung des Eintrags selbst. Wer eine neue Route mit Kennung baut, löst ebenso auf.

**Vertrag der Sendung ab Add-on 4.3.5 (N-833 Teil 2, `schemas.py::AnlageSubmitInput`):**
`anlage_hash` genau 64 Zeichen aus `0-9a-f` (sonst 422) · `eedc_version` bis 32 Zeichen ·
`herkunft` `addon` | `standalone` · `installation_jahr` freiwillig (2000–2050). Alle vier
dürfen fehlen; alte Clients laufen unverändert. Version und Herkunft werden nur gespeichert,
ein fehlender Wert überschreibt den gespeicherten nicht. Ohne Installationsjahr: die
abgeleitete Kennung setzt `-` an seine Stelle, `seit_installation` im eigenen Vergleich
rechnet die letzten 12 Monate und sagt das in `zeitraum`/`zeitraum_label`, und die Anlage
zählt nicht in `GET /api/trends/degradation`. Die Spalten entstehen beim Start
(`core/database.py::run_migrations`, auf PostgreSQL auch `DROP NOT NULL` am Jahr).

```python
class AnlageAlias(Base):      # Tabelle anlage_aliase, entsteht beim Start über create_all
    alias_hash: str           # unique; nie zugleich anlagen.anlage_hash
    anlage_id: int            # FK → Anlage (ON DELETE CASCADE)
    quelle: str               # monate · gesendet · bereinigung
```

### Abgänge (3.12.2026)

Löscht ein Anwender seine Anlage (`DELETE /api/submit/{hash}`), bleibt in derselben Transaktion
eine Zeile in `anlagen_abgaenge` zurück — nur «es gab eine Anlage von … bis …», für die Zählung
von Neuzugängen und Abgängen. **Ohne Kennung, Alias, Region, kWp, Ausstattung, Monatswerte** —
nichts, woran die Anlage wiedererkennbar wäre (Begründung am Modell `models.py::AnlageAbgang`;
wer eine Spalte ergänzt, prüft sie dagegen und gegen die Datenschutz-Seite). Das
Bereinigungs-Werkzeug schreibt keine Abgänge (ein zusammengeführtes Doppel war nie eine eigene
Anlage). Keine Route und keine öffentliche Zahl liest die Tabelle; `anzahl_anlagen` bleibt die
Zahl der heute geteilten Anlagen. Löschungen vor dem Deploy dieser Tabelle sind nicht erfasst.

```python
class AnlageAbgang(Base):     # Tabelle anlagen_abgaenge, entsteht beim Start über create_all
    erstmals_geteilt_am: datetime   # anlagen.erstellt_am der gelöschten Anlage
    geloescht_am: datetime
    herkunft: str | None            # wie anlagen.herkunft (NULL = Client bis 4.3.4)
    eedc_version: str | None        # wie anlagen.eedc_version
    grund: str                      # anwender
```

Neuzugänge und Abgänge je Monat (ein Neuzugang ist jede heute geteilte und jede gelöschte
Anlage im Monat ihres ersten Sendens):

```sql
WITH zugang AS (
  SELECT date_trunc('month', erstellt_am) AS monat FROM anlagen
  UNION ALL
  SELECT date_trunc('month', erstmals_geteilt_am) FROM anlagen_abgaenge
), abgang AS (
  SELECT date_trunc('month', geloescht_am) AS monat FROM anlagen_abgaenge
)
SELECT to_char(m.monat, 'YYYY-MM') AS monat,
       (SELECT count(*) FROM zugang z WHERE z.monat = m.monat) AS neuzugaenge,
       (SELECT count(*) FROM abgang a WHERE a.monat = m.monat) AS abgaenge
FROM (SELECT monat FROM zugang UNION SELECT monat FROM abgang) m
ORDER BY 1;
```

### Zugriffe je Tag (11.12.2026, «Community-Site: Bestand»)

Nachfolger der Zählung aus dem Zugriffs-Log des Proxys (`scripts/community-zugriffe.py` im Add-on-Repo; der Proxy
liefert seit dem 20.11.2026 keine Zeilen mehr). Eine Middleware (`core/zugriffe_zaehler.py::ZaehlMiddleware`, in
`main.py` außen eingebunden) reicht jede Antwort unverändert durch und zählt danach im Speicher; eine Aufgabe im
`lifespan` schreibt alle 30 Sekunden und beim Herunterfahren (ein harter Abbruch verliert höchstens diese 30 Sekunden).

- **Gezählt:** jede Anfrage auf `/api/…`, je **Tag** (Datum in UTC nach der Uhr des Servers — das alte Skript zählte
  nach der Zeit des Proxy-Logs) und **Variante**: `eedc-homeassistant/<Version>` · `eedc/<Version>` (Version nur
  Ziffern und Punkte, höchstens ein Zusatz wie `-rc12`, sonst `browser`) · `python-httpx` · `browser` (alles andere).
  Je Tag höchstens 40 Varianten mit Version, jede weitere unter `sonstige` (höchstens 43 Zeilen je Tag).
- **Spalten** (`zugriffe_tag`): `anfragen` · `sendungen_ok` (`POST /api/submit` mit 200) · `sendungen_fehler`
  (jeder andere Status) · `anlagen` (verschiedene Anlagen mit `GET /api/benchmark/anlage/<Kennung>` und 200; eine
  Kennung und ihr Alias sind eine Anlage) · `anlagen_gesendet` (verschiedene Anlagen mit erfolgreicher Sendung).
- **Nicht gespeichert:** keine IP-Adresse, keine Kennung, keine Spalte «Adressen». Für «verschiedene Anlagen» hält
  `zugriffe_anlagen_tag` die interne Nummer `anlagen.id` je Tag, Variante und Art; jeder Schreiblauf löscht die Zeilen
  vergangener Tage (bei laufendem Server Sekunden nach Mitternacht UTC, nach einem Stillstand beim Start). Die Routen
  melden die Nummer über `zugriffe_zaehler.anlage_merken` — wer eine Route baut, die eine Anlage abruft oder sendet,
  und sie mitzählen will, ruft das nach dem Auflösen.
- **Kein Abruf über die API** (keine Route, Schema unverändert). Fehler der Zählung lassen keine Anfrage scheitern;
  sie werden je Art einmal geloggt. Tests: `backend/tests/test_zugriffe_zaehler.py`.

**Kein Zugriffsprotokoll im Container** (`backend/Dockerfile`: `--no-access-log`, Gernot 11.12.2026): uvicorn schriebe
sonst je Anfrage die Adresse des Besuchers und den vollen Pfad — bei Abruf und Löschen samt Kennung — ohne Frist.
Adressen stehen nur im Protokoll des Proxys (dort nur abgewiesene Anfragen, 7 Tage) und in `rate_limits` (eine Stunde).

Lesend abfragen (abgeschlossene Tage, wie das alte Skript sie schrieb):

```sql
SELECT tag, variante, anfragen, anlagen, sendungen_ok, sendungen_fehler, anlagen_gesendet
FROM zugriffe_tag
WHERE tag < (now() AT TIME ZONE 'utc')::date
ORDER BY tag, variante;
```

### Monatswert
```python
class Monatswert(Base):
    id: int
    anlage_id: int            # FK → Anlage
    jahr: int
    monat: int
    # Energie-Basisdaten
    ertrag_kwh: float
    einspeisung_kwh: float | None
    netzbezug_kwh: float | None
    autarkie_prozent: float | None
    eigenverbrauch_prozent: float | None
    # Speicher-KPIs
    speicher_ladung_kwh: float | None
    speicher_entladung_kwh: float | None
    speicher_ladung_netz_kwh: float | None
    # WP-KPIs
    wp_stromverbrauch_kwh: float | None
    wp_heizwaerme_kwh: float | None
    wp_warmwasser_kwh: float | None
    wp_strom_kuehlen_kwh: float | None            # MENGE (Teilmenge des Stroms)
    wp_strom_funktionsfremd_abzug_kwh: float | None  # ENTSCHEIDUNG: soviel darf
                                                     # vom JAZ-Nenner weg.
                                                     # NULL ⇒ Fallback auf die Menge
    wp_jaz_belastbar: bool | None                 # ENTSCHEIDUNG: JAZ bildbar?
    # E-Auto-KPIs
    eauto_ladung_gesamt_kwh: float | None
    eauto_ladung_pv_kwh: float | None
    eauto_km: float | None
    eauto_v2h_kwh: float | None
    eauto_verbrauch_basis_kwh: float | None   # Feldpaar «Ladung je 100 km» (eedc-Fachregel E-20): Ladung zu Hause
    eauto_verbrauch_basis_km: float | None    # und unterwegs der privaten E-Autos mit km und Ladung, und deren km;
                                              # beide NULL = Zeile ohne Paar (alte Regel), 0/0 = «kein Wert»
    # Wallbox-KPIs
    wallbox_ladung_kwh: float | None
    wallbox_ladung_pv_kwh: float | None
    wallbox_ladevorgaenge: int | None
    # BKW-KPIs
    bkw_erzeugung_kwh: float | None
    bkw_eigenverbrauch_kwh: float | None
```

> ⚠ **Auszug** — die vollständige Liste steht in `backend/models.py`.
>
> ⭐ **Zwei Sorten Feld, und sie werden nie vermischt: MENGEN und ENTSCHEIDUNGEN.**
> Eine Menge (`wp_strom_kuehlen_kwh`, jede kWh-Zahl) ist additiv und geht in jede
> Mengen-Auswertung. Eine Entscheidung (`wp_jaz_belastbar`,
> `wp_strom_funktionsfremd_abzug_kwh`, `kuehlung_art`) beantwortet eine Frage, die
> **nur der Client** beantworten kann, weil sie an den **Geräten** hängt — die hat
> der Server nie gesehen. *Er rechnet nichts nach; er liest, was entschieden wurde.*
>
> **Bei jeder Entscheidung heißt `NULL` „älterer Client, unbekannt" — nie „nein".**
> Was dann gilt, steht im Docstring des Feldes in `backend/schemas.py`
> (`wp_jaz_belastbar`: zählt mit; `wp_strom_funktionsfremd_abzug_kwh`: Fallback auf
> die Menge). Altbestand heilt beim nächsten Voll-Submit, nicht durch ein Datum.
>
> ⛔ Wer eine Menge als Entscheidung verwendet, baut den Fehler von **WK-06b**
> nach: Der Server zog `wp_strom_kuehlen_kwh` selbst vom JAZ-Nenner ab und stand
> für dieselbe Anlage bei 4,24, wo eedc 3,79 zeigte.
>
> ⚠ **Eine Ausnahme vom „jede Mengen-Auswertung": die unmögliche Menge** (N-832,
> 3.12.2026). `backend/core/mengen_plausibel.py` ist das eine Prädikat, das jede
> Auswertung benutzt, die Mengen faltet (Schnitt, Median, Kleinst-/Höchstwert,
> Summe, Kennzahl). Regel W: Wärme > `MONATS_ARBEITSZAHL_MAX` × WP-Strom ⇒ Strom,
> Heizung, Warmwasser des Monats zählen nicht. Regel V: ein Verbraucher-Feld >
> `MONATS_VERBRAUCHER_FAKTOR_MAX` × (Erzeugung + Netzbezug + Entladung + V2H) ⇒ dieses
> Feld samt PV-Teil zählt nicht. Gespeichert bleibt alles; die Monatsliste der
> eigenen Anlage zeigt den Rohwert. **Wer eine neue Mengen-Auswertung baut, filtert
> mit `nur_wenn(…_zaehlt_sql(), feld)` bzw. `…_zaehlt_zeile`** und trägt sich in
> die Stellenliste im Docstring des Moduls ein.

## API Endpoints (19 Endpoints, 6 Router)

Dazu seit dem Umschalten (Schritt A8 von «Community-Site: Neu») die Routen der Seite unter `/api/dz/…` (Router
`api/dz.py`: `lage`, `photovoltaik`, `balkonkraftwerk`, `speicher`, `waermepumpe`, `emobilitaet`, `rechner`, `wetter`,
`methode`, `export/{name}.{csv|json}`) — die Tabelle unten nennt nur die Routen der App.

| Endpoint | Methode | Beschreibung |
|----------|---------|--------------|
| `/api/health` | GET | Health Check |
| **Submit** |||
| `/api/submit` | POST | Anlagendaten einreichen/aktualisieren |
| `/api/submit/{hash}` | DELETE | Daten löschen (Eintrag samt Aliassen; Kennung auch als Alias; hinterlässt einen Abgang ohne Kennung) |
| **Stats** |||
| `/api/stats` | GET | Community-Basisstatistiken |
| `/api/stats/regionen` | GET | Alle Regionen mit Anlagenzahl |
| `/api/stats/monat/{jahr}/{monat}` | GET | Detail-Statistiken für einen Monat |
| **Benchmark** |||
| `/api/benchmark/anlage/{hash}` | GET | Personalisierter Benchmark (Query: zeitraum, jahr) |
| `/api/benchmark/vergleich` | GET | Was-wäre-wenn Vergleich (Query: kwp, region) |
| **Statistics** |||
| `/api/statistics/global` | GET | Globale Community-Kennzahlen |
| `/api/statistics/monthly-averages` | GET | Monatliche Ø-Erträge (Query: monate=12) |
| `/api/statistics/regional` | GET | Performance-Metriken pro Bundesland |
| `/api/statistics/regional/{region}` | GET | Detail-Statistiken für eine Region |
| `/api/statistics/distributions/{metric}` | GET | Verteilungshistogramm (kwp, spez_ertrag, speicher_kwh, autarkie, neigung) |
| `/api/statistics/rankings/{category}` | GET | Rankings (spez_ertrag, autarkie, speicher_effizienz, jaz, eauto_pv_anteil) |
| **Components** |||
| `/api/components/speicher/by-class` | GET | Speicher nach Kapazitätsklasse |
| `/api/components/waermepumpe/by-region` | GET | Wärmepumpen-JAZ nach Region |
| `/api/components/eauto/by-usage` | GET | E-Auto nach Nutzungsintensität |
| **Trends** |||
| `/api/trends/{period}` | GET | Community-Trend (12_monate, 24_monate, gesamt) |
| `/api/trends/degradation` | GET | Degradation nach Anlagenalter |

## Frontend-Modi

Ein Modus: die Seiten der Tabelle `frontend/src/dz/seiten.json` (Lage `/`, Photovoltaik, Balkonkraftwerk, Prognose &
Wetter, Speicher, Wärmepumpe, E-Mobilität, Anlage wie meine, Daten & Methode, dazu Datenschutz und Impressum).
Eine Adresse mit `?anlage=…` (Verweise älterer Add-on-Versionen) zeigt die Seite mit dem Satz «Die eigene Anlage zeigt
eedc in der App.» — der Wert wird nicht gelesen. Die eigene Anlage im Vergleich zeigt nur das Add-on
(Bereich «Community»). Die Ansicht `/?anlage=HASH` der alten Oberfläche gibt es seit dem Umschalten nicht mehr.

**Marke, Farben, Vorschaubild (11.12.2026, abgenommen von Gernot):** Im Kopf (`src/dz/teile/Kopf.tsx`) und als
Tab-Symbol steht das eedc-Logo als PNG (aus `eedc-homeassistant/eedc/icon.png` verkleinert: `public/eedc-logo.png`
128 × 128, gezeigt 26 × 26; `public/favicon.png` 64 × 64) — nicht das SVG des Logos, es lädt eine Schrift von außen;
die Seite lädt nichts von außen (Schriften aus `@fontsource`). Das «dc» im Logo ist hier orange (`#f28a2e`, der Akzent
des dunklen Modus; dieselbe Datei für hell und dunkel) statt grau wie im Logo des Add-ons — im Kopf war das Grau kaum
lesbar; umgefärbt mit `frontend/vorschaubild/logo-dc-orange.py` (nur die Bildpunkte des «dc»). Das Logo des Add-ons
bleibt grau. Der dunkle Modus (`src/dz/dz.css`, Block `.dz`) trägt
die Grautöne der eedc-App (Tailwind): Grund `#111827`, Flächen `#1f2937`, Linien und Gitter `#374151`, zweite Fläche
`#2b3544` (gray-700 zu 50 % über gray-800), kräftige Linien und Achse `#4b5563`, gedämpfte Reihe `#6b7280`; Akzent,
Diagrammfarben und der helle Modus sind unverändert. Jede Seite trägt das Vorschaubild `og:image`
(`https://energy.raunet.eu/og-image.png`, 1200 × 630, ohne Zahlen) mit `twitter:card` `summary_large_image`
(`backend/dz/seitenkopf.py`; Maße im Test gegen die Datei geprüft).

## Bekannte Fallstricke

| Problem | Lösung |
|---------|--------|
| Frontend-Änderungen nicht sichtbar | `cd frontend && npm run build` ausführen |
| Container zeigt alte Version | Portainer: Stacks → eedc-community → Reiter «Editor» → «Update the stack», dort «Re-pull image and redeploy» → «Update» (nie den Container-Knopf «Recreate»: er übernimmt die MAC-Adresse als festen Wert, nach einem Neustart der VM startet die API dann womöglich nicht) |
| Push rejected (workflow scope) | Workflow-Datei nicht ändern oder manuell auf GitHub |
| API-Route gibt HTML zurück | Die Catch-all liefert Dateien nur aus `static/`, sonst die Seite (`index.html` mit Kopf «nicht gefunden»); unbekannte `/api/*`-Pfade bekommen ebenfalls HTML — Routen vorher prüfen |

## Verbundenes Repository: eedc-homeassistant

Dieses Projekt ist **eng gekoppelt** mit dem EEDC Add-on und wird gemeinsam entwickelt:

| Repository | Zweck | Technik |
| --- | --- | --- |
| **[eedc-homeassistant](https://github.com/supernova1963/eedc-homeassistant)** | PV-Analyse Add-on (Frontend + Backend) | FastAPI, React, SQLite |
| **eedc-community** (dieses) | Anonymer Community-Benchmark-Server | FastAPI, React, PostgreSQL |

**Lokaler Pfad eedc-homeassistant:** `/home/gernot/claude/eedc-homeassistant`

> **Beachte:** Änderungen am Datenmodell (z.B. neue Monatswert-Felder, Komponenten-KPIs)
> müssen in **beiden** Repositories synchron angepasst werden:
> Schemas in `eedc-community/backend/schemas.py` und Aufbereitung in
> `eedc-homeassistant/eedc/backend/services/community_service.py`.

### Datenfluss

Das EEDC Add-on (supernova1963/eedc-homeassistant) sendet Daten hierher:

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

**Architektur (seit v2.0.3):**
- **Web-Seite:** Zahlen der Community, ohne die eigene Anlage (seit dem Umschalten, Schritt A8 von «Community-Site: Neu»)
- **EEDC Add-on:** Detaillierte Analyse mit Zeitraum-Auswahl und Komponenten-KPIs
- **Proxy-Endpoint:** EEDC ruft `/api/community/benchmark/{anlage_id}` auf,
  dieser proxied zu Community Server `/api/benchmark/anlage/{hash}`

**EEDC-Dateien:**
- `eedc/backend/services/community_service.py` - Datenaufbereitung
- `eedc/backend/api/routes/community.py` - API Routes + Benchmark-Proxy
- `eedc/frontend/src/pages/CommunityShare.tsx` - Upload UI
- `eedc/frontend/src/pages/CommunityVergleich.tsx` - Benchmark-Analyse (NEU v2.0.3)
- `eedc/frontend/src/api/community.ts` - API Client

## Feature-Verteilung

| Feature | Web (energy.raunet.eu) | EEDC Add-on |
|---------|------------------------|-------------|
| PV-Benchmark (kWh/kWp) | ✓ (Community) | ✓ |
| Zeitraum-Auswahl | ✓ | ✓ |
| Komponenten-KPIs | ✓ (Community: Speicher, Wärmepumpe, E-Mobilität, Balkonkraftwerk) | ✓ (Speicher, WP, E-Auto) |
| Monatlicher Ertrag-Vergleich der eigenen Anlage | - | ✓ (Chart) |
| Detailliertes Ranking | - | ✓ |

**Prinzip:** Die Web-Seite bietet einen schnellen Überblick, während das
EEDC Add-on umfassende Analysen ermöglicht (da dort alle Daten lokal vorliegen).

## Portainer/Docker Konfiguration

**Stack:** eedc-community (Name nicht ändern: der Volume-Name `eedc-community_eedc_community_postgres` hängt am
Projektnamen; unter anderem Namen legt Docker ein leeres Volume an). Stack-Text = `docker-compose.yml`.
**Container:** eedc-community-api (172.31.8.3), eedc-community-db (172.31.8.2)
**Image:** supernova1963/eedc-community:latest
**Port:** 8080, veröffentlicht nur an `192.168.40.3:8080` (Ziel des Reverse-Proxys)
**Netzwerke:** `eedc-community_intern` (Subnetz 172.31.8.0/24, feste Adressen, damit nach einem Neustart keine
Adresse wandert) und `proxy` (external, von Hand angelegt)
**Reverse-Proxy:** Node64 (192.168.1.12) leitet energy.raunet.eu und eedc.raunet.eu an `http://192.168.40.3:8080`
und setzt `X-Forwarded-For` auf die echte Gegenstelle (der Nginx Proxy Manager ist seit 20.11.2026 gestoppt).

**Umgebungsvariablen (in Portainer):**
- `POSTGRES_PASSWORD`
- `SECRET_KEY`
- `ALLOWED_ORIGINS` (Vorgabe `https://energy.raunet.eu`)
- `DZ_WETTERDIENST_ABRUF` (Vorgabe `an`; `aus` schaltet den täglichen Abruf des Deutschen Wetterdienstes ab)
