# RUNBOOK · Dashboard de redes de Aunt Jemima

Dashboard orgánico de redes de **Aunt Jemima** (marca de Alimentos Polar Colombia).
Nosotros: **Datalítica**. Cliente que paga: **Catorce Días** (agencia). Modelo: dashboard de Comapan.
**Felipe Agency no aparece en este proyecto.**

- Repo: `github.com/kevinromeroe/auntjemima-social` (público; GitHub Pages lo exige).
- Dominio: `auntjemima.datalitica.com.co` — **CNAME lo agrega Kevin en la 2ª iteración** (aún no configurado).
- Base de datos: **PostgreSQL local en el OptiPlex** (base `auntjemima`, `CLIENT_ID = auntjemima`). Única fuente;
  la página se hornea al construir y no consulta la base en vivo. Entra al backup nocturno (restic). Sin Supabase.
  Esquema en `db/schema.sql`. Conexión local por auth peer (`postgresql:///auntjemima`), sin claves en el repo.
- Cuenta: solo Instagram `@auntjemimacol` (~598 seguidores, verificado 10-dic-2026).
- Período: 1-jun-2026 → corte de diciembre (diciembre = mes en curso, corte 10-dic; cierre definitivo en enero).

## Captura — TODO en el OptiPlex, SIN Apify
Esquema del worker del Creator Scorecard. Consultas de visitante (sin sesión), corren **sin pantalla**:
- `fichas-creadores/scripts/ig_sin_sesion.py` → perfil (seguidores exactos), publicaciones (fecha, tipo, likes,
  comentarios), comentarios.
- `ops/influencers/ig_vistas.py` → reproducciones de reels (`play_count`).
- `fichas-creadores/scripts/detectar_colaboraciones.py` → marca colaboraciones vs propias y los colaboradores.

Por publicación: fecha, tipo, likes, comentarios, reproducciones, colaboradores e imagen.
Por cuenta: seguidores exactos al cierre de cada mes (nunca redondeados).

**Comando (en el OptiPlex, con el venv que tiene patchright):**
```
~/ops/ig-comentarios/.venv/bin/python -I scripts/capturar.py --desde 2026-06-01 --ingestar
```
`capturar.py` orquesta perfil + publicaciones + vistas, guarda crudos sin sobrescribir en
`~/datos/clientes/aunt-jemima/instagram/crudos/<fecha>/` y, con `--ingestar`, carga a la base con `ingest.py`.
La ingesta tiene el candado: si perfil o publicaciones fallan, no toca la base.

**Límites honestos de Instagram sin sesión:**
- Reproducciones solo existen en reels/videos; fotos y carruseles no tienen (no es dato faltante).
- Seguidores históricos no se recuperan: exactos desde **diciembre 2026**; jun–nov quedan **"n/d"**.
  (Opción futura si Kevin quiere: recuperar algunos de archive.org, como hace Comapan.)
- Si Instagram pide verificación/captcha: el worker se detiene y avisa; no se hace clic (regla 6).

## Reglas de negocio (iguales a Comapan)
- **Atípico/pauta** = engagement > 5× la mediana del período (piso 5). Cabecera, ranking y tabla comparada
  solo con publicaciones **típicas**; las atípicas se muestran aparte.
- **Ranking** = cambio **absoluto** vs mes anterior. KPIs del panorama en **%**.
- Solo datos públicos capturados por nosotros; nunca exportes del cliente.

## Pipeline (heredar arreglos de Comapan/SendWave)
- La ingesta **no toca la base si la captura falla**: sale con error y no publica un dashboard incompleto.
- El **cierre de mes reingiere el mes anterior sin pisar sus seguidores**.
- **PDF server-side con Playwright** (A4 horizontal), uno por mes. **La calidad del PDF la valida Kevin:**
  el worker solo avisa que se generó y qué advertencias dio.

## Actualización automática (lunes y viernes 7:00 Bogotá)
Cron → `~/ops/auntjemima/actualizar.sh`: captura sin Apify → ingesta (con candado) → `build.py` →
`render_pdf.py` → commit/push → aviso por Telegram (`whatsapp` de `~/ops/lib.sh`). Si la captura falla,
no toca la base ni publica y avisa. La **balanza de opinión no se recalcula en el cron** (es curada por
Claude leyendo comentarios); se refresca a mano con `ig_sin_sesion.py comentarios` + actualizar `config/balanza.json`.

