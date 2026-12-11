"""Die Seite an der Wurzel (Schritt A8, Umschalten; Bau-Konzept §1 «Umschalten (H5)»).

Seit dem Umschalten ist der Build von ``frontend/`` (``npm run build`` → ``backend/static/``) die Seite unter ``/``.
Gerufen von ``main.py``:

* :func:`richte_ein` hängt den Router der Seite (``api/dz.py``) fest unter ``/api/dz/…`` ein — im Schema unter
  ``/docs``, die Routen sind öffentlich — und ``/sitemap.xml`` aus der Tabelle der Seiten (``seiten.json`` neben
  ``index.html``, ``dz/seitenkopf.py``). Vor der Catch-all aufrufen; keine Route der App beginnt mit ``/api/dz/``.
* :func:`seite` liefert ``index.html`` für eine Seitenadresse — mit Titel, Beschreibung und den Angaben für
  Verweis-Karten aus der Tabelle (``seitenkopf.kopf_einsetzen``) und ``<base href="/">`` (der Build legt seine Dateien
  relativ ab, ``base: './'``; ohne ``<base>`` lüden die Dateien unter ``/photovoltaik/`` nicht). Eine unbekannte Adresse
  trägt den Titel «nicht gefunden»; der Statuscode bleibt 200 wie bei der Catch-all (``main.py::serve_spa``).

``robots.txt``, die Bestätigungs-Datei der Google Search Console, das Tab-Symbol ``favicon.png``, das Logo im Kopf
``eedc-logo.png`` und das Vorschaubild ``og-image.png`` sind Dateien des Builds
(``frontend/public/``); die Catch-all liefert sie wie jede Datei aus ``static/``.
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response

from dz import seitenkopf

_HEAD = re.compile(r"<head(\s[^>]*)?>", re.IGNORECASE)
BASE = '<base href="/">'


def seite(ordner: Path, adresse: str) -> HTMLResponse:
    """``index.html`` aus ``ordner`` mit dem Kopf der Adresse (ohne Tabelle unverändert) und ``<base href="/">``."""
    html = seitenkopf.kopf_einsetzen((ordner / "index.html").read_text(encoding="utf-8"),
                                     seitenkopf.lade_tabelle(ordner), adresse)
    treffer = _HEAD.search(html)
    return HTMLResponse(html[: treffer.end()] + BASE + html[treffer.end():] if treffer else BASE + html)


def richte_ein(app: FastAPI, ordner: Path) -> None:
    """Router der Seite unter ``/api/dz/…`` und ``/sitemap.xml`` — vor der Catch-all aufrufen."""
    from api.dz import router

    app.include_router(router, prefix="/api")

    @app.get("/sitemap.xml", include_in_schema=False)
    async def sitemap():
        tabelle = seitenkopf.lade_tabelle(ordner)
        if tabelle is None:
            return Response(status_code=404)
        return Response(seitenkopf.sitemap(tabelle), media_type="application/xml")
