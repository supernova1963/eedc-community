# EEDC Community - Deployment via Portainer

## Schritt 1: Image

Das Image baut GitHub Actions bei jedem Push auf `main` (`.github/workflows/docker-publish.yml`) und legt es
auf Docker Hub ab: `supernova1963/eedc-community:latest`. Auf der Docker-VM wird nichts gebaut.

## Schritt 2: Stack in Portainer erstellen

1. **Portainer öffnen**: https://192.168.40.3:9443

2. **Stacks → Add stack**

3. **Name**: `eedc-community` — der Name muss so bleiben: der Volume-Name
   `eedc-community_eedc_community_postgres` hängt am Projektnamen; unter anderem Namen legt Docker ein
   leeres Volume an.

4. **Build method**: Web editor

5. **Compose-Inhalt einfügen** (Inhalt von `docker-compose.yml`, ohne Kopf-Kommentar):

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

   Feste Adressen für API und Datenbank, damit nach einem Neustart keine Adresse wandert. Das Netz `proxy`
   ist einmalig von Hand angelegt (`docker network create proxy`).

6. **Environment variables** (unten auf der Seite):

   | Name | Value |
   |------|-------|
   | `POSTGRES_PASSWORD` | `dein_sicheres_passwort_hier` |
   | `SECRET_KEY` | `dein_zufaelliger_string_hier` |
   | `ALLOWED_ORIGINS` | `https://energy.raunet.eu` |

   **Passwörter generieren** (auf der VM):
   ```bash
   # Für POSTGRES_PASSWORD:
   openssl rand -base64 32

   # Für SECRET_KEY:
   openssl rand -hex 32
   ```

7. **Deploy the stack** klicken

## Schritt 3: Reverse-Proxy (Node64)

Der Internet-Eingang ist der Reverse-Proxy Node64 (192.168.1.12); der Nginx Proxy Manager ist seit
20.11.2026 gestoppt. Node64 leitet `energy.raunet.eu` und `eedc.raunet.eu` an `http://192.168.40.3:8080`
(der veröffentlichte Port des Stacks) und setzt `X-Forwarded-For` auf die echte Gegenstelle.

## Schritt 4: DNS konfigurieren

Bei deinem Domain-Provider einen A-Record erstellen:

```
energy.raunet.eu  →  <öffentliche IP deines Servers>
```

## Schritt 5: Testen

```bash
# Health-Check
curl https://energy.raunet.eu/api/health

# Sollte zurückgeben:
# {"status":"ok","version":"current"}
```

Oder im Browser: https://energy.raunet.eu

---

## Wartung

### Logs anzeigen
In Portainer: Containers → eedc-community-api → Logs

Oder via SSH:
```bash
docker logs -f eedc-community-api
```

### Stack aktualisieren

1. Push auf `main`; GitHub Actions baut das neue Image.

2. In Portainer: Stacks → eedc-community → Reiter «Editor» → **«Update the stack»**, im Rückfrage-Fenster
   **«Re-pull image and redeploy»** → «Update».

Nie der Container-Knopf «Recreate»: er übernimmt die MAC-Adresse des alten Containers als festen Wert;
nach einem Neustart der VM kann die Datenbank diese Adresse zuerst bekommen, und die API startet nicht
(so geschehen 11.12.2026).

### Datenbank-Backup

```bash
docker exec eedc-community-db pg_dump -U eedc eedc_community > backup_$(date +%Y%m%d).sql
```

### Doppelte Einträge bereinigen (einmalig, eedc N-833)

Bis zum Server-Stand vom 3.12.2026 entstand bei jeder Änderung von kWp, Installationsjahr oder
Region ein zweiter Eintrag. Das Werkzeug `backend/tools/doppelte_bereinigen.py` führt sie
zusammen — **erst nach dem Ausrollen dieses Stands** (der Start legt die Tabelle
`anlage_aliase` an) und **erst nach einer Sicherung**:

```bash
docker exec eedc-community-db pg_dump -U eedc eedc_community > backup_vor_n833_$(date +%Y%m%d).sql
docker exec eedc-community-api python -m tools.doppelte_bereinigen               # Trockenlauf
docker exec eedc-community-api python -m tools.doppelte_bereinigen --schreiben   # eine Transaktion
```

Der Trockenlauf schreibt nichts (auch kein Schema) und listet sichere Gruppen (Überlebender,
zu löschende Einträge), unsichere Gruppen und lose Paare — Nummer und Region, nie Kennungen.
Gefaltet werden nur sichere Gruppen; weitere nach Prüfung mit `--gruppe 62,65,118`, eine
sichere auslassen mit `--auslassen <Nummer>`. `--gruppe` **erweitert** eine sichere Gruppe, in
der einer der genannten Einträge schon steht (`--gruppe 21,30` bei der sicheren Gruppe 5, 21
⇒ 5, 21, 30); eine unsichere Gruppe wird durch die genannten Einträge ersetzt. Der
überlebende Eintrag übernimmt das früheste `erstellt_am` der Gruppe.

### Schema-Änderungen beim Start

Neue Spalten entstehen beim Containerstart von selbst (`core/database.py::run_migrations`;
`create_all` legt nur fehlende Tabellen an). Seit N-833 Teil 2 (3.12.2026): `anlagen.eedc_version`,
`anlagen.herkunft` und `installation_jahr` ohne `NOT NULL`. Ein zweiter Start ändert nichts.
Vor einem Release mit Schema-Änderung eine Sicherung ziehen (`pg_dump`, s. oben).

### Datenbank wiederherstellen

```bash
cat backup.sql | docker exec -i eedc-community-db psql -U eedc eedc_community
```
