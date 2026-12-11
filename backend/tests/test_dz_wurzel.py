"""Die Seite an der Wurzel (``dz/wurzel.py``, ``main.py``) — «Community-Site: Neu», Schritt A8 (Umschalten).

Gefahren über das echte ``main`` (neu geladen mit einem eigenen Ordner der Oberfläche über die Einstellung
``oberflaeche_ordner``, wie ``test_spa_catchall.py``), ohne Lifespan und ohne Datenbank:

* Seite, ``<base href="/">``, Dateien, Traversal; keine Kopfzeile ``X-Robots-Tag``/``Referrer-Policy`` mehr.
* Titel, Beschreibung, ``canonical``, ``og:url``, ``og:locale``, JSON-LD ``WebSite`` (nur Startseite) und
  ``sitemap.xml`` aus der Tabelle der Seiten; unbekannte Adresse «nicht gefunden» ohne ``canonical``.
* Vorschaubild beim Teilen eines Links: jede Seite (auch «nicht gefunden») trägt genau ein ``og:image`` mit der
  Adresse aus der Grundadresse und den Maßen der Datei ``og-image.png``; die Datei geht als ``image/png`` hinaus.
* Die Routen der Seite unter ``/api/dz/…`` und im Schema.
* Dateien aus ``frontend/public/`` an der Wurzel: Bestätigungs-Datei der Google Search Console, ``robots.txt``,
  ``favicon.png`` und ``eedc-logo.png``; die echte Tabelle der Seiten trägt die drei Adressen der alten ``sitemap.xml``.
"""
from __future__ import annotations

import importlib
import json
import logging
import os
import shutil
import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dz import seitenkopf

_REPO = Path(__file__).resolve().parents[2]
_PUBLIC = _REPO / "frontend" / "public"
GOOGLE = "googled2298d88e7875dc4.html"


def _png_masse(datei: Path) -> tuple[int, int]:
    """Breite und Höhe einer PNG-Datei aus ihrem Kopf (IHDR) — nicht aus dem Code."""
    kopf = datei.read_bytes()[:24]
    assert kopf[:8] == b"\x89PNG\r\n\x1a\n" and kopf[12:16] == b"IHDR", datei
    return struct.unpack(">II", kopf[16:24])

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


@pytest.fixture
def ordner(tmp_path) -> Path:
    """Eine kleine Oberfläche wie der Build: ``index.html``, ``assets/``, ``seiten.json`` und die Dateien aus
    ``frontend/public/`` (echt, aus dem Repo)."""
    o = tmp_path / "static"
    (o / "assets").mkdir(parents=True)
    (o / "index.html").write_text('<!doctype html><html lang="de"><head><meta charset="UTF-8" />'
                                  '<meta name="description" content="alt"><title>neu</title></head>'
                                  '<body><div id="dz"></div></body></html>')
    (o / "assets" / "index-abc123.js").write_text("console.log('neu')")
    (o / "seiten.json").write_text(json.dumps(_TABELLE), encoding="utf-8")
    for datei in _PUBLIC.iterdir():
        shutil.copy(datei, o / datei.name)
    return o


@pytest.fixture
def main_mit(monkeypatch):
    """``main`` neu geladen mit dem gegebenen Ordner der Oberfläche; danach zurück."""
    from core import settings
    import main

    def _laden(o: Path) -> TestClient:
        monkeypatch.setattr(settings, "oberflaeche_ordner", str(o))
        return TestClient(importlib.reload(main).app)

    yield _laden
    monkeypatch.undo()
    importlib.reload(main)


def test_seite_an_der_wurzel_base_dateien_ohne_kopfzeilen(ordner, main_mit):
    client = main_mit(ordner)
    for url in ("/", "/photovoltaik?z=12m", "/zwei/", "/?anlage=x", "/index.html", "/gibt-es-nicht"):
        r = client.get(url)
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/html"), url
        assert r.text.startswith('<!doctype html><html lang="de"><head><base href="/"><meta charset="UTF-8" />'), url
        assert r.text.count("<base") == 1, url
    assert client.get("/assets/index-abc123.js").text == "console.log('neu')"
    assert client.get("/assets/fehlt.js").status_code == 404
    # Schritt A8: X-Robots-Tag und Referrer-Policy entfallen mit dem Umschalten — auf keiner Antwort an der Wurzel.
    for url in ("/", "/zwei", "/assets/index-abc123.js", "/assets/fehlt.js", "/irgendwas", "/sitemap.xml", "/robots.txt",
                f"/{GOOGLE}", "/favicon.png", "/og-image.png"):
        r = client.get(url)
        assert "x-robots-tag" not in r.headers and "referrer-policy" not in r.headers, url
    # «/index.html» geht nicht roh hinaus (Gegenprobe: roh trüge die Beschreibung «alt» und keinen <base>).
    roh = (ordner / "index.html").read_text()
    assert 'content="alt"' in roh and "<base" not in roh
    assert 'content="alt"' not in client.get("/index.html").text
    # Ohne Build (kein index.html): «/» wie bisher zur Dokumentation der Routen, die Routen der Seite bleiben.
    (ordner / "index.html").unlink()
    ohne = main_mit(ordner)
    assert ohne.get("/", follow_redirects=False).headers["location"] == "/docs"


