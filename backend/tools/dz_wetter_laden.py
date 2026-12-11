"""Die Reihen des Deutschen Wetterdienstes in die lokale Kopie laden — «Community-Site: Neu», Schritt A6.

Aufruf (in ``backend/``, mit ``backend/venv``)::

    python -m tools.dz_wetter_laden <Ordner>

``<Ordner>``: die 24 Dateien der Quelle (``sd_01.txt`` … ``sd_12.txt``, ``tm_01.txt`` … ``tm_12.txt``), einmal geladen
außerhalb des Repos (Auftrag A6, §11). Das Werkzeug läuft **nur** gegen die lokale PostgreSQL-Kopie (Zugang wie
``tools/dz_nachmessung.py``), legt dort nur die zwei Tabellen ``oeffentliche_reihen`` und ``oeffentliche_quellen`` an, wenn
sie fehlen, und lädt über denselben Abruf wie der Server (``dz/wetterdienst.abrufen``) mit einem Lader, der aus dem Ordner
liest — keine Verbindung nach außen. Sonst ändert es in der Kopie nichts. Ausgabe ohne Werte der Reihe.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path


def ordner_lader(ordner: Path):
    """Lader (Adresse → Inhalt) aus dem Ordner: ``…/regional_averages_sd_06.txt`` → ``sd_06.txt``."""

    async def lader(adresse: str) -> bytes:
        name = adresse.rsplit("/", 1)[-1].removeprefix("regional_averages_")
        datei = ordner / name
        if not datei.is_file():
            raise FileNotFoundError(f"{name} fehlt in {ordner}")
        return datei.read_bytes()

    return lader


async def _laden(ordner: Path) -> int:
    from tools.dz_nachmessung import KopieFehlt, _kopie_pruefen, _zugang_setzen

    try:
        _zugang_setzen(vorschau=False)
    except KopieFehlt as fehler:
        print(fehler, file=sys.stderr)
        return 2
    os.environ["DZ_WETTERDIENST_ABRUF"] = "aus"
    from sqlalchemy.ext.asyncio import AsyncSession

    from core.database import engine
    from dz import wetterdienst as wd

    try:
        await _kopie_pruefen(engine)
    except KopieFehlt as fehler:
        print(fehler, file=sys.stderr)
        return 2
    async with engine.begin() as conn:
        await conn.run_sync(wd.Base.metadata.create_all,
                            tables=[wd.OeffentlicheReihe.__table__, wd.OeffentlicheQuelle.__table__])
    async with AsyncSession(engine, expire_on_commit=False) as db:
        ergebnis = await wd.abrufen(db, ordner_lader(ordner))
    await engine.dispose()
    print(f"Wetterdienst → Kopie: {ergebnis.ausgang}, {ergebnis.anfragen} Dateien gelesen, Stand "
          f"{ergebnis.stand.isoformat() if ergebnis.stand else '—'}, {ergebnis.neu} neu, {ergebnis.geaendert} geändert"
          + (f"; Fehler: {ergebnis.fehler}" if ergebnis.fehler else ""))
    return 0 if ergebnis.ausgang != "fehler" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.dz_wetter_laden", description=__doc__.splitlines()[0])
    parser.add_argument("ordner", type=Path)
    args = parser.parse_args(argv)
    return asyncio.run(_laden(args.ordner.expanduser()))


if __name__ == "__main__":
    sys.exit(main())
