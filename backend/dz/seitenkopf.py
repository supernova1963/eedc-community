"""Titel, Beschreibung und sitemap der neuen Seite aus der Tabelle der Seiten (Schritt A7, Punkte 7 und 8).

Die Tabelle legt der Build der Oberfläche neben ``index.html`` (``frontend/src/dz/seiten.json`` →
``backend/static/seiten.json``; im Image gibt es den Quell-Ordner der Oberfläche nicht). Gerufen von ``dz/wurzel.py``
(seit dem Umschalten, Schritt A8); die Adresse der Seite kommt ohne Anfrage-Teil herein oder wird hier davon befreit.

* :func:`kopf_einsetzen` setzt ``<title>``, ``meta description``, ``canonical``, ``og:title``, ``og:description``,
  ``og:url``, ``og:type``, ``og:locale`` (``de_DE``), ``og:site_name``, das Vorschaubild (``og:image`` mit Breite,
  Höhe und ``og:image:alt``, ``twitter:image``) und ``twitter:card`` (``summary_large_image``) in die ausgelieferte
  Seite, HTML-sicher; ``canonical``, ``og:url`` und die Adresse des Bilds aus der Grundadresse der Tabelle. Die
  Startseite trägt dazu einen Block JSON-LD ``WebSite`` (Name, Adresse, Sprache). Eine unbekannte Adresse trägt den
  Titel «nicht gefunden», keine Beschreibung, kein ``canonical``, kein ``og:url`` — was nur zu einer Seite gehört,
  fehlt; was für die ganze Seite gilt (``og:site_name``, ``og:locale``, das Vorschaubild), steht auch dort.
  Das Vorschaubild (11.12.2026, Variante A1 des Entwurfs, abgenommen von Gernot) ist ``frontend/public/og-image.png``
  (1200 × 630, ohne Zahlen; Quelle ``frontend/vorschaubild/og-image.html``); der Build legt es nach ``static/``, die
  Catch-all liefert es als Datei. Breite und Höhe hier stehen fest und werden im Test gegen die Datei geprüft.
  Kein ``Dataset``-Block: jede Angabe darin müsste aus einem abgenommenen Text oder aus der Route «Methode» stammen —
  eine Beschreibung der Daten trägt keine von beiden.
* :func:`sitemap` baut ``sitemap.xml``: je Seite mit «steht in der sitemap» eine Adresse aus Grundadresse und Pfad,
  ohne ``lastmod``.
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

#: Vorschaubild beim Teilen eines Links: Datei im Build-Ordner (aus ``frontend/public/``), Maße in Pixeln, Text.
BILD = "og-image.png"
BILD_BREITE = 1200
BILD_HOEHE = 630
BILD_TEXT = "eedc Community: Was Photovoltaik-Anlagen mit eedc erzeugen, speichern, verheizen und verfahren."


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


def adresse_der_seite(tabelle: dict, s: dict) -> str:
    """Die öffentliche Adresse einer Seite der Tabelle: Grundadresse und Pfad (wie in ``sitemap.xml``)."""
    return tabelle["grundadresse"].rstrip("/") + s["pfad"]


def adresse_des_bilds(tabelle: dict) -> str:
    """Die öffentliche Adresse des Vorschaubilds: Grundadresse und Dateiname (wie ``canonical``)."""
    return tabelle["grundadresse"].rstrip("/") + "/" + BILD


def _website(tabelle: dict) -> str:
    """Block JSON-LD ``WebSite`` der Startseite: Name, Adresse, Sprache — nur Angaben aus der Tabelle."""
    daten = {"@context": "https://schema.org", "@type": "WebSite", "name": tabelle["seitenname"],
             "url": tabelle["grundadresse"].rstrip("/") + "/", "inLanguage": "de-DE"}
    text = json.dumps(daten, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{text}</script>'


def kopfzeilen(tabelle: dict, adresse: str) -> str:
    """Die Zeilen für den Kopf der Seite (``<title>``, ``canonical``, die ``meta``-Zeilen, JSON-LD), HTML-sicher."""
    s = eintrag(tabelle, adresse)
    titel = s["titel"] if s else tabelle["unbekannt"]
    zeilen = [f"<title>{escape(titel, quote=False)}</title>"]
    bild = adresse_des_bilds(tabelle)
    meta = [("property", "og:title", titel), ("property", "og:type", "website"), ("property", "og:locale", "de_DE"),
            ("property", "og:site_name", tabelle["seitenname"]), ("property", "og:image", bild),
            ("property", "og:image:width", str(BILD_BREITE)), ("property", "og:image:height", str(BILD_HOEHE)),
            ("property", "og:image:alt", BILD_TEXT), ("name", "twitter:card", "summary_large_image"),
            ("name", "twitter:image", bild)]
    if s:
        url = adresse_der_seite(tabelle, s)
        meta[1:1] = [("property", "og:description", s["beschreibung"]), ("property", "og:url", url)]
        zeilen.append(f'<meta name="description" content="{escape(s["beschreibung"], quote=True)}">')
        zeilen.append(f'<link rel="canonical" href="{escape(url, quote=True)}">')
    zeilen += [f'<meta {art}="{name}" content="{escape(wert, quote=True)}">' for art, name, wert in meta]
    if s and s["pfad"] == "/":
        zeilen.append(_website(tabelle))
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
    urls = "".join(f"<url><loc>{xml_escape(adresse_der_seite(tabelle, s))}</loc></url>\n"
                   for s in tabelle["seiten"] if s.get("sitemap"))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "</urlset>\n")
