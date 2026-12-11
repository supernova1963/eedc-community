"""Vorschau-Pfad der neuen Seite (``dz/vorschau.py``) — «Community-Site: Neu», Schritt A1 (Bau-Konzept §1, H1).

* Ohne gültigen Pfad ist nichts Neues erreichbar: ``/api/dz/lage`` fällt am echten ``main`` wie jeder
  unbekannte Pfad auf die alte Oberfläche; ein Pfad unter 16 Zeichen gilt nicht.
* Mit Pfad: Route, Seite mit ``<base href="/<Pfad>/">``, Dateien, beide Kopfzeilen auf jeder Antwort
  darunter; Traversal liefert keine Datei außerhalb; fehlt die Seite, 404; der Pfad steht nicht im Schema.
"""
from __future__ import annotations

import importlib
import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from dz.vorschau import richte_vorschau_ein

PFAD = "Vorschau_pfad-0123456789"


@pytest.fixture
def ordner(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><html><head><title>neu</title></head><body></body></html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "dz.js").write_text("console.log('neu')")
    return tmp_path


@pytest.fixture
def main_mit(tmp_path, monkeypatch):
    """``main`` neu geladen mit eigener alter Oberfläche und gegebenem ``DZ_VORSCHAU_PFAD``; danach zurück."""
    from core import settings
    import main

    alt = tmp_path / "alt"
    (alt / "assets").mkdir(parents=True)
    (alt / "index.html").write_text("<!doctype html><html><head></head><body>alte Oberfläche</body></html>")
    monkeypatch.setattr(settings, "oberflaeche_ordner", str(alt))

    def _laden(pfad: str | None):
        if pfad is None:
            monkeypatch.delenv("DZ_VORSCHAU_PFAD", raising=False)
        else:
            monkeypatch.setenv("DZ_VORSCHAU_PFAD", pfad)
        return TestClient(importlib.reload(main).app)

    yield _laden
    monkeypatch.undo()
    importlib.reload(main)


def test_ohne_oder_mit_zu_kurzem_pfad_keine_neue_route(main_mit):
    for pfad in (None, "", "kurz-15-zeichen", "ungültig/zeichen-0123456789"):
        client = main_mit(pfad)
        for url in ("/api/dz/lage", "/api/dz/lage?z=gesamt", f"/{PFAD}/api/dz/lage", "/kurz-15-zeichen/api/dz/lage"):
            r = client.get(url)
            assert r.status_code == 200 and "alte Oberfläche" in r.text, (pfad, url)
            assert "x-robots-tag" not in r.headers
    # Gegenprobe: mit gültigem Pfad erreicht der Aufruf die Route — sie fragt die (hier leere, tabellenlose)
    # Datenbank, statt die alte Oberfläche zu liefern.
    from sqlalchemy.exc import OperationalError

    client = main_mit(PFAD)
    with pytest.raises(OperationalError):
        client.get(f"/{PFAD}/api/dz/lage")
    assert "alte Oberfläche" in client.get("/api/dz/lage").text
    assert PFAD not in client.get("/openapi.json").text


def test_zu_kurzer_pfad_gilt_nicht(ordner):
    app = FastAPI()
    assert richte_vorschau_ein(app, pfad="a" * 15, ordner=ordner) is False
    assert TestClient(app).get(f"/{'a' * 15}/").status_code == 404
    assert richte_vorschau_ein(FastAPI(), pfad="a" * 16, ordner=ordner) is True


def test_mit_pfad_seite_base_dateien_kopfzeilen(ordner):
    app = FastAPI()
    assert richte_vorschau_ein(app, pfad=PFAD, ordner=ordner)
    client = TestClient(app)
    for url in (f"/{PFAD}", f"/{PFAD}/", f"/{PFAD}/photovoltaik?z=12m"):
        r = client.get(url)
        assert r.status_code == 200, url
        assert f'<head><base href="/{PFAD}/"><title>neu</title>' in r.text, url
    assert client.get(f"/{PFAD}/assets/dz.js").text == "console.log('neu')"
    for url in (f"/{PFAD}/", f"/{PFAD}/assets/dz.js", f"/{PFAD}/assets/fehlt.js", f"/{PFAD}/irgendwas"):
        r = client.get(url)
        assert r.headers["x-robots-tag"] == "noindex, nofollow", url
        assert r.headers["referrer-policy"] == "no-referrer", url
    assert client.get(f"/{PFAD}/assets/fehlt.js").status_code == 404
    # Gegenprobe: außerhalb des Pfads keine Kopfzeilen.
    assert "x-robots-tag" not in client.get("/irgendwo").headers
    # Fehlt die Seite (Oberfläche kommt mit Schritt A2): 404.
    (ordner / "index.html").unlink()
    assert client.get(f"/{PFAD}/").status_code == 404


