#!/usr/bin/env python3
"""Pruebas de la lógica pura de build.py (clasificación atípica, scopes, KPIs). Sin base de datos."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build  # noqa: E402


def _post(cod, mes, fecha, tipo, likes, com, repro=None, colab=False, colabs=None):
    return {"codigo": cod, "mes": mes, "fecha": fecha, "tipo": tipo, "likes": likes,
            "comentarios": com, "reproducciones": repro, "es_colaboracion": colab,
            "colaboradores": colabs or [], "url": f"https://instagram.com/p/{cod}/"}


POSTS = [
    _post("A", "2026-06", "2026-06-02T23:08:29.000Z", "imagen", 37, 3),
    _post("B", "2026-06", "2026-06-03T00:03:27.000Z", "imagen", 42, 18),
    _post("C", "2026-06", "2026-06-02T23:29:53.000Z", "video", 36, 1, repro=557),
    _post("D", "2026-06", "2026-06-09T16:11:57.000Z", "imagen", 2817, 359),            # atípica
    _post("E", "2026-06", "2026-06-09T23:02:08.000Z", "video", 2824, 32, repro=72375,  # atípica + colab
          colab=True, colabs=["b.eats___"]),
    _post("F", "2026-07", "2026-07-01T15:33:26.000Z", "imagen", 72, 28),
]


def test_clasificar_umbral_y_atipicas():
    posts, med, umbral = build.clasificar(POSTS)
    assert med == 80 and umbral == 400
    flag = {p["codigo"]: p["atipico"] for p in posts}
    assert flag == {"A": False, "B": False, "C": False, "D": True, "E": True, "F": False}


def test_scopes_solo_meses_con_publicaciones():
    sc = build.scopes_de(["2026-06", "2026-07"])
    assert [s["id"] for s in sc] == ["todo", "2026-06", "2026-07"]
    assert sc[1]["label"] == "Junio 2026"


def test_kpis_todo_solo_tipicas_sin_deltas():
    posts, _, _ = build.clasificar(POSTS)
    k = build.kpis_scope(posts, "todo", ["2026-06", "2026-07"], {}, 598)
    assert k["publicaciones"] == 4                 # A,B,C,F (D y E van aparte)
    assert k["likes"] == 37 + 42 + 36 + 72
    assert k["interacciones"] == 40 + 60 + 37 + 100
    assert k["reproducciones"] == 557              # solo el video típico
    assert k["seguidores"] == 598
    assert k["deltas"] == {}                        # 'todo' no compara contra mes anterior


def test_kpis_julio_delta_vs_junio():
    posts, _, _ = build.clasificar(POSTS)
    k = build.kpis_scope(posts, "2026-07", ["2026-06", "2026-07"], {}, 598)
    assert k["seguidores"] is None                  # jul sin medición de seguidores
    assert k["deltas"]["interacciones"] == build.delta_pct(100, 137)
    assert k["deltas"]["likes"] == build.delta_pct(72, 115)


def test_hallazgos_es_parrafo():
    posts, _, _ = build.clasificar(POSTS)
    k = build.kpis_scope(posts, "todo", ["2026-06", "2026-07"], {}, 598)
    h = build.hallazgos(posts, "todo", k)
    assert isinstance(h, str)
    assert "6 piezas" in h                                   # 6 publicaciones en el fixture
    assert "4 típicas, 1 atípica, 1 colaboración" in h
    assert "237 interacciones" in h                          # interacciones típicas (40+60+37+100)
    assert "concentran el 99%" in h                          # alcance de colaboraciones


def test_frase_opinion():
    assert build.frase_opinion([{"balanza": None}]) is None
    dividida = build.frase_opinion([{"balanza": {"pos": 10, "neu": 8, "neg": 8}}])
    assert "dividida" in dividida                              # 8/26 = 31% en contra
    positiva = build.frase_opinion([{"balanza": {"pos": 25, "neu": 5, "neg": 0}}])
    assert "mayormente positiva" in positiva


def test_balanza_solo_mas_de_10_comentarios():
    # fixture: F (jul) tiene 28 comentarios -> recibe balanza; A (3 com) no
    posts_raw = [
        _post("F", "2026-07", "2026-07-01T15:33:26.000Z", "imagen", 72, 28),
        _post("A", "2026-06", "2026-06-02T23:08:29.000Z", "imagen", 37, 3),
    ]
    bal = {"F": {"pos": 20, "neu": 5, "neg": 3, "resumen": "ok"},
           "A": {"pos": 1, "neu": 1, "neg": 1, "resumen": "no debería aparecer"}}
    d = build.preparar(posts_raw, [], bal)
    by = {p["codigo"]: p for p in d["posts"]}
    assert by["F"]["balanza"]["pos"] == 20
    assert by["A"]["balanza"] is None


if __name__ == "__main__":
    import traceback
    fallos = 0
    for nombre, fn in sorted(globals().items()):
        if nombre.startswith("test_") and callable(fn):
            try:
                fn(); print("PASÓ", nombre)
            except Exception:
                fallos += 1; print("FALLÓ", nombre); traceback.print_exc()
    raise SystemExit(1 if fallos else 0)
