"""
EEDC Community - Datenbank-Konfiguration
"""

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

from core.config import settings

engine = create_async_engine(settings.database_url, echo=False)

async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


async def get_db():
    """Dependency für FastAPI - gibt eine DB-Session zurück."""
    async with async_session() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db():
    """Erstellt alle Tabellen und führt Migrationen aus."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await run_migrations(conn)


async def run_migrations(conn):
    """Führt Schema-Migrationen durch (neue Spalten zu bestehenden Tabellen)."""
    from sqlalchemy import text, inspect

    def _run(connection):
        inspector = inspect(connection)
        if "anlagen" in inspector.get_table_names():
            existing = {col["name"] for col in inspector.get_columns("anlagen")}
            # v3.5.x: Wärmepumpenart für fairen JAZ-Vergleich
            if "wp_art" not in existing:
                connection.execute(text("ALTER TABLE anlagen ADD COLUMN wp_art VARCHAR(20)"))
            # v3.30.2 (Issue #254): Rate-Limit-Fenster rollend 24h statt
            # Monatswechsel. Bestehende Anlagen starten mit NULL — beim
            # nächsten Submit beginnt ein frisches 24h-Fenster, der alte
            # Monatszähler wird ignoriert. Damit sind alle Anlagen, die am
            # Monats-Limit hingen, nach Deploy automatisch entsperrt.
            if "update_window_start" not in existing:
                connection.execute(text(
                    "ALTER TABLE anlagen ADD COLUMN update_window_start TIMESTAMP"
                ))
            # v4.0.22 (eedc #387): Jahres-SOLL der Anlage aus der Client-PVGIS-
            # Prognose. Nenner der saisonalen Hochrechnung; NULL bis der Besitzer
            # einmal mit einer aktuellen eedc-Version geteilt hat.
            if "soll_jahr_kwh" not in existing:
                connection.execute(text(
                    "ALTER TABLE anlagen ADD COLUMN soll_jahr_kwh FLOAT"
                ))
            # 2026-08-26 (eedc W-14 / SOLL Wärme/Klima §4.1): aktiv oder passiv
            # gekühlt. Passiv gekühlte Anlagen erreichen ein Vielfaches der
            # Effizienz — sie werden aus dem JAZ-Vergleich genommen, nicht
            # umgerechnet. NULL bleibt Altbestand und wird wie bisher behandelt.
            if "kuehlung_art" not in existing:
                connection.execute(text(
                    "ALTER TABLE anlagen ADD COLUMN kuehlung_art VARCHAR(20)"
                ))
            # 2026-12-03 (eedc N-833): Herkunft der Sendung — nur gespeichert.
            if "eedc_version" not in existing:
                connection.execute(text(
                    "ALTER TABLE anlagen ADD COLUMN eedc_version VARCHAR(32)"
                ))
            if "herkunft" not in existing:
                connection.execute(text(
                    "ALTER TABLE anlagen ADD COLUMN herkunft VARCHAR(20)"
                ))
            # 2026-12-03 (eedc N-833): Installationsjahr freiwillig. `create_all`
            # ändert keine bestehende Spalte; auf PostgreSQL wird NOT NULL hier
            # entfernt (beim zweiten Start ist die Spalte schon nullbar — keine
            # Wirkung). SQLite kann das nicht per ALTER; es trägt nur die
            # Testsuite, die das Schema aus dem Modell neu anlegt.
            jahr_spalte = next(
                (c for c in inspector.get_columns("anlagen")
                 if c["name"] == "installation_jahr"), None,
            )
            if (jahr_spalte is not None and not jahr_spalte["nullable"]
                    and connection.dialect.name == "postgresql"):
                connection.execute(text(
                    "ALTER TABLE anlagen ALTER COLUMN installation_jahr DROP NOT NULL"
                ))
        if "monatswerte" in inspector.get_table_names():
            existing_mw = {col["name"] for col in inspector.get_columns("monatswerte")}
            # v4.0.22 (eedc #387 / F-47): Maßstab und Kanon-Größen vom Client.
            # `soll_ertrag_kwh` trägt den tagesgenau gekürzten Anschaffungsmonat
            # mit; `co2_vermieden_kg` und `eigenverbrauch_kwh` ersetzen die zwei
            # Stellen, an denen der Server bisher selbst gerechnet hat.
            # 2026-08-26 (eedc W-14): `wp_strom_kuehlen_kwh` ist die Teilmenge des
            # WP-Stroms, die ins Kühlen ging. Sie kommt vom Client — der Server
            # rechnet sie nicht aus, er hat die Betriebsart-Spur nie gesehen.
            # 2026-12-16 (eedc Fachregel E-20, Fund N-874): das Feldpaar «Ladung
            # je 100 km» vom Client. NULL = Altbestand oder aeltere Fassung, dann
            # gilt die bisherige Regel (`core/mengen_plausibel.py`); heilt beim
            # naechsten Voll-Submit, nicht durch die Migration.
            for spalte in ("soll_ertrag_kwh", "co2_vermieden_kg",
                           "eigenverbrauch_kwh", "wp_strom_kuehlen_kwh",
                           "eauto_verbrauch_basis_kwh", "eauto_verbrauch_basis_km"):
                if spalte not in existing_mw:
                    connection.execute(text(
                        f"ALTER TABLE monatswerte ADD COLUMN {spalte} FLOAT"
                    ))
            # 2026-09-02 (eedc ADR-002/P12): Darf aus diesem Monatswert eine
            # Arbeitszahl gebildet werden? Der Client weiss es, der Server nicht
            # — er hat die Geraete nie gesehen. `False` heisst: Zaehler und
            # Nenner sind verschieden abgegrenzt (zwei Geraete auf einem
            # Stromzaehler, Heizstab am Zaehler, gerechnete statt gemessener
            # Waerme). Die MENGEN bleiben gueltig und werden weiter ausgewertet
            # — gesperrt ist allein der Quotient.
            #
            # ⚠ NULL = Altbestand oder aelterer Client und **zaehlt mit**:
            # unbekannt ist nicht unbelastbar. Dieselbe Regel wie bei
            # `kuehlung_art` oben (16ebb46). Zum Zeitpunkt der Migration haben
            # **alle 126 Anlagen** vor dem Feld submittet; NULL auszuschliessen
            # liesse die Regionalwerte auf fast keine Anlage zusammenschrumpfen,
            # und ein Vergleichswert aus zwei Anlagen ist keine bessere Auskunft
            # als einer mit einem Ausreisser. Altbestand heilt beim naechsten
            # Voll-Submit.
            if "wp_jaz_belastbar" not in existing_mw:
                connection.execute(text(
                    "ALTER TABLE monatswerte ADD COLUMN wp_jaz_belastbar BOOLEAN"
                ))
            # 2026-09-13 (eedc WK-06b / N-454, SOLL Waerme/Klima §4.1 „Ergaenzung
            # zu E7"): Wieviel funktionsfremder Strom (Kuehlen + Lueften +
            # Entfeuchten) vom JAZ-Nenner abgezogen werden DARF. Eine
            # ENTSCHEIDUNG des Clients, keine Menge — dieselbe Bauform wie
            # `wp_jaz_belastbar` darueber. Bis dahin zog der Server die MENGE
            # `wp_strom_kuehlen_kwh` selbst ab; das ist bei getrennter
            # Strommessung mit abgeleitetem Modus-Split falsch (der Anteil ist
            # ein Ausschnitt genau der Zaehler, die den Nenner bilden — gemessen
            # 3,79 lokal gegen 4,24 hier, dieselbe Anlage).
            #
            # ⚠ NULL = Altbestand oder aelterer Client und faellt auf
            # `wp_strom_kuehlen_kwh` zurueck: das bisherige Verhalten bleibt fuer
            # jede Zeile stehen, die das Feld noch nicht kennt. Zum Zeitpunkt der
            # Migration ist das JEDE Zeile — Altbestand heilt beim naechsten
            # Voll-Submit, nicht durch die Migration.
            if "wp_strom_funktionsfremd_abzug_kwh" not in existing_mw:
                connection.execute(text(
                    "ALTER TABLE monatswerte "
                    "ADD COLUMN wp_strom_funktionsfremd_abzug_kwh FLOAT"
                ))

    await conn.run_sync(_run)
