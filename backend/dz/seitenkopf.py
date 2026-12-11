"""Titel, Beschreibung und sitemap der neuen Seite aus der Tabelle der Seiten (Schritt A7, Punkte 7 und 8).

Die Tabelle legt der Build der neuen Oberfläche neben ``index.html`` (``frontend/src/dz/seiten.json`` →
``backend/static-dz/seiten.json``; im Image gibt es den Quell-Ordner der Oberfläche nicht). Gerufen von
``dz/vorschau.py``; so gebaut, dass das Umschalten (A8) es für die Wurzel weiterverwendet: kein Wissen über den
Vorschau-Pfad hier, die Adresse der Seite kommt ohne Pfad-Anfang herein.

* :func:`kopf_einsetzen` setzt ``<title>``, ``meta description``, ``og:title``, ``og:description``, ``og:type``,
  ``og:site_name`` und ``twitter:card`` (``summary``) in die ausgelieferte Seite, HTML-sicher. Eine unbekannte Adresse
  trägt den Titel «nicht gefunden» und keine Beschreibung. Kein ``canonical``, kein ``og:url``, kein ``og:image`` —
  das setzt A8.
* :func:`sitemap` baut ``sitemap.xml``: je Seite mit «steht in der sitemap» eine Adresse aus Grundadresse und Pfad,
  ohne ``lastmod`` — nie mit dem Vorschau-Pfad (der Aufrufer reicht keinen herein).
* Fehlt die Tabelle oder ist sie nicht lesbar: :func:`lade_tabelle` gibt ``None`` und schreibt eine Zeile ins Log; die
  Seite geht dann aus wie vor A7.
"""

from __future__ import annotations

import json
import logging
import re
from html import escape
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

_LOG = logging.getLogger("uvicorn.error")
_TITEL = re.compile(r"<title>.*?</title>", re.IGNORECASE | re.DOTALL)
_BESCHREIBUNG_ALT = re.compile(r'<meta\s+name="description"[^>]*>\s*', re.IGNORECASE)
_HEAD = re.compile(r"<head(\s[^>]*)?>", re.IGNORECASE)

#: Name der Tabelle im Build-Ordner.
DATEI = "seiten.json"


def lade_tabelle(ordner: Path) -> dict | None:
    """Die Tabelle der Seiten aus dem Build-Ordner — ``None`` (mit einer Zeile im Log), wenn sie fehlt oder nicht passt."""
    datei = ordner / DATEI
    try:
        tabelle = json.loads(datei.read_text(encoding="utf-8"))
        if not ({"grundadresse", "seitenname", "unbekannt", "seiten"} <= set(tabelle)
                and all({"pfad", "titel", "beschreibung"} <= set(s) for s in tabelle["seiten"])):
            raise ValueError("Form der Tabelle")
    except (OSError, ValueError, TypeError):
        _LOG.warning("Tabelle der Seiten fehlt oder ist nicht lesbar (%s) — Seite ohne Titel und Beschreibung", DATEI)
        return None
    return tabelle


def _normal(adresse: str) -> str:
    """Adresse der Seite ohne Pfad-Anfang: «/», «/photovoltaik» — ohne Schrägstrich am Ende, ohne Anfrage."""
    return "/" + adresse.split("?", 1)[0].strip("/")


def eintrag(tabelle: dict, adresse: str) -> dict | None:
    """Der Eintrag der Tabelle zu einer Adresse — ``None`` für eine unbekannte."""
    gesucht = _normal(adresse)
    return next((s for s in tabelle["seiten"] if s["pfad"] == gesucht), None)


def kopfzeilen(tabelle: dict, adresse: str) -> str:
    """Die Zeilen für den Kopf der Seite (``<title>`` und die ``meta``-Zeilen), HTML-sicher."""
    s = eintrag(tabelle, adresse)
    titel = s["titel"] if s else tabelle["unbekannt"]
    zeilen = [f"<title>{escape(titel, quote=False)}</title>"]
    meta = [("property", "og:title", titel), ("property", "og:type", "website"),
            ("property", "og:site_name", tabelle["seitenname"]), ("name", "twitter:card", "summary")]
    if s:
        meta[1:1] = [("property", "og:description", s["beschreibung"])]
        zeilen.append(f'<meta name="description" content="{escape(s["beschreibung"], quote=True)}">')
    zeilen += [f'<meta {art}="{name}" content="{escape(wert, quote=True)}">' for art, name, wert in meta]
    return "".join(zeilen)


def kopf_einsetzen(html: str, tabelle: dict | None, adresse: str) -> str:
    """``html`` mit Titel und Beschreibung der Adresse; ohne Tabelle unverändert."""
    if tabelle is None:
        return html
    neu = kopfzeilen(tabelle, adresse)
    html = _BESCHREIBUNG_ALT.sub("", html)
    if _TITEL.search(html):
        return _TITEL.sub(lambda _: neu, html, count=1)
    treffer = _HEAD.search(html)
    return html[: treffer.end()] + neu + html[treffer.end():] if treffer else neu + html


def sitemap(tabelle: dict) -> str:
    """``sitemap.xml``: je Seite mit «steht in der sitemap» Grundadresse und Pfad, ohne ``lastmod``."""
    basis = tabelle["grundadresse"].rstrip("/")
    urls = "".join(f"<url><loc>{xml_escape(basis + s['pfad'])}</loc></url>\n"
                   for s in tabelle["seiten"] if s.get("sitemap"))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "</urlset>\n")
