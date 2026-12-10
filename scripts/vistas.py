#!/usr/bin/env python3
"""vistas.py — Reproducciones (play_count) de los videos de una cuenta, SIN sesión ni Apify.

Reutiliza el Lector de ig_sin_sesion (navegador limpio de visitante) y la lógica de ig_vistas
(pestaña de reels del perfil, consulta para visitantes). Mismo mecanismo que ig_interno.py.
Ritmo 4-7 s entre consultas de reels.

Las vistas de un video pueden estar en el perfil del dueño o, si es colaboración, del coautor:
candidatos = {codigo: [dueño, coautor]}. Se recorre cada perfil una sola vez.

Uso (con el venv que tiene patchright, ~/ops/ig-comentarios/.venv):
    python -I scripts/vistas.py <publicaciones.json> <salida_vistas.json>
Código de salida: 0 = ok; 2 = detenido (bloqueo de Instagram).
"""
from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path.home() / "repos/fichas-creadores/scripts"))
sys.path.insert(0, str(Path.home() / "ops/influencers"))
import ig_sin_sesion as g            # noqa: E402
import ig_vistas                      # noqa: E402

PAGINAS_REELS = 10                    # tope de páginas (12 reels c/u) por perfil
PROYECTO = "auntjemima"


def es_video(p: dict) -> bool:
    return (p.get("type") == "Video") or (p.get("productType") in ("clips", "igtv"))


def usuarios_de(p: dict) -> list[str]:
    """Dueño primero y luego el coautor (máx. 2), sin repetir."""
    us = []
    if p.get("ownerUsername"):
        us.append(p["ownerUsername"])
    for c in (p.get("coauthorProducers") or []):
        u = c.get("username")
        if u and u not in us:
            us.append(u)
    return us[:2]


def candidatos_de(publicaciones: list[dict]) -> dict:
    return {(p.get("shortCode") or p.get("code")): usuarios_de(p)
            for p in publicaciones if es_video(p) and usuarios_de(p)}


def main() -> int:
    pubs = json.load(open(sys.argv[1])).get("publicaciones", [])
    salida = Path(sys.argv[2])
    cand = candidatos_de(pubs)
    print("videos candidatos:", cand, file=sys.stderr)
    if not cand:
        salida.write_text(json.dumps({"vistas": {}, "resultado": "sin_videos"}, ensure_ascii=False))
        return 0

    from patchright.sync_api import sync_playwright
    g.CONSULTAS.setdefault(ig_vistas.CONSULTA[0], ig_vistas.CONSULTA[1:])
    consultas = 0
    resultado = "ok"
    vistas = {}
    L = g.Lector(PROYECTO)
    try:
        with sync_playwright() as p:
            primer_u = next(iter(cand.values()))[0]
            L.abrir(p, f"https://www.instagram.com/{primer_u}/")

            def consulta(usuario, cursor):
                nonlocal consultas
                consultas += 1
                v = {"first": 12, "username": usuario}
                if cursor:
                    v["after"] = cursor
                return L.consulta(ig_vistas.CONSULTA[0], v)

            vistas = ig_vistas.vistas_por_perfil(
                consulta, cand, PAGINAS_REELS, lambda: time.sleep(random.uniform(4, 7)))
            faltan = sorted(set(cand) - set(vistas))
            if faltan:
                print(f"AVISO vistas no encontradas en el perfil: {faltan}", file=sys.stderr)
    except g.Detenido as e:
        resultado = f"detenido: {e}"
        print(f"AVISO lector detenido: {e}", file=sys.stderr)
    finally:
        try:
            L.cerrar()
        except Exception:
            pass

    salida.write_text(json.dumps({"vistas": vistas, "resultado": resultado, "consultas": consultas},
                                 ensure_ascii=False, indent=2))
    print("RESULTADO:", resultado, "| vistas:", vistas, file=sys.stderr)
    return 0 if resultado == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
