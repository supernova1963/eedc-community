"""Gestellte Dateien im Format des Deutschen Wetterdienstes (Schritt A6) — erfundene Werte aus einer einfachen Formel, damit
jede Erwartung im Test nachrechenbar ist. Kein echter Wert des Wetterdienstes.

Format wie die Quelle (``dz/wetterdienst.py``): Zeile 1 Text mit «erstellt am: 20301202» (hier mit «für» in Latin-1, damit
der Zeichensatz geprüft ist), Zeile 2 ``Jahr;Monat;<17 Spalten>;``, je Jahr eine Zeile mit Leerzeichen vor den Werten und
``;`` am Ende, Zeilenende CRLF; Jahre 1991 bis 2030, die Dezember-Dateien ohne das letzte Jahr (der laufende Monat fehlt).

Formel je Spalte ``i`` (Stelle in ``wetterdienst.SPALTEN``), Jahr ``j`` und Monat ``m``:

* Sonnenschein ``100 + 10·m + i + (2·j − 4011)`` Stunden — das Mittel 1991–2020 ist genau ``100 + 10·m + i``;
* Temperatur ``m + 0,1·i + 0,1·(2·j − 4011)`` Grad — das Mittel 1991–2020 ist genau ``m + 0,1·i``.
"""

from __future__ import annotations

from dz import wetterdienst

STAND = "20301202"
LETZTES_JAHR = 2030


def sonnenschein(i: int, jahr: int, monat: int) -> float:
    return 100 + 10 * monat + i + (2 * jahr - 4011)


def temperatur(i: int, jahr: int, monat: int) -> float:
    return round(monat + 0.1 * i + 0.1 * (2 * jahr - 4011), 2)


def mittel_sonnenschein(i: int, monat: int) -> float:
    return 100 + 10 * monat + i


def mittel_temperatur(i: int, monat: int) -> float:
    return monat + 0.1 * i


def spalte(name: str) -> int:
    return wetterdienst.SPALTEN.index(name)


def datei(reihe: str, monat: int, *, stand: str = STAND, spalten: tuple[str, ...] = wetterdienst.SPALTEN,
          aendern=None) -> bytes:
    """Eine Datei; ``aendern(jahr, i, text) -> text`` stellt einzelne Felder (etwa Text statt Zahl oder eine Lücke)."""
    formel = sonnenschein if reihe == wetterdienst.SONNENSCHEIN else temperatur
    zeilen = [f"Zeitreihen für Gebietsmittel für Bundesländer, erstellt am: {stand}",
              "Jahr;Monat;" + ";".join(spalten) + ";"]
    bis = LETZTES_JAHR - 1 if monat == 12 else LETZTES_JAHR
    for jahr in range(1991, bis + 1):
        felder = []
        for i in range(len(spalten)):
            text = f"{formel(i, jahr, monat):.2f}"
            if aendern is not None:
                text = aendern(jahr, i, text)
            felder.append(f"{text:>8}")
        zeilen.append(f"{jahr};{monat:02d};" + ";".join(felder) + ";")
    return ("\r\n".join(zeilen) + "\r\n").encode("latin-1")


def dateien(**je_datei) -> dict[str, bytes]:
    """Alle 24 Dateien je Adresse; ``je_datei`` geht an jede Datei (``stand``, ``spalten``, ``aendern``)."""
    return {adresse: datei(reihe, monat, **je_datei) for reihe, monat, adresse in wetterdienst.adressen()}


class Lader:
    """Ein Lader, der aus gestellten Dateien liest und die Anfragen zählt."""

    def __init__(self, inhalte: dict[str, bytes]):
        self.inhalte = inhalte
        self.anfragen: list[str] = []

    async def __call__(self, adresse: str) -> bytes:
        self.anfragen.append(adresse)
        return self.inhalte[adresse]


async def speichern(db) -> wetterdienst.Ergebnis:
    """Die gestellten Reihen in die Testdatenbank (über denselben Abruf)."""
    ergebnis = await wetterdienst.abrufen(db, Lader(dateien()))
    assert ergebnis.ausgang == "neu", ergebnis
    return ergebnis
