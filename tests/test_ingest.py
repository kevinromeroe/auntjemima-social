#!/usr/bin/env python3
"""Pruebas de la transformación de ingest.py (lógica pura, sin base de datos)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ingest  # noqa: E402


def test_colaboracion_dueno_creador():
    # Publicación cuyo dueño es un creador y la marca es coautora -> colaboración
    p = {"ownerUsername": "b.eats___",
         "coauthorProducers": [{"username": "auntjemimacol"}]}
    assert ingest.colaboradores(p) == ["b.eats___"]


def test_propia_sin_colaboradores():
    p = {"ownerUsername": "auntjemimacol", "coauthorProducers": []}
    assert ingest.colaboradores(p) == []


def test_tipo():
    assert ingest.tipo_norm({"type": "Video"}) == "video"
    assert ingest.tipo_norm({"type": "Image"}) == "imagen"
    assert ingest.tipo_norm({"type": "Sidecar"}) == "carrusel"
    assert ingest.tipo_norm({"type": "Image", "productType": "clips"}) == "video"


def test_mes_bogota_cruza_medianoche():
    # 2026-07-01 03:30 UTC -> 2026-06-30 22:30 Bogotá -> mes junio
    assert ingest.mes_bogota("2026-07-01T03:30:00.000Z") == "2026-06"
    assert ingest.mes_bogota("2026-07-01T15:33:26.000Z") == "2026-07"


def test_reproducciones_solo_video():
    perfil = [{"followersCount": 598}]
    pubs = [
        {"shortCode": "VID1", "timestamp": "2026-06-09T23:02:08.000Z", "type": "Video",
         "ownerUsername": "auntjemimacol", "likesCount": 557, "commentsCount": 4},
        {"shortCode": "IMG1", "timestamp": "2026-06-03T00:03:27.000Z", "type": "Image",
         "ownerUsername": "auntjemimacol", "likesCount": 42, "commentsCount": 18},
    ]
    vistas = {"VID1": 557, "IMG1": 9999}  # IMG1 no debe recibir reproducciones
    d = ingest.transformar(perfil, pubs, vistas, "2026-12")
    by = {x["codigo"]: x for x in d["publicaciones"]}
    assert by["VID1"]["reproducciones"] == 557
    assert by["IMG1"]["reproducciones"] is None
    assert d["seguidores_mes"] == 598


if __name__ == "__main__":
    import traceback
    fallos = 0
    for nombre, fn in sorted(globals().items()):
        if nombre.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASÓ", nombre)
            except Exception:
                fallos += 1
                print("FALLÓ", nombre)
                traceback.print_exc()
    raise SystemExit(1 if fallos else 0)
