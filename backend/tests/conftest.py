"""Minimale Test-Umgebung für den Community-Server.

⚠ **Dieses Repo hatte bis zum 13.09.2026 keine Testsuite** — geprüft wurde per
Modul-Import und `tsc --noEmit` im Frontend. Das trägt für Syntax, nicht für
Semantik: WK-06b ändert an vier Stellen, **was** ein SQL-Ausdruck rechnet, und
genau dort ist am 06.09. schon einmal eine Stelle liegengeblieben, ohne dass es
jemandem auffiel (`benchmark.py::berechne_wp_kpis`, s. den Bericht zu N-454).

**Bewusst klein gehalten:** eine `conftest.py`, SQLite in-memory, keine
`pytest.ini` (die Tests tragen `@pytest.mark.asyncio` selbst), keine CI-Datei.
**Eigene Umgebung seit 10.12.2026** («Community-Site: Neu», Schritt A1):
`backend/venv` aus `requirements.txt` + `requirements-dev.txt` (nicht im Git;
Anleitung im Kopf von `requirements-dev.txt`). Sie trägt auch `asyncpg` — die
Nachmessung an der PostgreSQL-Kopie (`tools/dz_nachmessung.py`) braucht es.
Gefahren wird über das Gate des Repos (`scripts/gate.sh`) oder direkt:

    cd backend && DATABASE_URL="sqlite+aiosqlite:///:memory:" \\
      venv/bin/python -m pytest tests -q -p no:cacheprovider

⚠ **Was SQLite nicht leistet:** Es ist nicht PostgreSQL. `coalesce`, `sum`,
`case`, `distinct` und `ALTER TABLE … ADD COLUMN` verhalten sich gleich; keiner
der geprüften Ausdrücke dividiert in SQL (die Plausibilität ist als Ungleichung
formuliert). Gegen PostgreSQL laufen die Nachmessung an der lokalen Kopie des Bestands
(`tools/dz_nachmessung.py`, im Gate) und der Deploy.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
import pytest_asyncio

# `backend/` auf den Pfad — die Module importieren flach (`from models import …`).
_BACKEND = Path(__file__).resolve().parent.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

# ⛔ VOR dem ersten Import von `core.database`: dort entsteht die Engine auf
# Modulebene, und die Default-URL zieht `asyncpg`.
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
# Schritt A6: Tests laufen ohne den täglichen Abruf des Deutschen Wetterdienstes und ohne Netz.
os.environ["DZ_WETTERDIENST_ABRUF"] = "aus"

from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool  # noqa: E402

from core.database import Base  # noqa: E402,F401
import models  # noqa: E402,F401 — registriert die Tabellen an `Base`
from dz import wetterdienst  # noqa: E402 — registriert die zwei Tabellen der öffentlichen Reihen (Schritt A6)


class VorgabeLaderErreicht(AssertionError):
    """Ein Test hat den Vorgabe-Lader des Wetterdienstes erreicht (er ginge ins Netz)."""


async def _lader_wirft(adresse: str) -> bytes:
    raise VorgabeLaderErreicht(adresse)


@pytest.fixture(autouse=True)
def _kein_netz_zum_wetterdienst(monkeypatch):
    """Kein Test erreicht den Vorgabe-Lader von ``dz/wetterdienst.py``: er ist durch einen ersetzt, der wirft. Dazu wird
    der gehaltene Stand der Reihen je Test verworfen (die Datenbank ist je Test neu)."""
    monkeypatch.setattr(wetterdienst, "_vorgabe_lader", _lader_wirft)
    wetterdienst.verwerfen()
    yield
    wetterdienst.verwerfen()


@pytest_asyncio.fixture
async def db() -> AsyncSession:
    """Eine leere In-Memory-Datenbank je Test.

    `StaticPool` hält **eine** Verbindung: sonst bekäme jede Session ihre eigene
    leere `:memory:`-Datenbank.
    """
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession,
                                         expire_on_commit=False)
    async with session_factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture
def schwellen_drei_fuenf(monkeypatch):
    """Die Gruppenlogik mit gesetzten Schwellen prüfen — Mindestgruppe drei, Quartile ab fünf.

    Seit Schritt A5b (Gernot 10.12.2026: «Jetzt kippen: ab einer Anlage», «Band ab zwei Anlagen») ist die
    Mindestgruppe eins; Zusammenlegung, Zeile «übrige» mit Nachrücken, Summen über Monate, Erweiterung und
    «vorläufig» greifen dann nur noch bei null Anlagen. Die Tests ihres Mechanismus setzen die Schwellen deshalb
    selbst, damit sie an keiner Konstante hängen. ``gruppen`` liest beide Konstanten zur Laufzeit.
    """
    from dz import gruppen

    monkeypatch.setattr(gruppen, "MINDESTGRUPPE", 3)
    monkeypatch.setattr(gruppen, "QUARTILE_AB", 5)
    return gruppen
