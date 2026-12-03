"""Doppelte Einträge einer Anlage zusammenführen — einmalig, Trockenlauf als Voreinstellung.

**Anlass: eedc N-833 (3.12.2026).** Bis zum Server-Stand mit
``core/anlage_wiedererkennung.py`` entstand bei jeder Änderung von kWp,
Installationsjahr oder Region ein zweiter Eintrag; der alte blieb stehen und
zählte in Schnitt, Median, Ranglisten und in der Zahl der Anlagen mit. Gemessen
am 3.12.2026: 58 von 198 Einträgen in 25 Gruppen mit wortgleichen Monaten.

**Was das Werkzeug tut.** Es bildet Gruppen nach derselben Regel wie das Senden
(:func:`core.anlage_wiedererkennung.ist_dieselbe_anlage`): zwei Einträge gehören
zusammen, wenn genug ihrer gemeinsamen Monate wortgleich sind; Gruppen sind die
Zusammenhangskomponenten dieser Paare. **Sicher** ist eine Gruppe nur, wenn
jedes Paar in ihr, das gemeinsame Monate hat, die Regel selbst erfüllt — eine
Kette A–B–C, in der A und C einander widersprechen, ist unsicher. Je sicherer
Gruppe überlebt der zuletzt gepflegte Eintrag (jüngster Monat, dann
``aktualisiert_am``, dann die höhere Nummer); die Kennungen der übrigen und ihre
Aliasse werden Aliasse des Überlebenden, ihre Einträge und Monatswerte gelöscht.

**Was es nicht tut.** Unsichere Gruppen und lose Paare (wortgleiche Monate, aber
unter der Schwelle) werden nur aufgelistet, nicht angefasst. Wer nach Prüfung
eine davon zusammenführen will, nennt sie ausdrücklich mit ``--gruppe``; wer eine
sichere auslassen will, mit ``--auslassen``. ``--gruppe`` erweitert eine sichere
Gruppe, in der einer der genannten Einträge schon steht (``--gruppe 21,30`` bei
der sicheren Gruppe 5, 21 ⇒ 5, 21, 30). Kennungen erscheinen nie in der
Ausgabe — Nummer und Region genügen. Der Überlebende übernimmt das früheste
``erstellt_am`` der Gruppe.

**Aufruf** (in ``backend/``, ``DATABASE_URL`` zeigt auf die Datenbank)::

    python -m tools.doppelte_bereinigen                      # Trockenlauf, schreibt nichts (auch kein Schema)
    python -m tools.doppelte_bereinigen --schreiben          # eine Transaktion
    python -m tools.doppelte_bereinigen --gruppe 62,65,118 --auslassen 152

Im Container: ``docker exec -w /app eedc-community-api python -m tools.doppelte_bereinigen``.
⚠ Vor ``--schreiben`` eine Sicherung der Datenbank ziehen (``pg_dump``).
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import delete, func, inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.anlage_wiedererkennung import ist_dieselbe_anlage, monats_schluessel
from models import Anlage, AnlageAlias, Monatswert

Schluessel = tuple[int, int]


@dataclass
class Eintrag:
    id: int
    region: str
    kwp: float
    installation_jahr: int | None
    erstellt_am: datetime | None
    aktualisiert_am: datetime | None
    monate: dict[Schluessel, tuple] = field(default_factory=dict)

    @property
    def letzter_monat(self) -> Schluessel:
        return max(self.monate) if self.monate else (0, 0)


@dataclass
class Paar:
    a: int
    b: int
    gemeinsam: int
    gleich: int

    @property
    def passt(self) -> bool:
        return ist_dieselbe_anlage(self.gemeinsam, self.gleich)


@dataclass
class Gruppe:
    ids: list[int]
    sicher: bool
    ueberlebender: int
    widersprueche: list[Paar]
    ausdruecklich: bool = False

    @property
    def zu_loeschen(self) -> list[int]:
        return [i for i in self.ids if i != self.ueberlebender]


async def lade(db: AsyncSession) -> dict[int, Eintrag]:
    """Alle Einträge mit ihren Monaten (nur die drei Vergleichswerte), ohne Kennung."""
    eintraege = {
        a.id: Eintrag(a.id, a.region, a.kwp, a.installation_jahr,
                      a.erstellt_am, a.aktualisiert_am)
        for a in (await db.execute(select(
            Anlage.id, Anlage.region, Anlage.kwp, Anlage.installation_jahr,
            Anlage.erstellt_am, Anlage.aktualisiert_am,
        ))).all()
    }
    for mw in (await db.execute(select(
        Monatswert.anlage_id, Monatswert.jahr, Monatswert.monat,
        Monatswert.ertrag_kwh, Monatswert.einspeisung_kwh, Monatswert.netzbezug_kwh,
    ))).all():
        if mw.anlage_id in eintraege:
            eintraege[mw.anlage_id].monate[(mw.jahr, mw.monat)] = monats_schluessel(mw)
    return eintraege


def paare_bilden(eintraege: dict[int, Eintrag]) -> dict[tuple[int, int], Paar]:
    """Jedes Paar mit gemeinsamen Monaten — Zahl gemeinsamer und wortgleicher."""
    paare: dict[tuple[int, int], Paar] = {}
    for a, b in itertools.combinations(sorted(eintraege), 2):
        ma, mb = eintraege[a].monate, eintraege[b].monate
        gemeinsam = ma.keys() & mb.keys()
        if gemeinsam:
            gleich = sum(1 for k in gemeinsam if ma[k] == mb[k])
            paare[(a, b)] = Paar(a, b, len(gemeinsam), gleich)
    return paare


def ueberlebender(eintraege: dict[int, Eintrag], ids: list[int]) -> int:
    """Der zuletzt gepflegte Eintrag: jüngster Monat, dann ``aktualisiert_am``, dann Nummer."""
    return max(ids, key=lambda i: (
        eintraege[i].letzter_monat, eintraege[i].aktualisiert_am or datetime.min, i,
    ))


def _komponenten(ids: list[int], kanten: list[tuple[int, int]]) -> list[list[int]]:
    eltern = {i: i for i in ids}

    def wurzel(x: int) -> int:
        while eltern[x] != x:
            eltern[x] = eltern[eltern[x]]
            x = eltern[x]
        return x

    for a, b in kanten:
        eltern[wurzel(a)] = wurzel(b)
    gruppen: dict[int, list[int]] = {}
    for i in ids:
        gruppen.setdefault(wurzel(i), []).append(i)
    return sorted(sorted(g) for g in gruppen.values() if len(g) > 1)


def finde_gruppen(
    eintraege: dict[int, Eintrag],
    paare: dict[tuple[int, int], Paar],
    zusaetzlich: list[list[int]] | None = None,
) -> tuple[list[Gruppe], list[Paar]]:
    """Gruppen nach der Regel (plus ausdrücklich genannte) und die losen Paare."""
    kanten = [(p.a, p.b) for p in paare.values() if p.passt]
    gruppen: list[Gruppe] = []
    in_gruppe: set[int] = set()
    for ids in _komponenten(sorted(eintraege), kanten):
        widersprueche = [
            paare[(a, b)] for a, b in itertools.combinations(ids, 2)
            if (a, b) in paare and not paare[(a, b)].passt
        ]
        gruppen.append(Gruppe(ids, not widersprueche,
                              ueberlebender(eintraege, ids), widersprueche))
        in_gruppe.update(ids)
    for ids in zusaetzlich or []:
        ids = sorted(set(ids))
        unbekannt = [i for i in ids if i not in eintraege]
        if unbekannt or len(ids) < 2:
            raise SystemExit(f"--gruppe {ids}: unbekannte Einträge {unbekannt} oder weniger als zwei")
        # Eine ausdrücklich genannte Gruppe ERWEITERT jede sichere Gruppe, mit der
        # sie sich überschneidet (Lauf am 3.12.2026: `--gruppe a,b` ersetzte die
        # sichere Gruppe von a und nahm ihre übrigen Einträge heraus — im ersten
        # Trockenlauf fehlten fünf Löschungen). Eine unsichere Gruppe wird nicht
        # erweitert, sondern ersetzt: ihre nicht genannten Einträge bleiben
        # unberührt, nur was genannt ist, wird zusammengeführt.
        beruehrt = [g for g in gruppen if set(g.ids) & set(ids)]
        for g in beruehrt:
            if g.sicher:
                ids = sorted(set(ids) | set(g.ids))
        gruppen = [g for g in gruppen if g not in beruehrt]
        gruppen.append(Gruppe(ids, True, ueberlebender(eintraege, ids), [], ausdruecklich=True))
        in_gruppe.update(ids)
    lose = [
        p for p in paare.values()
        if p.gleich >= 1 and not p.passt
        and not any({p.a, p.b} <= set(g.ids) for g in gruppen)
    ]
    return sorted(gruppen, key=lambda g: g.ids), sorted(lose, key=lambda p: (p.a, p.b))


async def alias_tabelle_vorhanden(db: AsyncSession) -> bool:
    """Läuft der Server schon mit N-833? Erst dann gibt es ``anlage_aliase``."""
    return await db.run_sync(
        lambda s: inspect(s.connection()).has_table(AnlageAlias.__tablename__)
    )


async def zaehlen(db: AsyncSession) -> dict[str, int]:
    aliase = (
        (await db.execute(select(func.count(AnlageAlias.id)))).scalar_one()
        if await alias_tabelle_vorhanden(db) else 0
    )
    return {
        "anlagen": (await db.execute(select(func.count(Anlage.id)))).scalar_one(),
        "monatswerte": (await db.execute(select(func.count(Monatswert.id)))).scalar_one(),
        "aliase": aliase,
    }


async def zusammenfuehren(db: AsyncSession, gruppe: Gruppe) -> None:
    """Die übrigen Einträge der Gruppe in den Überlebenden falten (ohne Commit).

    Der Überlebende übernimmt das früheste ``erstellt_am`` der Gruppe — seit
    dann ist die Anlage dabei (am 3.12.2026 von Hand nachgetragen).
    ``aktualisiert_am`` bleibt, wie es war (sonst setzte ``onupdate`` die
    Uhrzeit des Laufs).
    """
    ziel = gruppe.ueberlebender
    frueheste = (await db.execute(
        select(func.min(Anlage.erstellt_am)).where(Anlage.id.in_(gruppe.ids))
    )).scalar_one()
    if frueheste is not None:
        await db.execute(
            update(Anlage).where(Anlage.id == ziel)
            .values(erstellt_am=frueheste, aktualisiert_am=Anlage.aktualisiert_am)
        )
    for alt in gruppe.zu_loeschen:
        kennung = (await db.execute(
            select(Anlage.anlage_hash).where(Anlage.id == alt)
        )).scalar_one()
        # Erst die Aliasse umhängen — sonst nähme sie die Löschung (CASCADE) mit.
        await db.execute(
            update(AnlageAlias).where(AnlageAlias.anlage_id == alt).values(anlage_id=ziel)
        )
        await db.execute(delete(Monatswert).where(Monatswert.anlage_id == alt))
        await db.execute(delete(Anlage).where(Anlage.id == alt))
        db.add(AnlageAlias(alias_hash=kennung, anlage_id=ziel, quelle="bereinigung"))
        await db.flush()


def _monat(s: Schluessel) -> str:
    return f"{s[1]:02d}/{s[0]}" if s != (0, 0) else "—"


def _zeit(t: datetime | None) -> str:
    return t.strftime("%Y-%m-%d") if t else "—"


def bericht(eintraege: dict[int, Eintrag], gruppen: list[Gruppe], lose: list[Paar],
            paare: dict[tuple[int, int], Paar]) -> str:
    """Klartext-Tabelle je Gruppe — Nummer, Region, kWp, Monate, letzter Monat, aktualisiert."""
    zeilen: list[str] = []
    for titel, auswahl in (("SICHERE GRUPPEN", [g for g in gruppen if g.sicher]),
                           ("UNSICHERE GRUPPEN (nicht angefasst)", [g for g in gruppen if not g.sicher])):
        zeilen.append(f"== {titel}: {len(auswahl)} Gruppen, {sum(len(g.ids) for g in auswahl)} Einträge")
        for g in auswahl:
            kopf = "ausdrücklich genannt" if g.ausdruecklich else ""
            zeilen.append(f"-- Gruppe {', '.join(map(str, g.ids))} {kopf}".rstrip())
            for i in g.ids:
                e = eintraege[i]
                rolle = "überlebt" if i == g.ueberlebender else ("löschen" if g.sicher else "")
                zeilen.append(
                    f"   #{i:<4} {e.region} {e.kwp:>6.1f} kWp  Jahr {e.installation_jahr or '—'}  "
                    f"{len(e.monate):>3} Monate  letzter {_monat(e.letzter_monat):>7}  "
                    f"aktualisiert {_zeit(e.aktualisiert_am)}  {rolle}".rstrip()
                )
            for a, b in itertools.combinations(g.ids, 2):
                p = paare.get((a, b))
                if p is not None:
                    zeilen.append(f"     {a}↔{b}: {p.gleich} von {p.gemeinsam} gemeinsamen Monaten wortgleich"
                                  + ("" if p.passt else "  ← unter der Schwelle"))
    zeilen.append(f"== LOSE PAARE (wortgleiche Monate unter der Schwelle, nicht angefasst): {len(lose)}")
    for p in lose:
        ea, eb = eintraege[p.a], eintraege[p.b]
        zeilen.append(
            f"   #{p.a} {ea.region} {ea.kwp:.1f} ↔ #{p.b} {eb.region} {eb.kwp:.1f}: "
            f"{p.gleich} von {p.gemeinsam} gemeinsamen Monaten wortgleich"
        )
    return "\n".join(zeilen)


async def lauf(
    db: AsyncSession,
    *,
    schreiben: bool = False,
    zusaetzlich: list[list[int]] | None = None,
    auslassen: set[int] | None = None,
) -> dict:
    """Ein Lauf: Gruppen finden, berichten, bei ``schreiben`` in EINER Transaktion falten."""
    eintraege = await lade(db)
    paare = paare_bilden(eintraege)
    gruppen, lose = finde_gruppen(eintraege, paare, zusaetzlich)
    auslassen = auslassen or set()
    zu_falten = [g for g in gruppen if g.sicher and not set(g.ids) & auslassen]
    vorher = await zaehlen(db)
    ergebnis = {
        "bericht": bericht(eintraege, gruppen, lose, paare),
        "gruppen": gruppen,
        "lose": lose,
        "zu_falten": zu_falten,
        "vorher": vorher,
        "geplant_zu_loeschen": sum(len(g.zu_loeschen) for g in zu_falten),
        "nachher": None,
    }
    if not schreiben:
        await db.rollback()
        return ergebnis
    if not await alias_tabelle_vorhanden(db):
        await db.rollback()
        raise SystemExit("Tabelle anlage_aliase fehlt — erst den Server-Stand mit N-833 "
                         "starten (legt sie an), dann schreiben.")
    try:
        for g in zu_falten:
            await zusammenfuehren(db, g)
        nachher = await zaehlen(db)
        erwartet = vorher["anlagen"] - ergebnis["geplant_zu_loeschen"]
        if nachher["anlagen"] != erwartet:
            raise RuntimeError(f"Zählung passt nicht: {nachher['anlagen']} statt {erwartet} Anlagen")
        await db.commit()
    except BaseException:
        await db.rollback()
        raise
    ergebnis["nachher"] = nachher
    return ergebnis


def _gruppen_argument(text: str) -> list[int]:
    return [int(x) for x in text.split(",") if x.strip()]


async def _main(args: argparse.Namespace) -> None:
    from core.database import async_session

    # Bewusst kein init_db(): der Trockenlauf schreibt nichts, auch kein Schema.
    async with async_session() as db:
        e = await lauf(db, schreiben=args.schreiben, zusaetzlich=args.gruppe,
                       auslassen=set(args.auslassen or []))
    print(e["bericht"])
    print(f"== Zählung vorher: {e['vorher']}")
    print(f"== zu falten: {len(e['zu_falten'])} Gruppen, {e['geplant_zu_loeschen']} Einträge löschen")
    if e["nachher"] is None:
        print("== TROCKENLAUF — nichts geschrieben (mit --schreiben ausführen)")
    else:
        print(f"== Zählung nachher: {e['nachher']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--schreiben", action="store_true",
                        help="zusammenführen (eine Transaktion); ohne: Trockenlauf")
    parser.add_argument("--gruppe", action="append", type=_gruppen_argument,
                        help="zusätzlich zusammenführen, z. B. 62,65,118 (mehrfach möglich); "
                             "erweitert eine sichere Gruppe, in der einer davon schon steht")
    parser.add_argument("--auslassen", action="append", type=int,
                        help="Gruppe mit diesem Eintrag nicht anfassen (mehrfach möglich)")
    asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    main()
