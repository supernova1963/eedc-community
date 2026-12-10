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
