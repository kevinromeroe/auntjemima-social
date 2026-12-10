#!/usr/bin/env python3
"""build.py — Genera index.html del dashboard de Aunt Jemima desde la base local 'auntjemima'.

Hornea los números en la página (sitio estático; el visitante no consulta la base).
Reglas de negocio (Comapan):
- Atípica/pauta = interacciones (likes+comentarios) > 5× la mediana del período (piso 5).
- Panorama (cabecera) y publicaciones típicas: solo típicas. Atípicas y colaboraciones van aparte.
- Variaciones vs el mes anterior con datos (memoria 'comparar-mes-anterior'); si no aplica, '—'.
- Selector de meses: solo meses con publicaciones (decisión Kevin 10-dic).
- Nada se redondea; seguidores de meses sin medición = 'n/d'.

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


def q(dsn: str, sql: str) -> list[dict]:
    r = subprocess.run(["psql", dsn, "-At", "-c",
                        f"select coalesce(json_agg(t), '[]') from ({sql}) t;"],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout.strip())


def fmt(n) -> str:
    if n is None:
        return "n/d"
    return f"{n:,}".replace(",", ".")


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
        posts.append({
            "codigo": p["codigo"], "mes": p["mes"],
            "fechaLabel": f"{dt.day} {MESES_AB[dt.month]}",
            "tipo": p["tipo"], "likes": p["likes"], "comentarios": p["comentarios"],
            "reproducciones": p["reproducciones"], "interacciones": i,
            "atipico": i > umbral, "colaboracion": bool(p["es_colaboracion"]),
            "colaboradores": p["colaboradores"] or [], "url": p["url"],
            "img": f"assets/thumbs/{p['codigo']}.jpg",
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
    return [p for p in ps if not p["atipico"] and not p["colaboracion"]]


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
    tip = [p for p in ps if not p["atipico"] and not p["colaboracion"]]
    ati = [p for p in ps if p["atipico"] and not p["colaboracion"]]
    col = [p for p in ps if p["colaboracion"]]
    return ps, tip, ati, col


def hallazgos(posts: list[dict], scope_id: str, k: dict) -> list[str]:
    """Hallazgos en lenguaje claro, calculados de los datos reales. Función pura."""
    ps, tip, ati, col = grupos(posts, scope_id)
    if not ps:
        return ["Sin publicaciones en este período."]
    h = []
    partes = [f"{len(tip)} típica(s)"]
    if ati:
        partes.append(f"{len(ati)} atípica(s)")
    if col:
        partes.append(f"{len(col)} colaboración(es)")
    h.append(f"{len(ps)} publicaciones en total: " + ", ".join(partes) + ".")
    repro_total = suma(ps, "reproducciones")
    repro_col = suma(col, "reproducciones")
    if repro_col and repro_total:
        h.append(f"Las colaboraciones con creadores aportan {round(repro_col / repro_total * 100)}% de "
                 f"las reproducciones ({fmt(repro_col)} de {fmt(repro_total)}).")
    if tip:
        top = max(tip, key=lambda p: p["interacciones"])
        h.append(f"La publicación típica con más interacciones ({top['fechaLabel']}): "
                 f"{fmt(top['likes'])} me gusta y {fmt(top['comentarios'])} comentarios.")
    d = k["deltas"].get("interacciones")
    if d is not None:
        h.append(f"Las interacciones típicas {'subieron' if d > 0 else 'bajaron'} {abs(d)}% "
                 f"frente al mes anterior.")
    if ati:
        h.append(f"{len(ati)} publicación(es) marcada(s) como atípica/pauta (interacciones > 5× la mediana "
                 f"del período) y dejada(s) fuera del orgánico.")
    return h


def preparar(posts_raw: list[dict], seg_raw: list[dict]) -> dict:
    """Arma el DATA que se hornea en la página. Función pura (sin base de datos ni archivos)."""
    seg = {s["mes"]: s["seguidores"] for s in seg_raw}
    seg_actual = seg.get(max(seg)) if seg else None
    posts, med, umbral = clasificar(posts_raw)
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
    a = ap.parse_args()

    posts_raw = q(a.dsn, "select codigo, mes, fecha, tipo, coalesce(likes,0) likes, "
                         "coalesce(comentarios,0) comentarios, reproducciones, es_colaboracion, "
                         "colaboradores, url from publicaciones order by fecha")
    seg_raw = q(a.dsn, "select mes, seguidores from seguidores_mes where red='instagram'")
    data = preparar(posts_raw, seg_raw)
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
<script async src="/gc.js"></script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Libre+Franklin:wght@500;600;700;800&family=Hanken+Grotesk:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
:root{
  --rojo:#D81E1E; --rojo-d:#A5141A; --crema:#FBF4E8; --surface:#FFFFFF;
  --ink:#241611; --ink2:#6E5A4C; --dorado:#C98A12; --sirope:#A8551A;
  --line:#ECDFC9; --up:#2F7D4F; --down:#C0392B; --radius:12px;
}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
  --crema:#1C140D; --surface:#271C12; --ink:#F4E9DB; --ink2:#C2AD97;
  --rojo:#F0564E; --rojo-d:#F3978F; --line:#3A2C1D; --dorado:#E7B24A; --sirope:#D58A48;
}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--crema);color:var(--ink);
  font-family:"Hanken Grotesk",system-ui,sans-serif;line-height:1.5;font-size:16px}
.wrap{max-width:1040px;margin:0 auto;padding:0 20px}
h1,h2,h3{font-family:"Libre Franklin",Arial,sans-serif;font-weight:800;line-height:1.1;margin:0}
a{color:inherit}

/* Hero */
.hero{background:linear-gradient(165deg, var(--rojo) 0%, var(--rojo-d) 100%);color:#FFF4F0}
.hero .wrap{padding:24px 20px 28px}
.topbar{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.logo{width:54px;height:54px;border-radius:50%;object-fit:cover;background:#fff;
  border:2px solid rgba(255,255,255,.65);flex:0 0 auto}
.brand{font-family:"Libre Franklin";font-weight:800;font-size:clamp(1.7rem,4.5vw,2.5rem);letter-spacing:-.01em;color:#fff}
.brand span{display:block;font-family:"Hanken Grotesk";font-weight:600;font-size:.76rem;letter-spacing:.12em;
  text-transform:uppercase;color:#FAD4CF;margin-top:3px}
.cuenta{margin-left:auto;text-align:right;font-size:.9rem;color:#F7C9C3}
.cuenta b{display:block;font-size:1.1rem;color:#fff;font-family:"Libre Franklin";font-weight:800}
.lede{margin:18px 0 4px;max-width:62ch;font-size:1.02rem;color:#FBE4E0}
.meses{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.meses button{font:600 .9rem "Hanken Grotesk";color:#FFF0ED;background:rgba(255,255,255,.12);
  border:1px solid rgba(255,255,255,.32);padding:8px 15px;border-radius:999px;cursor:pointer;transition:background .15s}
.meses button:hover{background:rgba(255,255,255,.22)}
.meses button[aria-selected="true"]{background:#fff;color:var(--rojo-d);border-color:#fff}

section{padding:32px 0}
.eyebrow{font-family:"Libre Franklin";font-weight:700;color:var(--rojo);font-size:.78rem;
  letter-spacing:.1em;text-transform:uppercase;margin-bottom:6px}
.h2{font-size:clamp(1.35rem,3.2vw,1.85rem);margin-bottom:4px}
.note{color:var(--ink2);font-size:.93rem;margin:.3em 0 0}

/* KPIs */
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));gap:13px;margin-top:18px}
.kpi{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:15px 17px}
.kpi .n{font-family:"Libre Franklin";font-weight:800;font-size:1.8rem;letter-spacing:-.02em;line-height:1}
.kpi .l{color:var(--ink2);font-size:.78rem;font-weight:600;margin-top:7px;text-transform:uppercase;letter-spacing:.05em}
.kpi .d{font-size:.8rem;font-weight:700;margin-top:6px}
.d.up{color:var(--up)} .d.down{color:var(--down)} .d.flat{color:var(--ink2)}
.kpi.wide{grid-column:span 2}
@media(max-width:520px){.kpi.wide{grid-column:span 1}}

/* Hallazgos */
.hallazgos{margin-top:18px;background:var(--surface);border:1px solid var(--line);
  border-left:4px solid var(--rojo);border-radius:var(--radius);padding:16px 20px}
.hallazgos h3{font-size:1rem;color:var(--rojo-d);margin-bottom:8px}
.hallazgos ul{margin:0;padding-left:18px}
.hallazgos li{margin:6px 0;font-size:.96rem}

/* Posts */
.posts{display:grid;grid-template-columns:repeat(auto-fill,minmax(228px,1fr));gap:16px;margin-top:18px}
.post{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);overflow:hidden;display:flex;flex-direction:column}
.post .ph{aspect-ratio:1/1;background:#EADCC3 center/cover no-repeat;position:relative;display:block}
.post .tag{position:absolute;top:10px;left:10px;font:700 .72rem "Hanken Grotesk";padding:4px 9px;border-radius:999px;color:#fff;background:var(--ink)}
.post .tag.colab{background:var(--dorado);color:#2a1c05} .post .tag.atip{background:var(--sirope)}
.post .bd{padding:12px 14px 14px;display:flex;flex-direction:column;gap:9px;flex:1}
.post .meta{display:flex;justify-content:space-between;color:var(--ink2);font-size:.82rem;font-weight:600}
.post .nums{display:flex;gap:16px;flex-wrap:wrap}
.post .nums b{font-family:"Libre Franklin";font-weight:800;font-size:1.1rem;display:block;line-height:1}
.post .nums span{color:var(--ink2);font-size:.75rem}
.post .colab-con{font-size:.82rem;color:var(--sirope);font-weight:700}
.post .link{margin-top:auto;font-weight:700;font-size:.85rem;color:var(--rojo);text-decoration:none;display:inline-flex;gap:5px;align-items:center}
.post .link:hover{text-decoration:underline}
.empty{background:var(--surface);border:1px dashed var(--line);border-radius:var(--radius);padding:24px;color:var(--ink2);text-align:center;margin-top:18px}
.aparte{border-top:2px solid var(--line)}
.why{background:rgba(216,30,30,.06);border:1px solid var(--line);border-radius:var(--radius);padding:12px 16px;margin-top:12px;font-size:.9rem;color:var(--ink2)}
.why b{color:var(--ink)}

footer{border-top:1px solid var(--line);margin-top:8px}
footer .wrap{display:flex;align-items:center;gap:14px;flex-wrap:wrap;padding:20px;color:var(--ink2);font-size:.85rem}
footer img{height:26px}
.byd{margin-left:auto;font-family:"Libre Franklin";font-weight:800;color:var(--rojo-d);font-size:1rem}
@media(prefers-color-scheme:dark){:root:not([data-theme="light"]) footer img{filter:brightness(0) invert(1);opacity:.8}}
</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <div class="topbar">
      <img class="logo" id="logo" src="/assets/logo-auntjemima.jpg" alt="Aunt Jemima">
      <div class="brand">Aunt Jemima<span>Redes orgánicas · Instagram</span></div>
      <div class="cuenta">@<span id="handle"></span><b id="seg"></b>seguidores (dic)</div>
    </div>
    <p class="lede" id="lede"></p>
    <div class="meses" id="meses" role="tablist" aria-label="Mes"></div>
  </div>
</header>

<main class="wrap">
  <section>
    <div class="eyebrow">Panorama</div>
    <h2 class="h2">Desempeño orgánico <span id="scope-lbl"></span></h2>
    <p class="note">Solo publicaciones típicas (orgánicas). Las atípicas y las colaboraciones se muestran aparte.</p>
    <div class="kpis" id="kpis"></div>
    <div class="hallazgos"><h3>Hallazgos</h3><ul id="hallazgos"></ul></div>
  </section>

  <section>
    <div class="eyebrow">Publicaciones típicas</div>
    <h2 class="h2">Lo orgánico del período</h2>
    <div id="tipicas"></div>
  </section>

  <section class="aparte">
    <div class="eyebrow">Fuera del orgánico típico</div>
    <h2 class="h2">Atípicas · probable pauta</h2>
    <div class="why" id="why-atip"></div>
    <div id="atipicas"></div>
  </section>

  <section class="aparte">
    <div class="eyebrow">Fuera del orgánico típico</div>
    <h2 class="h2">Colaboraciones con creadores</h2>
    <p class="note">Contenido publicado por un creador con Aunt Jemima como coautora. Se marca aparte del orgánico propio.</p>
    <div id="colaboraciones"></div>
  </section>
</main>

<footer>
  <div class="wrap">
    <img src="/assets/logo-14dias.svg" alt="Catorce Días">
    <span>Reporte para Catorce Días</span>
    <span class="byd">Datalítica</span>
  </div>
</footer>

<script>
const DATA = /*DATA*/null;
const $ = s => document.querySelector(s);
const fmt = n => (n==null) ? "n/d" : n.toLocaleString("es-CO");
const TIPO = {video:"Reel/Video", imagen:"Imagen", carrusel:"Carrusel"};

function deltaHtml(d){
  if(d==null) return "";
  const cls = d>0?"up":(d<0?"down":"flat");
  const s = d>0?"▲ +":(d<0?"▼ ":"= ");
  return `<div class="d ${cls}">${s}${Math.abs(d)}% vs mes anterior</div>`;
}
function postCard(p){
  const tag = p.colaboracion ? `<span class="tag colab">Colaboración</span>`
            : (p.atipico ? `<span class="tag atip">Atípica</span>` : `<span class="tag">${TIPO[p.tipo]}</span>`);
  const views = (p.tipo==="video" && p.reproducciones!=null)
      ? `<div><b>${fmt(p.reproducciones)}</b><span>reproducciones</span></div>` : "";
  const colab = p.colaboracion ? `<div class="colab-con">con @${p.colaboradores.join(", @")}</div>` : "";
  return `<div class="post">
    <a class="ph" href="${p.url}" target="_blank" rel="noopener" style="background-image:url('${p.img}')" aria-label="Abrir en Instagram">${tag}</a>
    <div class="bd">
      <div class="meta"><span>${p.fechaLabel}</span><span>${TIPO[p.tipo]}</span></div>
      <div class="nums">
        <div><b>${fmt(p.likes)}</b><span>me gusta</span></div>
        <div><b>${fmt(p.comentarios)}</b><span>comentarios</span></div>
        ${views}
      </div>${colab}
      <a class="link" href="${p.url}" target="_blank" rel="noopener">Ver en Instagram ↗</a>
    </div></div>`;
}
function grid(arr, vacio){
  if(!arr.length) return `<div class="empty">${vacio}</div>`;
  return `<div class="posts">${arr.map(postCard).join("")}</div>`;
}

function render(scope){
  const k = DATA.kpis[scope];
  const sc = DATA.scopes.find(s=>s.id===scope);
  const posts = scope==="todo" ? DATA.posts : DATA.posts.filter(p=>p.mes===scope);
  const tip = posts.filter(p=>!p.atipico && !p.colaboracion);
  const ati = posts.filter(p=>p.atipico && !p.colaboracion);
  const col = posts.filter(p=>p.colaboracion);

  $("#scope-lbl").textContent = scope==="todo" ? "· jun a dic 2026" : "· "+sc.label;
  const tiles = [
    ["Publicaciones", k.publicaciones, null, "wide"],
    ["Me gusta", k.likes, k.deltas.likes],
    ["Comentarios", k.comentarios, k.deltas.comentarios],
    ["Interacciones", k.interacciones, k.deltas.interacciones],
    ["Reproducciones", k.reproducciones, null],
    ["Seguidores", k.seguidores, null],
  ];
  $("#kpis").innerHTML = tiles.map(([l,n,d,cls])=>`
    <div class="kpi ${cls||""}"><div class="n">${fmt(n)}</div><div class="l">${l}</div>${(d!=null)?deltaHtml(d):""}</div>`).join("");
  $("#hallazgos").innerHTML = (DATA.hallazgos[scope]||[]).map(t=>`<li>${t}</li>`).join("");

  $("#tipicas").innerHTML = grid(tip,"No hubo publicaciones típicas en este período.");
  $("#atipicas").innerHTML = grid(ati,"Sin publicaciones atípicas en este período.");
  $("#colaboraciones").innerHTML = grid(col,"Sin colaboraciones con creadores en este período.");
  $("#why-atip").innerHTML = `<b>Regla:</b> una publicación es atípica (probable pauta) cuando sus interacciones superan 5× la mediana del período — mediana ${fmt(DATA.umbral.mediana)}, umbral <b>${fmt(DATA.umbral.valor)}</b>. No entran en el panorama ni en el orgánico típico.`;
  document.querySelectorAll("#meses button").forEach(b=>b.setAttribute("aria-selected", b.dataset.id===scope));
}

(function init(){
  $("#handle").textContent = DATA.cuenta.handle;
  $("#seg").textContent = fmt(DATA.cuenta.seguidores_actual);
  $("#lede").textContent = "Lo que publicó la marca en Instagram entre junio y diciembre de 2026, con datos públicos capturados por nosotros. Elige un mes para ver su detalle.";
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
