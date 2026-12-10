#!/usr/bin/env python3
"""render_pdf.py — PDF por mes del dashboard de Aunt Jemima (A4 horizontal), server-side con Chromium.

Levanta un servidor local con la raíz del repo, abre el dashboard, selecciona cada mes y exporta
su vista a PDF en pdf/<scope>.pdf (scope = 'todo' o 'AAAA-MM'). Usa el CSS de impresión de la página,
no el diálogo del navegador. Los scopes salen del propio index.html (los meses con publicaciones).

Uso (con el venv que tiene el navegador, ~/ops/ig-comentarios/.venv):
    python -I scripts/render_pdf.py [scope ...]      # sin args: todos los del index.html
"""
from __future__ import annotations

import functools
import http.server
import json
import re
import socketserver
import sys
import threading
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    from patchright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parent.parent
PUERTO = 8799


def scopes_de_index() -> list[str]:
    html = (REPO / "index.html").read_text(encoding="utf-8")
    data = json.loads(re.search(r"const DATA = (\{.*?\});\n", html, re.S).group(1))
    return [s["id"] for s in data["scopes"]]


def servir() -> socketserver.TCPServer:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(REPO))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PUERTO), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main() -> int:
    scopes = sys.argv[1:] or scopes_de_index()
    pdf_dir = REPO / "pdf"
    pdf_dir.mkdir(exist_ok=True)
    httpd = servir()
    hechos, avisos = [], []
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page()
            for scope in scopes:
                page.goto(f"http://127.0.0.1:{PUERTO}/", wait_until="networkidle")
                page.click(f'button[data-id="{scope}"]')
                page.wait_for_timeout(700)
                destino = pdf_dir / f"{scope}.pdf"
                # page.pdf() ya renderiza con media 'print'; no emular print antes
                # (ocultaría el selector y rompería el clic del siguiente mes).
                page.pdf(path=str(destino), format="A4", landscape=True, print_background=True,
                         margin={"top": "0", "bottom": "0", "left": "0", "right": "0"})
                kb = destino.stat().st_size // 1024
                hechos.append(f"{scope} ({kb} KB)")
                if kb < 20:
                    avisos.append(f"{scope}: PDF muy liviano ({kb} KB), revisar")
            b.close()
    finally:
        httpd.shutdown()
    print("PDFs generados:", ", ".join(hechos))
    if avisos:
        print("AVISOS:", "; ".join(avisos), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