def test_traversal_liefert_nichts_ausserhalb(ordner, main_mit):
    (ordner.parent / "geheim.txt").write_text("geheim")
    client = main_mit(ordner)
    for url in ("/assets/%2e%2e/%2e%2e/geheim.txt", "/assets/..%2f..%2fgeheim.txt"):
        r = client.get(url)
        assert r.status_code == 404 and "geheim" not in r.text, url
    for url in ("/%2e%2e/geheim.txt", "/..%2fgeheim.txt", "/%2e%2e/static/index.html"):
        r = client.get(url)
        assert r.status_code == 200 and "geheim" not in r.text and '<base href="/">' in r.text, url
        assert "<title>Nicht da – Gestellte Seite</title>" in r.text, url
    # Gegenprobe: dieselbe Datei innerhalb von static/ wird geliefert.
    (ordner / "geheim.txt").write_text("innen")
    assert client.get("/geheim.txt").text == "innen"
    assert os.path.exists(ordner.parent / "geheim.txt")


def test_titel_beschreibung_canonical_und_sitemap_aus_der_tabelle(ordner, main_mit, caplog):
    client = main_mit(ordner)
    # Bekannte Adresse, auch mit Schrägstrich am Ende und Anfrage: Titel, Beschreibung, canonical, og, twitter.
    for url in ("/", "/?anlage=x"):
        t = client.get(url).text
        assert "<title>Start – Gestellte Seite</title>" in t, url
        assert '<link rel="canonical" href="https://beispiel.invalid/">' in t, url
        assert '<meta property="og:url" content="https://beispiel.invalid/">' in t, url
    r = client.get("/zwei/?z=12m")
    assert r.status_code == 200
    t = r.text
    assert "<title>A &amp; B &lt;c&gt; \"d\" – Gestellte Seite</title>" in t
    assert '<meta name="description" content="Mit &quot;Anführung&quot; &amp; &lt;Klammer&gt;.">' in t
    assert '<link rel="canonical" href="https://beispiel.invalid/zwei">' in t
    assert '<meta property="og:title" content="A &amp; B &lt;c&gt; &quot;d&quot; – Gestellte Seite">' in t
    assert '<meta property="og:description" content="Mit &quot;Anführung&quot; &amp; &lt;Klammer&gt;.">' in t
    assert '<meta property="og:url" content="https://beispiel.invalid/zwei">' in t
    assert '<meta property="og:locale" content="de_DE">' in t
    assert '<meta property="og:type" content="website">' in t
    assert '<meta name="twitter:card" content="summary_large_image">' in t
    assert '<meta property="og:site_name" content="Gestellte Seite">' in t
    assert t.count("<title>") == 1 and t.count('name="description"') == 1 and 'content="alt"' not in t
    for verboten in ("noindex", "<c>", "ld+json"):
        assert verboten not in t, verboten
    # JSON-LD «WebSite» nur auf der Startseite: Name, Adresse, Sprache — nichts sonst (kein «Dataset»).
    start = client.get("/").text
    assert start.count('<script type="application/ld+json">') == 1
    block = start.split('<script type="application/ld+json">', 1)[1].split("</script>", 1)[0]
    assert json.loads(block) == {"@context": "https://schema.org", "@type": "WebSite", "name": "Gestellte Seite",
                                 "url": "https://beispiel.invalid/", "inLanguage": "de-DE"}
    # Unbekannte Adresse: Titel «nicht gefunden», keine Beschreibung, kein canonical, kein og:url; og:locale bleibt.
    u = client.get("/gibt-es-nicht").text
    assert "<title>Nicht da – Gestellte Seite</title>" in u
    for verboten in ("description", "canonical", "og:url", "ld+json"):
        assert verboten not in u, verboten
    assert '<meta property="og:locale" content="de_DE">' in u
    assert '<meta property="og:image" content="https://beispiel.invalid/og-image.png">' in u
    # sitemap an der Wurzel: nur Seiten mit «steht in der sitemap», Grundadresse und Pfad, ohne lastmod.
    s = client.get("/sitemap.xml")
    assert s.status_code == 200 and s.headers["content-type"].startswith("application/xml")
    assert s.text.count("<loc>") == 2 and "<loc>https://beispiel.invalid/</loc>" in s.text
    assert "<loc>https://beispiel.invalid/zwei</loc>" in s.text
    assert "lastmod" not in s.text and "/drei" not in s.text
    # Gegenprobe: ohne Tabelle geht die Seite aus wie gebaut (eine Zeile im Log), die sitemap fehlt.
    (ordner / "seiten.json").unlink()
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        ohne = client.get("/zwei")
    assert ohne.status_code == 200 and "<title>neu</title>" in ohne.text and 'content="alt"' in ohne.text
    assert "og:title" not in ohne.text and "canonical" not in ohne.text and '<base href="/">' in ohne.text
    assert any("Tabelle der Seiten" in z.message for z in caplog.records)
    assert client.get("/sitemap.xml").status_code == 404
    # Gegenprobe: eine Tabelle ohne die nötigen Felder gilt als fehlend.
    (ordner / "seiten.json").write_text('{"seiten": [{"pfad": "/"}]}', encoding="utf-8")
    assert "<title>neu</title>" in client.get("/").text


