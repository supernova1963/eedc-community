"""Färbt im eedc-Logo (PNG) das graue «dc» in das Orange der Seite um — für die Community-Seite (Gernot 11.12.2026).

Im Logo des Add-ons ist das «dc» grau (#94a3b8); im Kopf der Seite (26 × 26, dunkler Grund) war es kaum lesbar.
Hier trägt es den Akzent des dunklen Modus (#f28a2e, ``--acc`` in ``src/dz/dz.css``), dieselbe Datei für hell und dunkel.
Das Logo des Add-ons bleibt, wie es ist.

Regel je Bildpunkt: seine Farbe ist eine Mischung aus dem Grau des «dc» und dem Farbverlauf des übrigen Logos
(#06b6d4 → #34d399). Der Anteil m des Graus wird per kleinste Quadrate bestimmt, die neue Farbe ist
alt + m · (Orange − Grau). Bildpunkte ohne Grau (m unter 0,04) und die Deckkraft bleiben unverändert. Umgefärbt wird
nur im Rechteck des «dc» (Anteile an Breite und Höhe, ``BEREICH``): fast durchsichtige Randpunkte des Rahmens tragen
gerundete Farben, die sonst als «etwas Grau» gälten.

Aufruf (aus ``frontend/``, braucht Pillow): Quelle ist immer das graue Logo, nie eine schon umgefärbte Datei (ein
zweiter Lauf über das Ergebnis verschöbe das Orange weiter). Die grauen Fassungen in den Maßen der Seite stehen im
Commit ``8e2f57f`` (aus ``eedc-homeassistant/eedc/icon.png`` verkleinert):

    git show 8e2f57f:frontend/public/eedc-logo.png > /tmp/logo-grau.png
    python3 vorschaubild/logo-dc-orange.py /tmp/logo-grau.png public/eedc-logo.png
    git show 8e2f57f:frontend/public/favicon.png > /tmp/favicon-grau.png
    python3 vorschaubild/logo-dc-orange.py /tmp/favicon-grau.png public/favicon.png

Danach das Vorschaubild neu erzeugen (Befehl im Kopf von ``vorschaubild/og-image.html``).
"""

import sys

from PIL import Image

GRAU = (148, 163, 184)
ORANGE = (242, 138, 46)
VERLAUF_VON = (6, 182, 212)
VERLAUF_BIS = (52, 211, 153)
SCHWELLE = 0.04
#: Rechteck des «dc» als Anteil an Breite und Höhe (links, oben, rechts, unten); im Logo 512 × 512 liegt das «dc» in
#: x 295 … 423, y 261 … 359.
BEREICH = (0.55, 0.48, 0.86, 0.73)

_A = [GRAU[i] - VERLAUF_VON[i] for i in range(3)]
_B = [VERLAUF_BIS[i] - VERLAUF_VON[i] for i in range(3)]
_AA = sum(x * x for x in _A)
_BB = sum(x * x for x in _B)
_AB = sum(_A[i] * _B[i] for i in range(3))
_DET = _AA * _BB - _AB * _AB


def grau_anteil(punkt: tuple[int, int, int, int]) -> float:
    """Anteil des «dc»-Graus an der Farbe eines Bildpunkts (0 … 1); 0 für durchsichtige Bildpunkte."""
    if punkt[3] == 0:
        return 0.0
    c = [punkt[i] - VERLAUF_VON[i] for i in range(3)]
    ca = sum(c[i] * _A[i] for i in range(3))
    cb = sum(c[i] * _B[i] for i in range(3))
    m = (ca * _BB - cb * _AB) / _DET
    return 0.0 if m < SCHWELLE else min(m, 1.0)


def umfaerben(quelle: str, ziel: str) -> int:
    """Schreibt das graue Logo ``quelle`` umgefärbt nach ``ziel``; gibt die Zahl der geänderten Bildpunkte zurück."""
    bild = Image.open(quelle).convert("RGBA")
    px = bild.load()
    geaendert = 0
    links, rechts = int(BEREICH[0] * bild.width), int(BEREICH[2] * bild.width) + 1
    oben, unten = int(BEREICH[1] * bild.height), int(BEREICH[3] * bild.height) + 1
    for y in range(oben, unten):
        for x in range(links, rechts):
            p = px[x, y]
            m = grau_anteil(p)
            if m:
                neu = tuple(max(0, min(255, round(p[i] + m * (ORANGE[i] - GRAU[i])))) for i in range(3)) + (p[3],)
                if neu != p:
                    px[x, y] = neu
                    geaendert += 1
    bild.save(ziel, optimize=True)
    return geaendert


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Aufruf: logo-dc-orange.py <graues Logo> <Ziel>")
    print(f"{sys.argv[2]}: {umfaerben(sys.argv[1], sys.argv[2])} Bildpunkte umgefärbt")
