#!/usr/bin/env python3
"""build.py — Genera index.html del dashboard de Aunt Jemima desde la base local 'auntjemima'.

Hornea los números en la página (sitio estático; el visitante no consulta la base).
Reglas de negocio (Comapan):
- Atípica/pauta = interacciones (likes+comentarios) > 5× la mediana del período (piso 5).
- Panorama (cabecera) usa solo típicas. Las publicaciones se muestran todas, marcadas por categoría.
- Variaciones vs el mes anterior con datos; si no aplica, no se muestra.
- Selector de meses: solo meses con publicaciones.
- Nada se redondea; seguidores de meses sin medición = 'n/d'.
- Balanza de opinión: solo en publicaciones con más de 10 comentarios (config/balanza.json).

Uso:  python3 scripts/build.py [--dsn postgresql:///auntjemima] [--salida index.html]
"""
from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, date
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Bogota")
MESES = {1: "enero", 2: "febrero", 3: "marzo", 4: "abril", 5: "mayo", 6: "junio",
         7: "julio", 8: "agosto", 9: "septiembre", 10: "octubre", 11: "noviembre", 12: "diciembre"}
MESES_AB = {1: "ene", 2: "feb", 3: "mar", 4: "abr", 5: "may", 6: "jun",
            7: "jul", 8: "ago", 9: "sep", 10: "oct", 11: "nov", 12: "dic"}
BALANZA_MIN_COMENTARIOS = 10


def q(dsn: str, sql: str) -> list[dict]:
    r = subprocess.run(["psql", dsn, "-At", "-c",
                        f"select coalesce(json_agg(t), '[]') from ({sql}) t;"],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout.strip())


def fmt(n) -> str:
    if n is None:
        return "n/d"
    return f"{n:,}".replace(",", ".")


def plural(n: int, singular: str, plural_: str) -> str:
    return f"{fmt(n)} {singular if n == 1 else plural_}"


def delta_pct(actual, previo):
    if previo in (None, 0) or actual is None:
        return None
    return round((actual - previo) / previo * 100)


def interacc(p: dict) -> int:
    return (p.get("likes") or 0) + (p.get("comentarios") or 0)


def suma(lst: list[dict], k: str) -> int:
    return sum((x[k] or 0) for x in lst)


def clasificar(posts_raw: list[dict]) -> tuple[list[dict], float, float]:
    """Posts crudos -> (posts con bandera atípico/colaboración, mediana, umbral). Pura."""
    med = median([interacc(p) for p in posts_raw]) if posts_raw else 0
    umbral = max(5 * med, 5)
    posts = []
    for p in posts_raw:
        dt = datetime.fromisoformat(p["fecha"]).astimezone(TZ)
        i = interacc(p)
        cat = "colaboracion" if p["es_colaboracion"] else ("atipica" if i > umbral else "tipica")
        posts.append({
            "codigo": p["codigo"], "mes": p["mes"],
            "fechaLabel": f"{dt.day} {MESES_AB[dt.month]}",
            "tipo": p["tipo"], "likes": p["likes"], "comentarios": p["comentarios"],
            "reproducciones": p["reproducciones"], "interacciones": i,
            "atipico": i > umbral, "colaboracion": bool(p["es_colaboracion"]), "categoria": cat,
            "colaboradores": p["colaboradores"] or [], "url": p["url"],
            "img": f"assets/thumbs/{p['codigo']}.jpg", "balanza": None,
        })
    return posts, med, umbral


def scopes_de(meses_con: list[str]) -> list[dict]:
    scopes = [{"id": "todo", "label": "Todo el período", "corto": "Todo"}]
    for m in meses_con:
        y, mm = m.split("-")
        scopes.append({"id": m, "label": f"{MESES[int(mm)].capitalize()} {y}", "corto": MESES_AB[int(mm)].capitalize()})
    return scopes