def test_routen_der_seite_unter_api_dz_und_im_schema(ordner, main_mit):
    """Die Routen hängen fest unter ``/api/dz/…`` (bis zum Umschalten nur unter einem eigenen Pfad) und stehen im Schema; eine unbekannte
    Adresse unter ``/api`` bekommt weiter die Seite (Catch-all), die Routen der App bleiben, wo sie waren."""
    from sqlalchemy.exc import OperationalError

    client = main_mit(ordner)
    # Die Route fragt die (hier leere, tabellenlose) Datenbank — sie liefert nicht die Seite.
    with pytest.raises(OperationalError):
        client.get("/api/dz/lage")
    schema = client.get("/openapi.json").json()["paths"]
    for pfad in ("/api/dz/lage", "/api/dz/photovoltaik", "/api/dz/methode", "/api/dz/export/{datei_name}",
                 "/api/health", "/api/stats", "/api/submit"):
        assert pfad in schema, pfad
    # Gegenprobe: eine Adresse unter /api ohne Route bekommt die Seite «nicht gefunden».
    r = client.get("/api/gibt-es-nicht")
    assert r.status_code == 200 and "<title>Nicht da – Gestellte Seite</title>" in r.text
    assert client.get("/api/health").json() == {"status": "ok", "version": "0.1.0"}