def test_traversal_liefert_nichts_ausserhalb(ordner):
    (ordner.parent / "geheim.txt").write_text("geheim")
    app = FastAPI()
    richte_vorschau_ein(app, pfad=PFAD, ordner=ordner)
    client = TestClient(app)
    for url in (f"/{PFAD}/assets/%2e%2e/%2e%2e/geheim.txt", f"/{PFAD}/assets/..%2f..%2fgeheim.txt",
                f"/{PFAD}/assets/%2e%2e/index.html"):
        r = client.get(url)
        assert r.status_code == 404 and "geheim" not in r.text, url
    r = client.get(f"/{PFAD}/%2e%2e/geheim.txt")
    assert r.status_code == 200 and "geheim" not in r.text and "<base" in r.text
    # Gegenprobe: dieselbe Datei innerhalb von assets wird geliefert.
    (ordner / "assets" / "geheim.txt").write_text("innen")
    assert client.get(f"/{PFAD}/assets/geheim.txt").text == "innen"
    assert os.path.exists(ordner.parent / "geheim.txt")


def test_gebaute_oberflaeche_nur_unter_dem_pfad(tmp_path, main_mit, monkeypatch):
    """Schritt A2: Mit gebauter neuer Oberfläche neben der alten (``static-dz`` neben ``static``) ist ohne
    Vorschau-Pfad weder ``/dz.html`` noch ``/static-dz/index.html`` noch eine Datei aus ``static-dz/assets/``
    abrufbar; mit Pfad liefert ``/<Pfad>/`` die Seite mit ``<base>`` und ``/<Pfad>/assets/<datei>`` die Datei."""
    import dz.vorschau as vorschau

    neu = tmp_path / "static-dz"
    (neu / "assets").mkdir(parents=True)
    seite = '<!doctype html><html lang="de"><head><meta charset="UTF-8" /><title>NEUE-SEITE</title></head><body></body></html>'
    (neu / "index.html").write_text(seite)
    (neu / "dz.html").write_text(seite)  # falls das Umbenennen im Build ausbliebe
    (neu / "assets" / "dz-abc123.js").write_text("console.log('NEUE-SEITE')")
    monkeypatch.setattr(vorschau, "ORDNER", neu)
    ausserhalb = ("/dz.html", "/static-dz/index.html", "/static-dz/dz.html", "/static-dz/assets/dz-abc123.js",
                  "/assets/dz-abc123.js", "/%2e%2e/static-dz/index.html", "/..%2fstatic-dz/assets/dz-abc123.js",
                  "/assets/%2e%2e/%2e%2e/static-dz/index.html")

    for pfad in (None, "kurz-15-zeichen"):
        client = main_mit(pfad)
        for url in ausserhalb:
            r = client.get(url)
            assert "NEUE-SEITE" not in r.text, (pfad, url)
            assert "x-robots-tag" not in r.headers, (pfad, url)

    # Gegenprobe: mit Pfad sind Seite und Datei da — und außerhalb des Pfads weiterhin nicht.
    client = main_mit(PFAD)
    r = client.get(f"/{PFAD}/")
    assert r.status_code == 200 and "NEUE-SEITE" in r.text
    assert f'<head><base href="/{PFAD}/"><meta charset="UTF-8" />' in r.text
    assert client.get(f"/{PFAD}/assets/dz-abc123.js").text == "console.log('NEUE-SEITE')"
    for url in ausserhalb:
        assert "NEUE-SEITE" not in client.get(url).text, url


# ── Schritt A7: Titel, Beschreibung und sitemap aus der Tabelle der Seiten (``dz/seitenkopf.py``) ─────────────────

#: Gestellte Tabelle (Form von ``frontend/src/dz/seiten.json``); ein Titel mit Zeichen, die HTML schützen muss.
_TABELLE = {
    "grundadresse": "https://beispiel.invalid",
    "seitenname": "Gestellte Seite",
    "unbekannt": "Nicht da – Gestellte Seite",
    "seiten": [
        {"pfad": "/", "name": "Start", "titel": "Start – Gestellte Seite", "beschreibung": "Erste Seite.",
         "navigation": True, "sitemap": True},
        {"pfad": "/zwei", "name": "Zwei", "titel": 'A & B <c> "d" – Gestellte Seite',
         "beschreibung": 'Mit "Anführung" & <Klammer>.', "navigation": True, "sitemap": True},
        {"pfad": "/drei", "name": "Drei", "titel": "Drei – Gestellte Seite", "beschreibung": "Nicht in der sitemap.",
         "navigation": False, "sitemap": False},
    ],
}


