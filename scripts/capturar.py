#!/usr/bin/env python3
"""capturar.py — Captura de Instagram de Aunt Jemima en el OptiPlex, SIN Apify.

Orquesta, a ritmo prudente (lineamientos de ~/ops/levantamiento.yaml):
  1. perfil        -> seguidores exactos (ig_sin_sesion.py cuenta)
  2. publicaciones -> fecha, tipo, likes, comentarios, colaboradores, imagen (ig_sin_sesion.py publicaciones)
  3. reproducciones de los videos (vistas.py, pestaña de reels del perfil)

Escribe los crudos en ~/datos/clientes/aunt-jemima/instagram/crudos/<AAAA-MM-DD>/ SIN sobrescribir
(si el día ya existe, crea <fecha>_v2, _v3…). Consultas de visitante: no necesita sesión ni pantalla.

Candado de fallo: si perfil o publicaciones fallan (bloqueo/perfil ausente), NO corre la ingesta y avisa;
no se publica un dashboard incompleto. Si Instagram pide verificación, el lector se detiene solo.

Uso (con el venv que tiene patchright):
    ~/ops/ig-comentarios/.venv/bin/python -I scripts/capturar.py [--desde AAAA-MM-DD] [--max N] [--ingestar]
"""
from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
LECTOR = HOME / "repos/fichas-creadores/scripts/ig_sin_sesion.py"
CRUDOS_BASE = HOME / "datos/clientes/aunt-jemima/instagram/crudos"
HANDLE = "auntjemimacol"
PROYECTO = "auntjemima"
REPO = Path(__file__).resolve().parent.parent


def dir_del_dia() -> Path:
    base = CRUDOS_BASE / dt.date.today().isoformat()
    d, n = base, 2
    while d.exists():
        d = base.with_name(base.name + f"_v{n}")
        n += 1
    d.mkdir(parents=True)
    return d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2026-06-01")
    ap.add_argument("--max", type=int, default=200)
    ap.add_argument("--ingestar", action="store_true")
    a = ap.parse_args()

    py = sys.executable
    out = dir_del_dia()
    print(f"Crudos: {out}", file=sys.stderr)

    # 1) perfil
    r = subprocess.run([py, "-I", str(LECTOR), "cuenta", "--proyecto", PROYECTO,
                        "--salida", str(out / "perfil.json"), "--desde", a.desde, HANDLE])
    if r.returncode not in (0,):
        print("ERROR: la captura del perfil falló. No se ingesta.", file=sys.stderr)
        return 1
    # 2) publicaciones
    r = subprocess.run([py, "-I", str(LECTOR), "publicaciones", "--proyecto", PROYECTO,
                        "--salida", str(out / "publicaciones.json"), "--desde", a.desde,
                        "--max", str(a.max), HANDLE])
    if r.returncode not in (0,):
        print("ERROR: la captura de publicaciones falló/se detuvo. No se ingesta.", file=sys.stderr)
        return 1
    # 3) vistas (no bloquea la ingesta si falla; las fotos no tienen vistas)
    subprocess.run([py, "-I", str(REPO / "scripts/vistas.py"),
                    str(out / "publicaciones.json"), str(out / "vistas.json")])

    if a.ingestar:
        mes = dt.date.today().strftime("%Y-%m")
        r = subprocess.run(["python3", str(REPO / "scripts/ingest.py"), str(out), "--mes-corte", mes])
        return r.returncode
    print(f"Captura lista en {out}. Ingesta: python3 scripts/ingest.py {out} --mes-corte YYYY-MM", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