def test_vorschaubild_auf_jeder_seite_mit_adresse_und_massen_der_datei(ordner, main_mit, monkeypatch):
    """Jede Seite der echten Tabelle und die Antwort «nicht gefunden» tragen genau ein ``og:image`` (Adresse aus der
    Grundadresse, wie ``canonical``) mit Breite und Höhe der Datei ``frontend/public/og-image.png`` — gelesen aus der
    Datei —, dazu ``og:image:alt``, ``twitter:card`` ``summary_large_image`` und ``twitter:image``. Die Datei geht
    an der Wurzel als ``image/png`` hinaus."""
    bild = _PUBLIC / seitenkopf.BILD
    breite, hoehe = _png_masse(bild)
    assert (breite, hoehe) == (1200, 630)
    tabelle = json.loads((_REPO / "frontend" / "src" / "dz" / "seiten.json").read_text(encoding="utf-8"))
    (ordner / "seiten.json").write_text(json.dumps(tabelle), encoding="utf-8")
    client = main_mit(ordner)
    adresse = "https://energy.raunet.eu/og-image.png"
    urls = [s["pfad"] for s in tabelle["seiten"]] + ["/gibt-es-nicht", "/photovoltaik/?z=12m"]
    for url in urls:
        t = client.get(url).text
        assert t.count('property="og:image"') == 1 and t.count('name="twitter:image"') == 1, url
        assert f'<meta property="og:image" content="{adresse}">' in t, url
        assert f'<meta property="og:image:width" content="{breite}">' in t, url
        assert f'<meta property="og:image:height" content="{hoehe}">' in t, url
        assert f'<meta property="og:image:alt" content="{seitenkopf.BILD_TEXT}">' in t, url
        assert '<meta name="twitter:card" content="summary_large_image">' in t, url
        assert f'<meta name="twitter:image" content="{adresse}">' in t, url
    r = client.get("/og-image.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content == bild.read_bytes()
    # Gegenprobe: stimmen die Maße im Code nicht mit der Datei, fällt es auf (hier eine Breite um ein Pixel daneben).
    monkeypatch.setattr(seitenkopf, "BILD_BREITE", breite + 1)
    daneben = client.get("/").text
    assert f'<meta property="og:image:width" content="{breite}">' not in daneben
    # Gegenprobe: ohne die Datei im Build bekommt die Adresse die Seite «nicht gefunden», kein Bild.
    (ordner / seitenkopf.BILD).unlink()
    weg = client.get("/og-image.png")
    assert weg.status_code == 200 and weg.headers["content-type"].startswith("text/html") and "<title>" in weg.text


def test_dateien_aus_public_an_der_wurzel(ordner, main_mit):
    """Bestätigungs-Datei der Google Search Console, ``robots.txt``, das Tab-Symbol ``favicon.png`` und das Logo im
    Kopf ``eedc-logo.png`` liegen in ``frontend/public/`` (der Build legt sie nach ``static/``) und gehen an der Wurzel
    unverändert hinaus; das alte ``favicon.svg`` gibt es nicht mehr."""
    client = main_mit(ordner)
    google = _PUBLIC / GOOGLE
    assert google.read_text() == f"google-site-verification: {GOOGLE}"
    r = client.get(f"/{GOOGLE}")
    assert r.status_code == 200 and r.content == google.read_bytes() and r.headers["content-type"].startswith("text/html")
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert robots.text == "User-agent: *\nAllow: /\n\nSitemap: https://energy.raunet.eu/sitemap.xml\n"
    for name, masse in (("favicon.png", (64, 64)), ("eedc-logo.png", (128, 128))):
        icon = client.get(f"/{name}")
        assert icon.status_code == 200 and icon.headers["content-type"] == "image/png", name
        assert icon.content == (_PUBLIC / name).read_bytes() and _png_masse(_PUBLIC / name) == masse, name
    assert not (_PUBLIC / "favicon.svg").exists()
    # Gegenprobe: ohne die Datei im Build bekommt die Adresse die Seite «nicht gefunden», nicht die Datei.
    (ordner / GOOGLE).unlink()
    weg = client.get(f"/{GOOGLE}")
    assert weg.status_code == 200 and "google-site-verification" not in weg.text and "Nicht da" in weg.text


def test_tabelle_der_seiten_im_repo():
    """Die echte Tabelle (``frontend/src/dz/seiten.json``): elf Seiten, neun in der Navigation, alle in der sitemap;
    jede Seite trägt Titel und Beschreibung; die Grundadresse ist die öffentliche Adresse ohne Pfad. Die drei Adressen
    der alten ``sitemap.xml`` (``/``, ``/impressum``, ``/datenschutz``) sind Seiten der Tabelle. Der Einstieg
    ``frontend/index.html`` trägt kein ``noindex`` mehr und verweist auf ``/favicon.png``."""
    quelle = _REPO / "frontend" / "src" / "dz" / "seiten.json"
    tabelle = json.loads(quelle.read_text(encoding="utf-8"))
    assert len(tabelle["seiten"]) == 11 and sum(s["navigation"] for s in tabelle["seiten"]) == 9
    assert all(s["sitemap"] and s["titel"].endswith("– eedc Community") and s["beschreibung"] for s in tabelle["seiten"])
    assert tabelle["grundadresse"] == "https://energy.raunet.eu"
    xml = seitenkopf.sitemap(tabelle)
    assert xml.count("<loc>") == 11 and "<loc>https://energy.raunet.eu/datenschutz</loc>" in xml
    for alt in ("/", "/impressum", "/datenschutz"):
        assert seitenkopf.eintrag(tabelle, alt) is not None, alt
        assert f"<loc>https://energy.raunet.eu{alt}</loc>" in xml, alt
    # Gegenprobe: eine Seite aus der sitemap genommen fehlt dort.
    tabelle["seiten"][-1]["sitemap"] = False
    assert seitenkopf.sitemap(tabelle).count("<loc>") == 10
    einstieg = (_REPO / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "noindex" not in einstieg and 'href="/favicon.png"' in einstieg and 'id="dz"' in einstieg
    assert "favicon.svg" not in einstieg
    assert not (_REPO / "frontend" / "dz.html").exists()