def test_titel_beschreibung_und_sitemap_aus_der_tabelle(ordner, caplog):
    import json
    import logging

    (ordner / "index.html").write_text('<!doctype html><html><head><meta name="description" content="alt">'
                                       "<title>neu</title></head><body></body></html>")
    (ordner / "seiten.json").write_text(json.dumps(_TABELLE), encoding="utf-8")
    app = FastAPI()
    assert richte_vorschau_ein(app, pfad=PFAD, ordner=ordner)
    client = TestClient(app)
    # Bekannte Adresse, auch mit Schrägstrich am Ende und Anfrage: Titel, Beschreibung, og, twitter; <base> bleibt.
    for url in (f"/{PFAD}/", f"/{PFAD}"):
        assert "<title>Start – Gestellte Seite</title>" in client.get(url).text, url
    r = client.get(f"/{PFAD}/zwei/?z=12m")
    assert r.status_code == 200 and r.headers["x-robots-tag"] == "noindex, nofollow"
    t = r.text
    assert t.startswith(f'<!doctype html><html><head><base href="/{PFAD}/">')
    assert "<title>A &amp; B &lt;c&gt; \"d\" – Gestellte Seite</title>" in t
    assert '<meta name="description" content="Mit &quot;Anführung&quot; &amp; &lt;Klammer&gt;.">' in t
    assert '<meta property="og:title" content="A &amp; B &lt;c&gt; &quot;d&quot; – Gestellte Seite">' in t
    assert '<meta property="og:description" content="Mit &quot;Anführung&quot; &amp; &lt;Klammer&gt;.">' in t
    assert '<meta property="og:type" content="website">' in t and '<meta name="twitter:card" content="summary">' in t
    assert '<meta property="og:site_name" content="Gestellte Seite">' in t
    assert t.count("<title>") == 1 and t.count('name="description"') == 1 and 'content="alt"' not in t
    for verboten in ("canonical", "og:url", "og:image", "<c>"):
        assert verboten not in t, verboten
    # Unbekannte Adresse: Titel «nicht gefunden», keine Beschreibung.
    u = client.get(f"/{PFAD}/gibt-es-nicht").text
    assert "<title>Nicht da – Gestellte Seite</title>" in u and "description" not in u
    # sitemap: nur Seiten mit «steht in der sitemap», Grundadresse und Pfad, ohne lastmod, nie der Vorschau-Pfad.
    s = client.get(f"/{PFAD}/sitemap.xml")
    assert s.status_code == 200 and s.headers["content-type"].startswith("application/xml")
    assert s.text.count("<loc>") == 2 and "<loc>https://beispiel.invalid/</loc>" in s.text
    assert "<loc>https://beispiel.invalid/zwei</loc>" in s.text
    assert PFAD not in s.text and "lastmod" not in s.text and "/drei" not in s.text
    # Gegenprobe: ohne Tabelle geht die Seite aus wie vor A7 (eine Zeile im Log), die sitemap fehlt.
    (ordner / "seiten.json").unlink()
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        ohne = client.get(f"/{PFAD}/zwei")
    assert ohne.status_code == 200 and "<title>neu</title>" in ohne.text and 'content="alt"' in ohne.text
    assert "og:title" not in ohne.text and f'<base href="/{PFAD}/">' in ohne.text
    assert any("Tabelle der Seiten" in z.message for z in caplog.records)
    assert client.get(f"/{PFAD}/sitemap.xml").status_code == 404
    # Gegenprobe: eine Tabelle ohne die nötigen Felder gilt als fehlend.
    (ordner / "seiten.json").write_text('{"seiten": [{"pfad": "/"}]}', encoding="utf-8")
    assert "<title>neu</title>" in client.get(f"/{PFAD}/").text


def test_tabelle_der_seiten_im_repo():
    """Die echte Tabelle (``frontend/src/dz/seiten.json``): elf Seiten, neun in der Navigation, alle in der sitemap;
    jede Seite trägt Titel und Beschreibung; die Grundadresse ist die öffentliche Adresse ohne Pfad."""
    import json
    from pathlib import Path

    from dz import seitenkopf

    quelle = Path(__file__).resolve().parents[2] / "frontend" / "src" / "dz" / "seiten.json"
    tabelle = json.loads(quelle.read_text(encoding="utf-8"))
    assert len(tabelle["seiten"]) == 11 and sum(s["navigation"] for s in tabelle["seiten"]) == 9
    assert all(s["sitemap"] and s["titel"].endswith("– eedc Community") and s["beschreibung"] for s in tabelle["seiten"])
    assert tabelle["grundadresse"] == "https://energy.raunet.eu"
    xml = seitenkopf.sitemap(tabelle)
    assert xml.count("<loc>") == 11 and "<loc>https://energy.raunet.eu/datenschutz</loc>" in xml
    # Gegenprobe: eine Seite aus der sitemap genommen fehlt dort.
    tabelle["seiten"][-1]["sitemap"] = False
    assert seitenkopf.sitemap(tabelle).count("<loc>") == 10