def tipicas(posts: list[dict], scope_id: str) -> list[dict]:
    ps = posts if scope_id == "todo" else [p for p in posts if p["mes"] == scope_id]
    return [p for p in ps if p["categoria"] == "tipica"]


def mes_previo(meses_con: list[str], scope_id: str) -> str | None:
    if scope_id in meses_con and meses_con.index(scope_id) > 0:
        return meses_con[meses_con.index(scope_id) - 1]
    return None


def kpis_scope(posts: list[dict], scope_id: str, meses_con: list[str], seg: dict, seg_actual) -> dict:
    t = tipicas(posts, scope_id)
    prev_id = mes_previo(meses_con, scope_id)
    pt = tipicas(posts, prev_id) if prev_id else []
    k = {
        "publicaciones": len(t),
        "likes": suma(t, "likes"),
        "comentarios": suma(t, "comentarios"),
        "interacciones": suma(t, "interacciones"),
        "reproducciones": suma([x for x in t if x["tipo"] == "video"], "reproducciones"),
        "seguidores": seg_actual if scope_id == "todo" else seg.get(scope_id),
        "deltas": {},
    }
    if prev_id and pt and t:
        for metro in ("interacciones", "likes", "comentarios"):
            k["deltas"][metro] = delta_pct(suma(t, metro), suma(pt, metro))
    return k


def grupos(posts: list[dict], scope_id: str) -> tuple[list, list, list, list]:
    """(todas, típicas, atípicas-no-colab, colaboraciones) del scope."""
    ps = posts if scope_id == "todo" else [p for p in posts if p["mes"] == scope_id]
    tip = [p for p in ps if p["categoria"] == "tipica"]
    ati = [p for p in ps if p["categoria"] == "atipica"]
    col = [p for p in ps if p["categoria"] == "colaboracion"]
    return ps, tip, ati, col


def frase_opinion(ps: list[dict]) -> str | None:
    """Resumen de la balanza de opinión general, agregando los posts con balanza del scope."""
    bals = [p["balanza"] for p in ps if p.get("balanza")]
    if not bals:
        return None
    pos, neu, neg = (sum(b[x] for b in bals) for x in ("pos", "neu", "neg"))
    tot = pos + neu + neg
    if not tot:
        return None
    pp, pn = round(pos / tot * 100), round(neg / tot * 100)
    calif = "dividida" if pn >= 25 else ("mayormente positiva" if pp >= 60 else "mixta")
    return (f"La opinión en las {plural(len(bals), 'publicación', 'publicaciones')} con más de 10 comentarios "
            f"es {calif}: {pp}% a favor y {pn}% en contra, sobre {fmt(tot)} comentarios leídos.")


def hallazgos(posts: list[dict], scope_id: str, k: dict) -> str:
    """Hallazgos como un párrafo en lenguaje claro, calculados de los datos reales. Función pura."""
    ps, tip, ati, col = grupos(posts, scope_id)
    if not ps:
        return "No hubo publicaciones en este período."
    comp = [plural(len(tip), "típica", "típicas")]
    if ati:
        comp.append(plural(len(ati), "atípica", "atípicas"))
    if col:
        comp.append(plural(len(col), "colaboración", "colaboraciones"))
    frases = [f"La marca publicó {plural(len(ps), 'pieza', 'piezas')} en Instagram: " + ", ".join(comp) + "."]
    if tip:
        frases.append(f"Las piezas típicas sumaron {fmt(k['interacciones'])} interacciones "
                      f"({fmt(k['likes'])} me gusta y {fmt(k['comentarios'])} comentarios).")
    d = k["deltas"].get("interacciones")
    if d is not None:
        frases.append(f"Frente al mes anterior, las interacciones orgánicas "
                      f"{'subieron' if d > 0 else 'bajaron'} {abs(d)}%.")
    op = frase_opinion(ps)
    if op:
        frases.append(op)
    repro_total, repro_col = suma(ps, "reproducciones"), suma(col, "reproducciones")
    if repro_col and repro_total:
        frases.append(f"Las colaboraciones con creadores concentran el {round(repro_col / repro_total * 100)}% "
                      f"de las reproducciones ({fmt(repro_col)} de {fmt(repro_total)}).")
    return " ".join(frases)