## Operación manual (orden importa)
1. Captura: `~/ops/ig-comentarios/.venv/bin/python -I scripts/capturar.py --desde 2026-06-01 --ingestar`.
2. Build: `python3 scripts/build.py`.
3. PDF: `~/ops/ig-comentarios/.venv/bin/python -I scripts/render_pdf.py` → `pdf/<scope>.pdf` (A4 horizontal).
4. Commit/push; verificar `auntjemima.datalitica.com.co`.

## PDF
- Botón "Descargar PDF" en el panorama: descarga el PDF server-side del mes seleccionado (`pdf/<scope>.pdf`).
- `render_pdf.py` usa Chromium (patchright) y el CSS `@media print` de la página (A4 horizontal). **La calidad la valida Kevin.**
- Entrega al cliente: los PDF quedan en el repo y en la web; Kevin los baja y los envía (carpeta Drive "Entregas Aunt Jemima" la maneja Kevin).

## Forma de trabajo
- Claude edita en el clon del OptiPlex (`~/repos/auntjemima-social`) y valida (`py_compile`, YAML, lógica).
- Kevin hace commit + push en GitHub Desktop (clon `C:\Users\kevin\Documents\GitHub\auntjemima-social`),
  salvo que pida a Claude subirlo.
- Insumos propios en `~/datos/clientes/aunt-jemima/instagram/insumos/` (sin mezclar con otros clientes).
- Nada se borra sin el sí de Kevin.

## Pendiente de Kevin (no lo hace Claude)
- [ ] 2ª iteración: configurar el **CNAME** (`auntjemima.datalitica.com.co → kevinromeroe.github.io`) y activar
      *Enforce HTTPS* en GitHub Pages.
- [ ] Aprobar **paleta y tipografía** (Fase 6) antes de aplicarlas y publicar.
- [ ] Validar la **calidad del PDF** por mes.
- [ ] Confirmar contacto de la agencia para este proyecto.

## Estado
- **Fase 1–2 (10-dic-2026):** repo creado, estructura base, DNS + `CNAME`, GitHub Pages en línea con HTTPS
  (`https://auntjemima.datalitica.com.co`, `noindex`). Sin Apify, sin "diagnóstico", FB/TikTok listas pero off.
- **Fase 3 (10-dic-2026):** base **PostgreSQL local `auntjemima`** creada con el esquema (`db/schema.sql`);
  cuenta `@auntjemimacol` registrada. `auntjemima` agregado a `NOMBRES` en `~/ops/visitas.py`.
- **Fase 4–5 (10-dic-2026):** captura en el OptiPlex SIN Apify lista y validada (`scripts/capturar.py`,
  `vistas.py`, `ingest.py` + `tests/test_ingest.py`). Backfill jun–dic cargado: **8 publicaciones**,
  seguidores dic = **598**, reproducciones de los 3 videos, 2 colaboraciones (@b.eats___, @alessandrolopezt_).
  Meses con contenido: jun (6), jul (1), nov (1); ago/sep/oct/dic sin publicaciones.
- **Decisión 10-dic:** el selector de meses muestra **solo meses con publicaciones** (jun, jul, nov hoy).
- **Fase 6 (10-dic-2026):** diseño y build listos (`scripts/build.py` hornea `index.html` desde la base).
  Paleta sirope/mantequilla sobre #A8551A, tipografía Fraunces + Hanken Grotesk, logo Catorce Días (D14S) y
  Datalítica. Panorama solo típicas, atípicas con la regla, colaboraciones aparte (vistas reales). Miniaturas
  en `assets/thumbs/`. Publicado en la URL (noindex) **pendiente de aprobación de diseño por Kevin**.
- **Pendiente:** aprobación de diseño de Kevin, PDF por mes con Playwright y rutina mensual (Fase 7).

Build:  `python3 scripts/build.py`  (regenera index.html desde la base; luego commit/push).
