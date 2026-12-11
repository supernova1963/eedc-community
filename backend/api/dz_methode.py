"""Route «Methode» der neuen Seite (Schritt A7) — am Router ``api/dz.py``: die kleine Antwort für «Daten und Methode»,
«Datenschutz» und «Impressum». Ohne Filter.

* ``kopf`` wie in jeder Antwort (mit ``mindestgruppe`` und ``quartile_ab`` — die Schwellen-Sätze der Seiten entstehen
  daraus in ``wert.tsx``),
* ``quelle``: der Block der öffentlichen Reihe wie auf den anderen Seiten (Name, Lizenz, Adresse, Stand, Status aus
  ``oeffentliche_quellen``) — **ohne einen Wert der Reihe**; fehlt sie, ``status`` ``fehlt`` mit 200,
* ``groessenklassen``: die Reihe der Größenklassen der Anlage mit ihren Grenzen aus ``gruppen.GROESSE`` (jede Rohklasse,
  von unten; die Filterzeile legt sie am Bestand zusammen, ``gruppen.zusammengelegte_reihe``),
* ``offene_daten``: die Dateien der Route ``/api/dz/export`` (Name und Formate, aus ``api/dz_export.py``).
"""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from api import dz_export
from core.database import get_db
from dz import gruppen, wetterdienst
from dz.bestand import lade_bestand
from dz.filter import optionen
from dz.seite import kopf


def groessenklassen() -> dict:
    """Die Rohklassen der Größe mit ihren Grenzen (obere Grenze gehört zur unteren Klasse, «bis einschließlich»)."""
    reihe = gruppen.GROESSE
    return {"einheit": reihe.einheit, "grenzen": list(reihe.grenzen),
            "klassen": [{"klasse": (k := reihe.spanne(i, i)).schluessel, "name": k.name, "ueber": reihe.unten(i),
                         "bis": reihe.oben(i)} for i in range(reihe.anzahl)]}


def offene_daten() -> list[dict]:
    return [{"name": name, "formate": list(dz_export.ENDUNGEN)} for name in dz_export.DATEIEN]


async def get_methode(db: AsyncSession = Depends(get_db)):
    """Seiten «Daten und Methode», «Datenschutz» und «Impressum»: Kopf, Quelle, Größenklassen, offene Dateien."""
    bestand = await lade_bestand(db)
    reihen = await wetterdienst.lade_reihen(db)
    return {
        "kopf": kopf(bestand, optionen(bestand)),
        "quelle": reihen.quelle(),
        "groessenklassen": groessenklassen(),
        "offene_daten": offene_daten(),
    }