def cargar_balanza(ruta: Path) -> dict:
    if ruta.exists():
        return json.loads(ruta.read_text(encoding="utf-8"))
    return {}


def preparar(posts_raw: list[dict], seg_raw: list[dict], balanza: dict | None = None) -> dict:
    """Arma el DATA que se hornea en la página. Función pura (sin base de datos ni archivos)."""
    balanza = balanza or {}
    seg = {s["mes"]: s["seguidores"] for s in seg_raw}
    seg_actual = seg.get(max(seg)) if seg else None
    posts, med, umbral = clasificar(posts_raw)
    for p in posts:
        b = balanza.get(p["codigo"])
        p["balanza"] = b if (b and (p["comentarios"] or 0) > BALANZA_MIN_COMENTARIOS) else None
    meses_con = sorted({p["mes"] for p in posts})
    scopes = scopes_de(meses_con)
    kpis = {sc["id"]: kpis_scope(posts, sc["id"], meses_con, seg, seg_actual) for sc in scopes}
    hall = {sc["id"]: hallazgos(posts, sc["id"], kpis[sc["id"]]) for sc in scopes}
    return {
        "generado": date.today().isoformat(),
        "corte": "diciembre 2026 (mes en curso)",
        "cuenta": {"handle": "auntjemimacol", "seguidores_actual": seg_actual},
        "umbral": {"mediana": med, "valor": umbral},
        "scopes": scopes, "kpis": kpis, "hallazgos": hall, "posts": posts,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", default="postgresql:///auntjemima")
    ap.add_argument("--salida", default="index.html")
    ap.add_argument("--balanza", default="config/balanza.json")
    a = ap.parse_args()

    posts_raw = q(a.dsn, "select codigo, mes, fecha, tipo, coalesce(likes,0) likes, "
                         "coalesce(comentarios,0) comentarios, reproducciones, es_colaboracion, "
                         "colaboradores, url from publicaciones order by fecha")
    seg_raw = q(a.dsn, "select mes, seguidores from seguidores_mes where red='instagram'")
    data = preparar(posts_raw, seg_raw, cargar_balanza(Path(a.balanza)))
    Path(a.salida).write_text(PLANTILLA.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False)), encoding="utf-8")
    print(f"index.html generado · {len(data['posts'])} publicaciones · "
          f"scopes {[s['id'] for s in data['scopes']]} · seguidores dic {data['cuenta']['seguidores_actual']}")
    return 0


PLANTILLA = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Aunt Jemima · Redes</title>
<link rel="icon" type="image/jpeg" href="/assets/logo-auntjemima.jpg">
<link rel="apple-touch-icon" href="/assets/logo-auntjemima.jpg">
<script async src="/gc.js"></script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Libre+Franklin:wght@500;600;700;800&family=Hanken+Grotesk:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
:root{
  --rojo:#D81E1E; --rojo-d:#A5141A; --crema:#FBF4E8; --surface:#FFFFFF;
  --ink:#241611; --ink2:#6E5A4C; --dorado:#C98A12; --sirope:#A8551A; --line:#ECDFC9;
  --pos:#2E7D4F; --neu:#B9A68C; --neg:#C24234; --up:#2E7D4F; --down:#C24234; --radius:12px;
}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
  --crema:#1C140D; --surface:#271C12; --ink:#F4E9DB; --ink2:#C2AD97;
  --rojo:#F0564E; --rojo-d:#F3978F; --line:#3A2C1D; --dorado:#E7B24A; --sirope:#D58A48;
  --pos:#5DAE79; --neu:#9A876E; --neg:#E0796C; --up:#5DAE79; --down:#E0796C;
}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--crema);color:var(--ink);
  font-family:"Hanken Grotesk",system-ui,sans-serif;line-height:1.55;font-size:16px}
