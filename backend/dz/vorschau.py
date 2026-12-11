"""Vorschau-Pfad der neuen Seite (Bau-Konzept §1, H1: «Geheimer Pfad am Server»). Entfällt mit dem Umschalten (A8).

Ist ``DZ_VORSCHAU_PFAD`` gesetzt (mindestens 16 Zeichen aus ``A–Z a–z 0–9 - _``), liefert der Server

* unter ``/<Pfad>/api/dz/…`` die neuen Routen (Router ``api/dz.py``),
* unter ``/<Pfad>/assets/…`` die Dateien aus ``backend/static-dz/assets/``,
* unter ``/<Pfad>/`` und jedem anderen Pfad darunter ``backend/static-dz/index.html`` mit eingesetztem
  ``<base href="/<Pfad>/">`` (der Build kennt den Pfad nicht); fehlt die Datei, 404. Seit Schritt A7 mit Titel und
  Beschreibung der Adresse aus der Tabelle der Seiten (``backend/static-dz/seiten.json``, ``dz/seitenkopf.py``),
* unter ``/<Pfad>/sitemap.xml`` die sitemap aus derselben Tabelle — mit den Adressen der Seite, nie mit dem Pfad
  (Schritt A7; bis A8 nur hier erreichbar).

Jede Antwort unter dem Pfad trägt ``X-Robots-Tag: noindex, nofollow`` und ``Referrer-Policy: no-referrer``.
**Ohne gültigen Pfad ist nichts davon erreichbar** — ``/api/dz/…`` fällt wie jeder unbekannte Pfad auf die
alte Oberfläche. Ein ungültiger oder leerer Wert ergibt eine Zeile im Log, ohne den Wert.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic_settings import BaseSettings, SettingsConfigDict

from dz import seitenkopf

_LOG = logging.getLogger("uvicorn.error")
_GUELTIG = re.compile(r"^[A-Za-z0-9_-]{16,}$")
_HEAD = re.compile(r"<head(\s[^>]*)?>", re.IGNORECASE)

#: Build-Ordner der neuen Oberfläche (Schritt A2: ``frontend/vite.dz.config.ts``).
ORDNER = Path(__file__).resolve().parent.parent / "static-dz"

_KOPFZEILEN = ((b"x-robots-tag", b"noindex, nofollow"), (b"referrer-policy", b"no-referrer"))


class _Einstellung(BaseSettings):
    dz_vorschau_pfad: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


def vorschau_pfad() -> str | None:
    """Der gültige Vorschau-Pfad aus ``DZ_VORSCHAU_PFAD`` — oder ``None`` (mit einer Zeile im Log)."""
    pfad = _Einstellung().dz_vorschau_pfad.strip()
    if not pfad:
        _LOG.info("Vorschau «Community-Site: Neu» aus (DZ_VORSCHAU_PFAD nicht gesetzt)")
        return None
    if not _GUELTIG.match(pfad):
        _LOG.warning("Vorschau «Community-Site: Neu» aus: DZ_VORSCHAU_PFAD ungültig "
                     "(mindestens 16 Zeichen aus A–Z a–z 0–9 - _)")
        return None
    return pfad


class _VorschauKopfzeilen:
    """ASGI-Middleware: jede Antwort unter ``/<Pfad>`` trägt die zwei Kopfzeilen."""

    def __init__(self, app, praefix: str):
        self.app = app
        self.praefix = praefix

    async def __call__(self, scope, receive, send):
        pfad = scope.get("path", "") if scope["type"] == "http" else ""
        if not (pfad == self.praefix or pfad.startswith(self.praefix + "/")):
            await self.app(scope, receive, send)
            return

        async def senden(nachricht):
            if nachricht["type"] == "http.response.start":
                kopf = [(k, v) for k, v in nachricht.get("headers", []) if k.lower() not in dict(_KOPFZEILEN)]
                nachricht = {**nachricht, "headers": [*kopf, *_KOPFZEILEN]}
            await send(nachricht)

        await self.app(scope, receive, senden)


def _innerhalb(ordner: Path, teil: str) -> Path | None:
    """Datei unter ``ordner`` — nur, was aufgelöst innerhalb liegt (Traversal-Schutz wie ``serve_spa``)."""
    gesucht = (ordner / teil).resolve()
    if gesucht.is_relative_to(ordner.resolve()) and gesucht.is_file():
        return gesucht
    return None


def _seite(ordner: Path, pfad: str, adresse: str = "/") -> Response:
    index = ordner / "index.html"
    if not index.is_file():
        return Response(status_code=404)
    html = seitenkopf.kopf_einsetzen(index.read_text(encoding="utf-8"), seitenkopf.lade_tabelle(ordner), adresse)
    base = f'<base href="/{pfad}/">'
    treffer = _HEAD.search(html)
    html = html[: treffer.end()] + base + html[treffer.end():] if treffer else base + html
    return HTMLResponse(html)


def richte_vorschau_ein(app: FastAPI, pfad: str | None = None, ordner: Path | None = None) -> bool:
    """Router, Dateien und Seite unter dem Vorschau-Pfad einhängen — vor der Catch-all aufrufen.

    ``pfad``/``ordner`` nur für Tests; sonst ``DZ_VORSCHAU_PFAD`` und :data:`ORDNER`. Gibt zurück, ob die
    Vorschau eingerichtet ist.
    """
    if pfad is None:
        pfad = vorschau_pfad()
    elif not _GUELTIG.match(pfad):
        _LOG.warning("Vorschau «Community-Site: Neu» aus: Pfad ungültig (mindestens 16 Zeichen aus A–Z a–z 0–9 - _)")
        pfad = None
    if pfad is None:
        return False
    ordner = ordner or ORDNER

    from api.dz import router

    # Nicht im Schema: /docs und /openapi.json sind öffentlich und nennten sonst den Pfad.
    app.include_router(router, prefix=f"/{pfad}/api", include_in_schema=False)

    @app.get(f"/{pfad}/assets/{{datei:path}}", include_in_schema=False)
    async def vorschau_datei(datei: str):
        gefunden = _innerhalb(ordner / "assets", datei)
        return FileResponse(gefunden) if gefunden else Response(status_code=404)

    @app.get(f"/{pfad}/sitemap.xml", include_in_schema=False)
    async def vorschau_sitemap():
        tabelle = seitenkopf.lade_tabelle(ordner)
        if tabelle is None:
            return Response(status_code=404)
        return Response(seitenkopf.sitemap(tabelle), media_type="application/xml")

    @app.get(f"/{pfad}", include_in_schema=False)
    @app.get(f"/{pfad}/{{rest:path}}", include_in_schema=False)
    async def vorschau_seite(rest: str = ""):
        return _seite(ordner, pfad, rest)

    app.add_middleware(_VorschauKopfzeilen, praefix=f"/{pfad}")
    return True
