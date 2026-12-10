"""Die Catch-all liefert Dateien nur aus ``static/``, sonst ``index.html`` (eedc N-744).

**Die Lage.** ``main.py::serve_spa`` setzte ``static_path / full_path`` ohne
Eingrenzung zusammen. uvicorn dekodiert ``%2e%2e`` zu ``..``, Starlettes
``{full_path:path}`` normalisiert nicht, ``FileResponse`` auch nicht — also
lieferte ``GET /%2e%2e/main.py`` den Quelltext des Servers (dieselbe Klasse
wie im Add-on, #65/F-62).

**Die Regel.** Ausgeliefert wird nur, was nach ``resolve()`` innerhalb von
``static/`` liegt und eine Datei ist; alles andere bekommt ``index.html``.

**Eigene Dateien** («Community-Site: Neu», Schritt A1): ``backend/static/`` liegt
nicht mehr im Git; der Test baut sich eine kleine Oberfläche in einem eigenen
Ordner (``index.html``, ``assets/``, ``robots.txt``) und richtet den Server über
die Einstellung ``oberflaeche_ordner`` darauf aus — grün auf einem frischen
Klon ohne Build, ohne in ``backend/static/`` zu schreiben.

Zwei Ebenen: (a) ``TestClient`` (In-Prozess). httpx normalisiert ein
*literales* ``/../`` schon im Client weg — die Probe ``/../main.py`` erreicht
den Server als ``/main.py`` und zeigt den Defekt deshalb nicht; die kodierten
Formen ``%2e%2e`` und ``..%2f`` dagegen kommen dekodiert als ``../main.py``
bei der Route an. (b) Der echte Server unter uvicorn auf 127.0.0.1 mit
``curl --path-as-is`` — der Weg, den ein Angreifer nimmt.
"""
from __future__ import annotations

import importlib
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parent.parent
_INDEX_KOPF = "<!doctype html>"
_QUELLTEXT_KOPF = '"""\nEEDC Community Server'


@pytest.fixture(scope="module")
def oberflaeche(tmp_path_factory) -> Path:
    """Eine kleine Oberfläche wie der Build: ``index.html``, ``assets/``, eine Datei aus ``public/``."""
    ordner = tmp_path_factory.mktemp("static")
    (ordner / "index.html").write_text("<!doctype html><html><head></head><body>alt</body></html>")
    (ordner / "assets").mkdir()
    (ordner / "assets" / "index-test.js").write_text("console.log('alt')")
    (ordner / "robots.txt").write_text("User-agent: *\nAllow: /\n")
    return ordner


# (a) In-Prozess ---------------------------------------------------------------

@pytest.fixture(scope="module")
def client(oberflaeche):
    """``main`` neu geladen mit dem Testordner; danach wieder mit der Voreinstellung."""
    from fastapi.testclient import TestClient

    from core import settings
    import main

    vorher_ordner, vorher_pfad = settings.oberflaeche_ordner, os.environ.pop("DZ_VORSCHAU_PFAD", None)
    settings.oberflaeche_ordner = str(oberflaeche)
    try:
        # Ohne Kontextmanager: kein Lifespan, keine Datenbank nötig.
        yield TestClient(importlib.reload(main).app)
    finally:
        settings.oberflaeche_ordner = vorher_ordner
        if vorher_pfad is not None:
            os.environ["DZ_VORSCHAU_PFAD"] = vorher_pfad
        importlib.reload(main)


@pytest.mark.parametrize("pfad", ["/../main.py", "/%2e%2e/main.py", "/..%2fmain.py", "/%2e%2e/core/config.py"])
def test_traversal_bekommt_index(client, pfad):
    r = client.get(pfad)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert r.text.lstrip().lower().startswith(_INDEX_KOPF)
    assert "EEDC Community Server" not in r.text


def test_datei_aus_static_wird_geliefert(client, oberflaeche):
    r = client.get("/robots.txt")
    assert r.status_code == 200
    assert r.text == (oberflaeche / "robots.txt").read_text()
    assert client.get("/assets/index-test.js").text == "console.log('alt')"


def test_unbekannter_pfad_bekommt_index(client):
    r = client.get("/irgendwas/tief")
    assert r.status_code == 200
    assert r.text.lstrip().lower().startswith(_INDEX_KOPF)


# (b) Laufzeit: uvicorn + curl --path-as-is -----------------------------------

def _freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _curl(port: int, pfad: str) -> tuple[str, str]:
    """``curl --path-as-is``: Statuszeile+Kopf und Rumpf getrennt."""
    out = subprocess.run(
        ["curl", "-s", "--path-as-is", "-D", "-", f"http://127.0.0.1:{port}{pfad}"],
        capture_output=True, timeout=10, check=True,
    ).stdout  # Bytes: text=True würde \r\n zu \n falten und die Trennung verlieren
    kopf, _, rumpf = out.partition(b"\r\n\r\n")
    return kopf.decode(), rumpf.decode()


@pytest.mark.skipif(shutil.which("curl") is None, reason="curl fehlt")
def test_uvicorn_path_as_is_liefert_index(oberflaeche):
    port = _freier_port()
    env = dict(os.environ, DATABASE_URL="sqlite+aiosqlite:///:memory:", PYTHONDONTWRITEBYTECODE="1",
               OBERFLAECHE_ORDNER=str(oberflaeche))
    env.pop("DZ_VORSCHAU_PFAD", None)
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=_BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                if proc.poll() is not None:
                    pytest.fail("uvicorn ist beim Start beendet")
                time.sleep(0.1)
        else:
            pytest.fail("uvicorn nicht erreichbar")

        for pfad in ("/%2e%2e/main.py", "/..%2fmain.py", "/%2e%2e/core/config.py"):
            kopf, rumpf = _curl(port, pfad)
            assert kopf.startswith("HTTP/1.1 200"), (pfad, kopf)
            assert "content-type: text/html" in kopf.lower(), (pfad, kopf)
            assert rumpf.lstrip().lower().startswith(_INDEX_KOPF), (pfad, rumpf[:80])
            assert not rumpf.startswith(_QUELLTEXT_KOPF), pfad

        kopf, rumpf = _curl(port, "/robots.txt")
        assert rumpf == (oberflaeche / "robots.txt").read_text()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