.wrap{max-width:1060px;margin:0 auto;padding:0 22px}
h1,h2,h3{font-family:"Libre Franklin",Arial,sans-serif;font-weight:800;line-height:1.12;margin:0}
a{color:inherit}
.ig{width:1em;height:1em;vertical-align:-.12em;flex:0 0 auto}

/* Encabezado compacto */
.hero{background:linear-gradient(135deg, var(--rojo) 0%, var(--rojo-d) 100%);color:#FFF4F0}
.hero .wrap{padding:22px 22px 24px}
.topbar{display:flex;align-items:center;gap:22px}
.logo{width:150px;height:150px;border-radius:50%;object-fit:cover;background:#fff;
  border:4px solid #fff;flex:0 0 auto;box-shadow:0 6px 22px rgba(0,0,0,.22)}
.brandcol{display:flex;flex-direction:column;gap:5px;min-width:0}
.brand{font-family:"Libre Franklin";font-weight:800;font-size:2.3rem;letter-spacing:-.015em;color:#fff;line-height:1}
.brand-sub{font-family:"Hanken Grotesk";font-weight:600;font-size:.86rem;color:#FAD4CF;
  display:flex;align-items:center;gap:6px;letter-spacing:.02em}
.cuenta{display:flex;align-items:center;gap:7px;font-size:.95rem;color:#FBE0DC}
.cuenta b{color:#fff;font-weight:700}
.lede{margin:16px 0 0;max-width:none;font-size:1.02rem;color:#FBE4E0}
@media(max-width:600px){.topbar{gap:16px}.logo{width:104px;height:104px;border-width:3px}.brand{font-size:1.7rem}}
/* Selector de mes */
.barra{display:flex;align-items:center;gap:10px;margin-top:14px;flex-wrap:wrap}
.barra .et{font-size:.72rem;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:#F7C9C3}
.seg{display:inline-flex;background:rgba(0,0,0,.14);border-radius:999px;padding:3px}
.seg button{font:600 .86rem "Hanken Grotesk";color:#FFE7E3;background:transparent;border:0;
  padding:7px 14px;border-radius:999px;cursor:pointer;white-space:nowrap}
.seg button[aria-selected="true"]{background:#fff;color:var(--rojo-d)}

section{padding:28px 0}
.eyebrow{font-family:"Libre Franklin";font-weight:700;color:var(--rojo);font-size:.75rem;
  letter-spacing:.11em;text-transform:uppercase;margin-bottom:5px}
.h2{font-size:1.5rem;margin-bottom:3px}
.note{color:var(--ink2);font-size:.9rem;margin:.3em 0 0}

/* KPIs en una sola línea */
.kpis{display:flex;gap:11px;margin-top:16px;overflow-x:auto;padding-bottom:4px;scrollbar-width:thin}
.kpi{flex:1 1 0;min-width:132px;background:var(--surface);border:1px solid var(--line);
  border-radius:var(--radius);padding:14px 15px}
.kpi .n{font-family:"Libre Franklin";font-weight:800;font-size:1.55rem;letter-spacing:-.02em;line-height:1}
.kpi .l{color:var(--ink2);font-size:.73rem;font-weight:600;margin-top:6px;text-transform:uppercase;letter-spacing:.04em}
.kpi .d{font-size:.76rem;font-weight:700;margin-top:5px}
.d.up{color:var(--up)} .d.down{color:var(--down)} .d.flat{color:var(--ink2)}

/* Hallazgos en párrafo */
.hallazgos{margin-top:16px;background:var(--surface);border:1px solid var(--line);
  border-left:4px solid var(--rojo);border-radius:var(--radius);padding:15px 20px}
.hallazgos h3{font-size:.95rem;color:var(--rojo-d);margin-bottom:5px}
.hallazgos p{margin:0;font-size:.97rem}

/* Publicaciones */
.posts{display:grid;grid-template-columns:repeat(auto-fill,minmax(236px,1fr));gap:16px;margin-top:6px}
.post{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);overflow:hidden;display:flex;flex-direction:column}
.ph{aspect-ratio:1/1;background:#EADCC3 center/cover no-repeat;position:relative;display:block}
.tag{position:absolute;top:10px;left:10px;font:700 .72rem "Hanken Grotesk";padding:4px 9px;border-radius:999px;color:#fff;background:var(--ink)}
.tag.colaboracion{background:var(--dorado);color:#2a1c05} .tag.atipica{background:var(--sirope)}
.ph .iglabel{position:absolute;bottom:9px;right:9px;color:#fff;filter:drop-shadow(0 1px 2px rgba(0,0,0,.6));font-size:20px}
.bd{padding:12px 14px 14px;display:flex;flex-direction:column;gap:9px;flex:1}
.meta{display:flex;justify-content:space-between;color:var(--ink2);font-size:.82rem;font-weight:600}
.nums{display:flex;gap:16px;flex-wrap:wrap}
.nums b{font-family:"Libre Franklin";font-weight:800;font-size:1.08rem;display:block;line-height:1}
.nums span{color:var(--ink2);font-size:.74rem}
.colab-con{font-size:.82rem;color:var(--sirope);font-weight:700}
/* Balanza de opinión */
.balanza{border-top:1px solid var(--line);padding-top:9px;margin-top:2px}
.balanza .t{font-size:.76rem;font-weight:700;color:var(--ink2);text-transform:uppercase;letter-spacing:.04em;margin-bottom:5px}
.barra-op{display:flex;height:8px;border-radius:999px;overflow:hidden;background:var(--line)}
.barra-op i{display:block}
.barra-op .p{background:var(--pos)} .barra-op .m{background:var(--neu)} .barra-op .g{background:var(--neg)}
.balanza .r{font-size:.84rem;margin-top:6px;color:var(--ink)}
.link{margin-top:auto;font-weight:700;font-size:.85rem;color:var(--rojo);text-decoration:none;display:inline-flex;gap:5px;align-items:center}
.link:hover{text-decoration:underline}

/* Categorías */
.cats{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin-top:16px}
.cat{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:15px 17px}
.cat .k{font-family:"Libre Franklin";font-weight:800;font-size:1.3rem}
.cat .nm{font-weight:700;margin:2px 0 4px} .cat.t .nm{color:var(--ink)} .cat.a .nm{color:var(--sirope)} .cat.c .nm{color:var(--dorado)}
.cat .ds{font-size:.86rem;color:var(--ink2)}

footer{border-top:1px solid var(--line);margin-top:6px}
footer .wrap{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:20px 22px;color:var(--ink2);font-size:.88rem}
.foot-14{display:inline-flex;align-items:center;gap:10px}
.foot-14 img{height:30px;width:auto}
.foot-dl{margin-left:auto;display:inline-flex;align-items:center}
.foot-dl img{height:26px;width:auto;display:block}
@media(prefers-color-scheme:dark){:root:not([data-theme="light"]) footer img{filter:brightness(0) invert(1)}}

/* Botón de descarga de PDF */
.sec-head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap}
.pdfbtn{background:var(--rojo);color:#fff;font:700 .9rem "Hanken Grotesk";text-decoration:none;
  padding:10px 18px;border-radius:999px;display:inline-flex;align-items:center;gap:7px;white-space:nowrap;
  box-shadow:0 2px 8px rgba(216,30,30,.25);transition:background .15s}
.pdfbtn:hover{background:var(--rojo-d)}

/* Impresión / PDF (A4 horizontal, server-side) */
@media print{
  @page{size:A4 landscape;margin:11mm}
  :root{--crema:#fff;--surface:#fff}
  body{background:#fff;font-size:11.5px}
  .barra, #pdfbtn, .link, .ph .iglabel{display:none !important}
  .wrap{max-width:none;padding:0}
  .hero{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  .hero .wrap{padding:10mm 8mm}
  main.wrap{padding:0 8mm}
  section{padding:12px 0;break-inside:avoid}
  .logo{width:96px;height:96px}
  .brand{font-size:1.7rem}
  .kpis{overflow:visible;flex-wrap:nowrap}
  .posts{grid-template-columns:repeat(4,1fr)}
  .post,.kpi,.cat,.hallazgos{break-inside:avoid;box-shadow:none}
  .barra-op i, .tag, .hero{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  footer{break-inside:avoid}
}
</style>
</head>
<body>
<svg style="display:none"><symbol id="ig" viewBox="0 0 24 24"><path fill="currentColor" d="M12 2.16c3.2 0 3.58.01 4.85.07 1.17.05 1.8.25 2.23.41.56.22.96.48 1.38.9.42.42.68.82.9 1.38.16.42.36 1.06.41 2.23.06 1.27.07 1.65.07 4.85s-.01 3.58-.07 4.85c-.05 1.17-.25 1.8-.41 2.23-.22.56-.48.96-.9 1.38-.42.42-.82.68-1.38.9-.42.16-1.06.36-2.23.41-1.27.06-1.65.07-4.85.07s-3.58-.01-4.85-.07c-1.17-.05-1.8-.25-2.23-.41a3.7 3.7 0 0 1-1.38-.9 3.7 3.7 0 0 1-.9-1.38c-.16-.42-.36-1.06-.41-2.23C2.17 15.58 2.16 15.2 2.16 12s.01-3.58.07-4.85c.05-1.17.25-1.8.41-2.23.22-.56.48-.96.9-1.38.42-.42.82-.68 1.38-.9.42-.16 1.06-.36 2.23-.41C8.42 2.17 8.8 2.16 12 2.16M12 0C8.74 0 8.33.01 7.05.07 5.78.13 4.9.33 4.14.63c-.79.3-1.46.72-2.12 1.38A5.86 5.86 0 0 0 .63 4.14c-.3.76-.5 1.64-.56 2.91C.01 8.33 0 8.74 0 12s.01 3.67.07 4.95c.06 1.27.26 2.15.56 2.91.3.79.72 1.46 1.38 2.12.66.66 1.33 1.08 2.12 1.38.76.3 1.64.5 2.91.56C8.33 23.99 8.74 24 12 24s3.67-.01 4.95-.07c1.27-.06 2.15-.26 2.91-.56a5.86 5.86 0 0 0 2.12-1.38 5.86 5.86 0 0 0 1.38-2.12c.3-.76.5-1.64.56-2.91.06-1.28.07-1.69.07-4.95s-.01-3.67-.07-4.95c-.06-1.27-.26-2.15-.56-2.91a5.86 5.86 0 0 0-1.38-2.12A5.86 5.86 0 0 0 19.86.63c-.76-.3-1.64-.5-2.91-.56C15.67.01 15.26 0 12 0m0 5.84A6.16 6.16 0 1 0 18.16 12 6.16 6.16 0 0 0 12 5.84M12 16a4 4 0 1 1 4-4 4 4 0 0 1-4 4m6.41-10.85a1.44 1.44 0 1 0 1.44 1.44 1.44 1.44 0 0 0-1.44-1.44"/></symbol></svg>

<header class="hero">
  <div class="wrap">
    <div class="topbar">
      <img class="logo" id="logo" src="/assets/logo-auntjemima.jpg" alt="Logo de Aunt Jemima">
      <div class="brandcol">
        <div class="brand">Aunt Jemima</div>
        <div class="brand-sub"><svg class="ig" aria-hidden="true"><use href="#ig"/></svg> Redes orgánicas · Instagram</div>
        <div class="cuenta"><svg class="ig" aria-hidden="true"><use href="#ig"/></svg> @<span id="handle"></span> · <b id="seg"></b>&nbsp;seguidores (dic)</div>
      </div>
    </div>
    <p class="lede" id="lede"></p>
    <div class="barra">
      <span class="et">Mes</span>
      <div class="seg" id="meses" role="tablist" aria-label="Mes"></div>
    </div>
  </div>
</header>

<main class="wrap">
  <section>
    <div class="sec-head">
      <div>
        <div class="eyebrow">Panorama orgánico</div>
        <h2 class="h2">Desempeño <span id="scope-lbl"></span></h2>
      </div>
      <a id="pdfbtn" class="pdfbtn" href="#" download>Descargar PDF ↓</a>
    </div>
    <p class="note">La cabecera usa solo publicaciones típicas (orgánicas); las atípicas y colaboraciones no cuentan aquí.</p>
    <div class="kpis" id="kpis"></div>
    <div class="hallazgos"><h3>Hallazgos</h3><p id="hallazgos"></p></div>
  </section>

  <section>
    <div class="eyebrow">Publicaciones</div>
    <h2 class="h2">Todo lo publicado <span id="scope-lbl2"></span></h2>
    <p class="note">Cada pieza marcada por categoría. La balanza de opinión aparece solo cuando hay más de 10 comentarios.</p>
    <div id="publicaciones"></div>
  </section>

  <section>
    <div class="eyebrow">Categorías</div>
    <h2 class="h2">Cómo se clasifican</h2>
    <div class="cats" id="cats"></div>
  </section>
</main>

<footer>
  <div class="wrap">
    <span class="foot-14"><img src="/assets/logo-14dias-ink.svg" alt="Catorce Días"> Reporte para Catorce Días</span>
    <a class="foot-dl" href="https://datalitica.com.co" target="_blank" rel="noopener" aria-label="Ir a datalitica.com.co"><img src="/assets/logo-datalitica.png" alt="Datalítica"></a>
  </div>
</footer>

<script>
const DATA = /*DATA*/null;
const $ = s => document.querySelector(s);
const fmt = n => (n==null) ? "n/d" : n.toLocaleString("es-CO");
const TIPO = {video:"Reel/Video", imagen:"Imagen", carrusel:"Carrusel"};
const CAT = {tipica:"Típica", atipica:"Atípica · pauta", colaboracion:"Colaboración"};
const IG = '<svg class="ig" aria-hidden="true"><use href="#ig"/></svg>';

function deltaHtml(d){
  if(d==null) return "";
  const cls = d>0?"up":(d<0?"down":"flat"), s = d>0?"▲ +":(d<0?"▼ ":"= ");
  return `<div class="d ${cls}">${s}${Math.abs(d)}% vs mes anterior</div>`;
}
function balanzaHtml(b){
  if(!b) return "";
  const tot = Math.max(b.pos+b.neu+b.neg,1);
  const w = x => (x/tot*100).toFixed(1)+"%";
  return `<div class="balanza"><div class="t">Balanza de opinión · ${fmt(b.pos+b.neu+b.neg)} comentarios leídos</div>
    <div class="barra-op"><i class="p" style="width:${w(b.pos)}"></i><i class="m" style="width:${w(b.neu)}"></i><i class="g" style="width:${w(b.neg)}"></i></div>
    <div class="r">${b.resumen}</div></div>`;
}
function postCard(p){
  const views = (p.tipo==="video" && p.reproducciones!=null)
      ? `<div><b>${fmt(p.reproducciones)}</b><span>reproducciones</span></div>` : "";
  const colab = p.colaboracion ? `<div class="colab-con">con @${p.colaboradores.join(", @")}</div>` : "";
  return `<div class="post">
    <a class="ph" href="${p.url}" target="_blank" rel="noopener" style="background-image:url('${p.img}')" aria-label="Abrir en Instagram">
      <span class="tag ${p.categoria}">${CAT[p.categoria]}</span><span class="iglabel">${IG}</span></a>
    <div class="bd">
      <div class="meta"><span>${p.fechaLabel}</span><span>${TIPO[p.tipo]}</span></div>
      <div class="nums">
        <div><b>${fmt(p.likes)}</b><span>me gusta</span></div>
        <div><b>${fmt(p.comentarios)}</b><span>comentarios</span></div>
        ${views}
      </div>${colab}${balanzaHtml(p.balanza)}
      <a class="link" href="${p.url}" target="_blank" rel="noopener">${IG} Ver en Instagram ↗</a>
    </div></div>`;
}

function render(scope){
  const k = DATA.kpis[scope];
  const sc = DATA.scopes.find(s=>s.id===scope);
  const posts = scope==="todo" ? DATA.posts : DATA.posts.filter(p=>p.mes===scope);
  const lbl = scope==="todo" ? "· jun a dic 2026" : "· "+sc.label;
  $("#scope-lbl").textContent = lbl; $("#scope-lbl2").textContent = lbl;

  const tiles = [
    ["Publicaciones", k.publicaciones, null],
    ["Me gusta", k.likes, k.deltas.likes],
    ["Comentarios", k.comentarios, k.deltas.comentarios],
    ["Interacciones", k.interacciones, k.deltas.interacciones],
    ["Reproducciones", k.reproducciones, null],
    ["Seguidores", k.seguidores, null],
  ];
  $("#kpis").innerHTML = tiles.map(([l,n,d])=>`
    <div class="kpi"><div class="n">${fmt(n)}</div><div class="l">${l}</div>${(d!=null)?deltaHtml(d):""}</div>`).join("");
  $("#hallazgos").textContent = DATA.hallazgos[scope] || "";
  const pb = $("#pdfbtn");
  pb.setAttribute("href", "pdf/"+scope+".pdf");
  pb.setAttribute("download", "aunt-jemima-"+(scope==="todo"?"periodo":scope)+".pdf");
  pb.textContent = "Descargar PDF · "+(sc.corto)+" ↓";

  $("#publicaciones").innerHTML = posts.length
    ? `<div class="posts">${posts.map(postCard).join("")}</div>`
    : `<p class="note">No hubo publicaciones en este período.</p>`;

  const cnt = c => posts.filter(p=>p.categoria===c).length;
  const cols = posts.flatMap(p=>p.colaboracion?p.colaboradores:[]);
  const cats = [
    ["t","Típicas","Publicaciones orgánicas de la marca. Son la base del panorama.", cnt("tipica")],
    ["a","Atípicas · pauta",`Interacciones > 5× la mediana del período (umbral ${fmt(DATA.umbral.valor)}). Probable pauta; se muestran aparte.`, cnt("atipica")],
    ["c","Colaboraciones",`Publicadas por un creador con la marca de coautora${cols.length?" ("+[...new Set(cols)].map(c=>"@"+c).join(", ")+")":""}.`, cnt("colaboracion")],
  ];
  $("#cats").innerHTML = cats.map(([cls,nm,ds,n])=>`
    <div class="cat ${cls}"><div class="k">${n}</div><div class="nm">${nm}</div><div class="ds">${ds}</div></div>`).join("");

  document.querySelectorAll("#meses button").forEach(b=>b.setAttribute("aria-selected", b.dataset.id===scope));
}

(function init(){
  $("#handle").textContent = DATA.cuenta.handle;
  $("#seg").textContent = fmt(DATA.cuenta.seguidores_actual);
  $("#lede").textContent = "Lo que publicó Aunt Jemima en Instagram entre junio y diciembre de 2026, con datos públicos capturados por nosotros.";
  $("#meses").innerHTML = DATA.scopes.map(s=>`<button role="tab" data-id="${s.id}" aria-selected="false">${s.label}</button>`).join("");
  $("#meses").addEventListener("click", e=>{ const b=e.target.closest("button"); if(b) render(b.dataset.id); });
  $("#logo").addEventListener("error", ()=>{ $("#logo").style.display="none"; });
  render("todo");
})();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    raise SystemExit(main())
