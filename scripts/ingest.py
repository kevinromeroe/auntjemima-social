#!/usr/bin/env python3
"""ingest.py — Carga la captura cruda de Aunt Jemima a la base local PostgreSQL 'auntjemima'.

Entrada: una carpeta de crudos con perfil.json, publicaciones.json y (opcional) vistas.json,
tal como los deja la captura del OptiPlex (ig_sin_sesion.py + vistas de reels).

Candado de fallo (heredado de Comapan/SendWave): si la captura está incompleta (sin perfil o sin
publicaciones, o marcada como detenida), NO toca la base y sale con error, para no publicar datos a medias.

Reglas:
- Colaboración = alguna cuenta distinta de la marca aparece como dueño o coautor de la publicación.
  Se marca es_colaboracion y se guardan los colaboradores (handles sin la marca).
- Tipo: Video/clips -> 'video'; Sidecar -> 'carrusel'; Image -> 'imagen'.
- Reproducciones: solo videos (de vistas.json); null en fotos/carruseles (no aplica).
- Seguidores: se guarda el exacto del mes de corte; meses sin medición quedan sin fila ('n/d').
- Nada se redondea; los likes ocultos (si los hubiera) se marcarían, nunca 0.

Uso:  python3 scripts/ingest.py <carpeta_crudos> [--mes-corte YYYY-MM] [--dsn postgresql:///auntjemima] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

MARCA = "auntjemimacol"
TZ = ZoneInfo("America/Bogota")


def tipo_norm(p: dict) -> str:
    t = (p.get("type") or "").lower()
    pt = (p.get("productType") or "").lower()
    if t == "video" or pt in ("clips", "igtv"):
        return "video"
    if t == "sidecar":
        return "carrusel"
    return "imagen"


def colaboradores(p: dict) -> list[str]:
    us: list[str] = []
    owner = p.get("ownerUsername")
    if owner:
        us.append(owner)
    for c in (p.get("coauthorProducers") or []):
        u = c.get("username")
        if u:
            us.append(u)
    # colaboradores = todos menos la marca, sin repetir y en orden
    out: list[str] = []
    for u in us:
        if u and u != MARCA and u not in out:
            out.append(u)
    return out


def mes_bogota(ts: str) -> str:
    # timestamps vienen en UTC (…Z); el mes se cuenta en hora de Bogotá
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(TZ)
    return dt.strftime("%Y-%m")


def fila(p: dict, vistas: dict) -> dict | None:
    """Una publicación cruda -> fila para cargar, o None si no tiene código/fecha."""
    cod = p.get("shortCode") or p.get("code")
    if not cod or not p.get("timestamp"):
        return None
    colabs = colaboradores(p)
    tipo = tipo_norm(p)
    return {
        "red": "instagram", "codigo": cod, "url": p.get("url"),
        "fecha": p["timestamp"], "mes": mes_bogota(p["timestamp"]), "tipo": tipo,
        "likes": p.get("likesCount"), "comentarios": p.get("commentsCount"),
        "reproducciones": vistas.get(cod) if tipo == "video" else None,
        "es_colaboracion": bool(colabs), "colaboradores": colabs,
        "display_url": p.get("displayUrl"), "fuente": p.get("fuente", "instagram-sin-sesion"),
    }


def seguidores_de(perfil) -> int | None:
    for pf in (perfil if isinstance(perfil, list) else [perfil]):
        if isinstance(pf, dict) and isinstance(pf.get("followersCount"), int):
            return pf["followersCount"]
    return None


def transformar(perfil: dict, publicaciones: list[dict], vistas: dict, mes_corte: str) -> dict:
    """Devuelve filas listas para cargar. Función pura (testeable)."""
    pubs = [f for f in (fila(p, vistas) for p in publicaciones) if f]
    return {"publicaciones": pubs, "seguidores_mes": seguidores_de(perfil), "mes_corte": mes_corte}


def lit(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        inner = ",".join(lit(x) for x in v)
        return f"array[{inner}]::text[]" if v else "array[]::text[]"
    return "$x$" + str(v) + "$x$"


def sql_carga(datos: dict) -> str:
    stmts = ["begin;"]
    for p in datos["publicaciones"]:
        stmts.append(
            "insert into publicaciones (red, codigo, url, fecha, mes, tipo, likes, comentarios, "
            "reproducciones, es_colaboracion, colaboradores, fuente) values ("
            f"{lit(p['red'])}, {lit(p['codigo'])}, {lit(p['url'])}, {lit(p['fecha'])}, {lit(p['mes'])}, "
            f"{lit(p['tipo'])}, {lit(p['likes'])}, {lit(p['comentarios'])}, {lit(p['reproducciones'])}, "
            f"{lit(p['es_colaboracion'])}, {lit(p['colaboradores'])}, {lit(p['fuente'])}) "
            "on conflict (client_id, red, codigo) do update set "
            "likes=excluded.likes, comentarios=excluded.comentarios, reproducciones=excluded.reproducciones, "
            "es_colaboracion=excluded.es_colaboracion, colaboradores=excluded.colaboradores, "
            "capturada_en=now();"
        )
    if datos["seguidores_mes"] is not None:
        stmts.append(
            "insert into seguidores_mes (red, mes, seguidores) values "
            f"('instagram', {lit(datos['mes_corte'])}, {lit(datos['seguidores_mes'])}) "
            "on conflict (client_id, red, mes) do update set seguidores=excluded.seguidores, medido_en=now();"
        )
    stmts.append("commit;")
    return "\n".join(stmts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("crudos", type=Path)
    ap.add_argument("--mes-corte", default=datetime.now(TZ).strftime("%Y-%m"))
    ap.add_argument("--dsn", default="postgresql:///auntjemima")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    perfil_f = a.crudos / "perfil.json"
    pubs_f = a.crudos / "publicaciones.json"
    vistas_f = a.crudos / "vistas.json"

    # Candado de fallo: perfil y publicaciones son obligatorios y no pueden venir detenidos.
    if not perfil_f.exists() or not pubs_f.exists():
        print("ERROR: captura incompleta (falta perfil.json o publicaciones.json). No se toca la base.", file=sys.stderr)
        return 1
    perfil_raw = json.load(open(perfil_f))
    pubs_raw = json.load(open(pubs_f))
    if perfil_raw.get("perfil_no_existe") or pubs_raw.get("motivo"):
        print(f"ERROR: captura detenida o perfil ausente (motivo: {pubs_raw.get('motivo')}). No se toca la base.",
              file=sys.stderr)
        return 1
    vistas = json.load(open(vistas_f)).get("vistas", {}) if vistas_f.exists() else {}

    datos = transformar(perfil_raw.get("perfil", []), pubs_raw.get("publicaciones", []), vistas, a.mes_corte)
    sql = sql_carga(datos)
    print(f"Publicaciones: {len(datos['publicaciones'])} | seguidores {a.mes_corte}: {datos['seguidores_mes']}",
          file=sys.stderr)
    if a.dry_run:
        print(sql)
        return 0
    r = subprocess.run(["psql", a.dsn, "-v", "ON_ERROR_STOP=1", "-q"], input=sql,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("ERROR al cargar:", r.stderr.strip()[:500], file=sys.stderr)
        return 1
    print("Carga OK.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
