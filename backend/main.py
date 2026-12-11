"""
EEDC Community Server

Anonyme Aggregation von PV-Anlagendaten für Community-Statistiken.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from core import settings, init_db, ip_loeschfrist
from api import submit_router, stats_router, benchmark_router, statistics_router, components_router, trends_router
from dz.vorschau import richte_vorschau_ein
from dz import wetterdienst


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/Shutdown Events."""
    # Startup: Datenbank initialisieren
    await init_db()
    print("✓ Datenbank initialisiert")
    async with (
        ip_loeschfrist.hintergrund(),  # IP-Einträge der Lösch-Begrenzung spätestens eine Stunde nach ihrem Zeitstempel löschen (Schritt A8)
        wetterdienst.hintergrund(),  # täglicher Abruf der Reihen des Deutschen Wetterdienstes (DZ_WETTERDIENST_ABRUF)
    ):
        yield
    # Shutdown
    print("Server wird beendet...")


app = FastAPI(
    title="EEDC Community",
    description="Anonyme PV-Anlagen-Statistiken für die Community",
    version="0.1.0",
    lifespan=lifespan,
)

# Proxy-Headers: X-Forwarded-For → request.client.host (hinter Nginx Proxy Manager)
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=["*"])

# CORS für Frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API-Router einbinden
app.include_router(submit_router, prefix="/api")
app.include_router(stats_router, prefix="/api")
app.include_router(benchmark_router, prefix="/api")
app.include_router(statistics_router, prefix="/api")
app.include_router(components_router, prefix="/api")
app.include_router(trends_router, prefix="/api")


# Health-Check
@app.get("/api/health")
async def health():
    """Health-Check Endpoint."""
    return {"status": "ok", "version": "0.1.0"}


# «Community-Site: Neu» (bis zum Umschalten): neue Seite und Routen nur unter dem
# Vorschau-Pfad aus DZ_VORSCHAU_PFAD — vor der Catch-all, unabhängig von static/.
richte_vorschau_ein(app)


# Statische Dateien (Frontend)
static_path = (
    Path(settings.oberflaeche_ordner) if settings.oberflaeche_ordner
    else Path(__file__).parent / "static"
)
assets_path = static_path / "assets"
index_path = static_path / "index.html"

# Frontend nur einbinden wenn assets UND index.html existieren
if assets_path.exists() and index_path.exists():
    app.mount("/assets", StaticFiles(directory=assets_path), name="assets")

    @app.get("/")
    async def serve_frontend():
        """Liefert das Frontend."""
        return FileResponse(index_path)

    @app.get("/favicon.svg")
    async def serve_favicon():
        """Liefert das Favicon."""
        return FileResponse(static_path / "favicon.svg")

    @app.get("/deutschland-bundeslaender.geo.json")
    async def serve_geojson():
        """Liefert die Deutschland-Bundesländer GeoJSON-Karte."""
        return FileResponse(static_path / "deutschland-bundeslaender.geo.json", media_type="application/json")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        """Statische Dateien aus static/ direkt liefern, sonst SPA-Fallback.

        Path-Traversal-Schutz (N-744, Muster Add-on #65): uvicorn dekodiert
        ``%2e%2e`` zu ``..``, Starlette normalisiert nicht — ausgeliefert wird
        nur, was aufgelöst innerhalb von static/ liegt.
        """
        requested = (static_path / full_path).resolve()
        if requested.is_relative_to(static_path.resolve()) and requested.is_file():
            return FileResponse(requested)
        return FileResponse(index_path)
else:
    @app.get("/")
    async def redirect_to_docs():
        """Redirect zur API-Dokumentation wenn kein Frontend vorhanden."""
        return RedirectResponse(url="/docs")
