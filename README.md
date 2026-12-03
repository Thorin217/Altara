<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="frontend/public/brand/altara-logo-fondo-oscuro.svg">
    <img src="frontend/public/brand/altara-logo.svg" alt="Altara by Siman" width="260">
  </picture>
</p>

# Altara · Alta inteligente de productos eCommerce

Prototipo para Arcadia Retail (caso ficticio). Toma Excel, fichas técnicas en PDF y correos de aclaración de
proveedores, y genera por producto un **registro estructurado listo para revisión**: categoría, atributos con su
evidencia, faltantes, conflictos, título, descripción y un estado `APROBADO` / `REVISION_HUMANA` con sus motivos.

> **Principio:** la IA propone y siempre cita su fuente; el código verifica y decide; lo dudoso lo revisa una persona.

## Estado

| Pieza | Estado |
|---|---|
| Pasos 1–8 del pipeline (ingesta → extracción → verificación → reglas → contenido → decisión → salida) | ✅ |
| Modo sin IA (línea base) y modo con IA, con la misma salida intermedia | ✅ |
| Proveedor de IA intercambiable (OpenAI o Gemini, por `.env`) y procesamiento en paralelo | ✅ |
| Evaluación contra `data/expected/expected_results.json` | ✅ 25/25 sin IA y con ambos modelos, 0 aprobados indebidos |
| API (FastAPI) + PostgreSQL: paquetes, corridas con progreso, registros, decisiones | ✅ |
| Carga de paquetes desde la interfaz (archivos sueltos o .zip) y procesamiento en segundo plano | ✅ |
| Reglas de contenido administrables (activar, texto, parámetros) con historial | ✅ solo administradores |
| Reglas propias sin programar (rango, obligatorio, palabras prohibidas, valores permitidos, lenguaje natural con IA) con vista previa | ✅ |
| Proveedores: índice y nivel A/B/C, política de revisión, equivalencias de categoría por proveedor | ✅ |
| Paquetes con otra estructura: columnas con otros nombres, fichas sin el formato del caso, correos .eml | ✅ |
| Taxonomía administrable: categorías, atributos, palabras clave, alias de fichas | ✅ |
| Unidades y conversiones administrables; la IA reconoce unidades y propone factores, una persona los aprueba | ✅ |
| Plantilla de alta descargable para proveedores y flujo de recepción en Cargas | ✅ |
| Documentos que llegan después: se suman al paquete y se reprocesa conservando lo revisado | ✅ |
| Revisor completa datos faltantes declarando la fuente; bitácora por producto | ✅ |
| Bandeja, panel, catálogo e historial con paginación del lado del servidor | ✅ |
| Inicio de sesión (scrypt + cookie firmada); decisiones firmadas por el usuario | ✅ |
| Docker Compose (db · backend · frontend) | ✅ |
| Tests (`pytest`): ingesta, formatos, reglas, pipeline contra lo esperado, API de punta a punta | ✅ 51 |

## Resultados (paquete de ejemplo, 25 productos)

| | Sin IA | OpenAI gpt-4.1-mini | Gemini 3.5 Flash-Lite |
|---|---|---|---|
| Estados correctos | 25/25 | 25/25 | 25/25 |
| Aprobados indebidos | 0 | 0 | 0 |
| Tiempo (25 productos) | segundos | 26 s (8 en paralelo) | 12 min (capa gratuita: 15 llamadas/min) |
| Costo por producto | USD 0 | USD 0.0013 | USD 0.0019 |
| Proyección 10 000 productos/mes | USD 0 | ≈ USD 13 | ≈ USD 19 |

Las primeras corridas con IA dieron 23/25 y se corrigieron en código, no «ajustando la respuesta»:
- Con Gemini, dos productos fueron a revisión sin necesidad. Ahora el código lee el valor de la celda citada (la IA
  solo elige qué fila corresponde), compara textos sin plurales y hace las conversiones (R07).
- Con GPT hubo dos aprobados indebidos: el modelo devolvía un solo valor por atributo y ocultaba conflictos. Ahora
  con IA también corre la extracción por reglas y se suman los candidatos, con la misma verificación de cita.

Detalle de qué hace la IA y con qué herramientas se construyó: [NOTA_USO_IA.md](NOTA_USO_IA.md).

## Arquitectura

```
data/input (xlsx, pdf, txt)
   │
[1] Ingesta determinística ──────────── código      → fragmentos {doc_id, ubicación, texto, fecha}
[2] Clasificación + extracción ──────── IA + reglas → candidatos con fragment_id + cita textual
[3] Verificador de evidencia ────────── código      → descarta citas que no están en la fuente (R03)
[4] Motor de reglas ─────────────────── código      → R01 R04 R05 R06 R07 R08
[5] Título (plantilla) + descripción ── código + IA → la IA solo ve el registro validado
[6] Verificador de contenido ────────── código      → todo número de la descripción existe en los atributos (R09)
[7] Decisión ────────────────────────── código      → estado + motivos (R10)
[8] Salida ──────────────────────────── output/records/*.json, summary.csv, cost_log.csv, eval_report.md + PostgreSQL
```

| Contenedor | Qué hace |
|---|---|
| `db` | PostgreSQL 16: corridas, registros (JSON del contrato) y decisiones humanas |
| `backend` | Python 3.12: pipeline (CLI) + API FastAPI en `/api` |
| `frontend` | React + Vite compilado, servido por nginx; enruta `/api` al backend |

## Correr en local con Docker

```bash
cp .env.example .env              # POSTGRES_PASSWORD, ALTARA_SECRET_KEY, ALTARA_ADMIN_*; GEMINI_API_KEY opcional
docker compose up --build -d
open http://localhost:8080        # Cargas › Procesar (con o sin IA), o «Cargar paquete» para subir otro
# o por línea de comandos:
docker compose exec backend python -m altara.pipeline --no-llm     # línea base, sin costo
docker compose exec backend python -m altara.pipeline              # con IA (OPENAI_API_KEY o GEMINI_API_KEY)
docker compose exec backend python -m altara.pipeline --dump-sources --only P009   # inspeccionar la ingesta
```

## Desarrollo sin Docker

```bash
python3 -m venv .venv && .venv/bin/pip install -e "backend[dev]"
cd backend && ../.venv/bin/python -m pytest -q
../.venv/bin/uvicorn altara.api.main:app --reload      # API en :8000 (SQLite en output/ si no hay DATABASE_URL)
cd ../frontend && npm install && npm run dev            # UI en :5173, /api → :8000
```

## Usuarios

El primer usuario se crea al arrancar con `ALTARA_ADMIN_EMAIL` / `ALTARA_ADMIN_PASSWORD`. Para agregar revisores:

```bash
docker compose exec backend python -m altara.users create --email ana@arcadia.example --name "Ana Pérez"
docker compose exec backend python -m altara.users list
```

## Cargas y procesamiento

«Cargar paquete» acepta el Excel de alta, las fichas en PDF y las aclaraciones en .txt, sueltos o en un .zip
(máx. 20 MB por archivo, 60 MB por paquete). El paquete se valida al subirlo (un solo Excel, fichas legibles,
correos que nombran su producto) y se guarda en `output/packages/`. El procesamiento corre en segundo plano, de a
uno por vez, y la interfaz muestra el avance producto por producto. Cada corrida guarda su resumen, costo,
evaluación (si el paquete es el de referencia) y las reglas con que se ejecutó.

## Reglas administrables

Las reglas R01–R10 se siembran desde el Excel del paquete y se guardan en la base. Un administrador puede
activarlas o desactivarlas, cambiar su texto y sus parámetros (largo máximo del título, rango de voltaje del
mercado, litros por pie cúbico). Cada cambio queda en el historial. R03 (trazabilidad) y R10 (control) no se
pueden desactivar. Una regla que bloquea y está desactivada deja una nota en el producto en vez de enviarlo a
revisión, para que el efecto quede a la vista. Los cambios aplican en el siguiente procesamiento.

## Reglas propias

Además de R01–R10, un administrador crea reglas desde «Reglas de contenido › Nueva regla», sin programar:

| Tipo | Ejemplo | Cómo se controla |
|---|---|---|
| Rango de un valor | Caminadoras con peso máximo de usuario ≥ 100 kg | código, sobre el valor validado |
| Dato obligatorio adicional | Garantía en refrigeradoras | código |
| Palabras prohibidas | «el mejor», «garantía de por vida» en título, descripción o textos del proveedor | código |
| Valores permitidos | Eficiencia energética A, A+ o A++ | código |
| Lenguaje natural | «La descripción no debe prometer resultados de salud» | IA; solo puede enviar a revisión y debe citar el texto |

Cada regla tiene alcance (categorías y proveedores) y efecto (enviar a revisión o solo dejar nota). «Probar» la evalúa
contra el último procesamiento antes de guardarla y muestra qué productos dejarían de aprobarse.

## Proveedores

Índice 0–100 por proveedor = 60 % aprobados sin intervención + 40 % confianza media, con la última corrida de cada
paquete. Los umbrales de nivel A/B/C los fija un administrador. Política por proveedor: según su nivel (opcionalmente,
nivel C → todo a revisión), flujo normal o revisar todo. Las equivalencias de categoría por proveedor («Accesorios» de
Nexa = Audífonos) se confirman en su ficha o desde el detalle de un producto reclasificado.

## Paquetes con otra estructura

- **Excel**: se busca la hoja y la fila de encabezados que más campos reconocen (sinónimos: «Código», «Nombre del
  producto», «Brand»…). Si falta un campo obligatorio, la carga pide asociar las columnas; con IA disponible, la IA
  propone el mapeo (solo puede elegir columnas que existen). El formato se guarda y el próximo Excel igual entra solo.
- **Fichas PDF**: primero el formato del caso; si no, se ubica cada producto por SKU o modelo y se leen sus tablas o
  sus líneas «Etiqueta: valor» (el resto queda como texto citable); si el PDF no nombra productos, se asocia por el
  nombre del archivo. Un PDF sin texto (escaneo) se informa como aviso.
- **Correos**: .txt (De/Fecha/Asunto o From/Date/Subject) o .eml. Si el Excel no nombra el correo, se asocia al
  producto cuyo SKU o modelo menciona.
- **Taxonomía**: es la maestra de Altara (base de datos, editable); el Excel del proveedor no necesita traerla.

## Unidades y conversiones

La IA interpreta, el código calcula y una persona aprueba cada factor nuevo (Taxonomía › Unidades).

- **Conversiones**: destino = origen × factor, con la fórmula visible y el valor original citado
  («1.2 kW × 1000 = 1200 W»). Vienen incluidas mL→L, g→kg, mm→cm, kW→W y pulg→cm; L→ft³ se ajusta en R07.
- **Unidad sin conversión**: el producto va a revisión con el motivo real («la ficha indica «60 oz», pero no hay
  conversión oz → L aprobada»), no como dato faltante. Una unidad que no se reconoce nunca se toma por la del atributo
  («220 lbs» no son 220 kg).
- **Con IA**: reconoce formas de escribir nuevas («litres» → L, elige solo entre unidades existentes) y propone el
  factor que falta. El código compara la propuesta con una tabla de referencia (coincide / difiere / sin referencia)
  y no se aplica hasta que un administrador la aprueba. Sin IA, la propuesta aparece igual, sin factor.

## Plantilla de extracción

Por cada categoría de la taxonomía (`templates.py`) se arma la lista cerrada de atributos con su tipo y unidad,
y el esquema de respuesta que recibe el modelo: un campo por atributo, cada uno con una lista de candidatos
`{valor, unidad, fragmento, cita}`. La unidad se deduce del nombre del atributo (`capacidad_l` → L) y los
casos especiales y nombres visibles están en `config.yaml › templates`. Se puede consultar en
**Catálogo › Taxonomía › (categoría)**.

## Qué usa IA y qué es lógica tradicional

| Parte | IA | Código |
|---|---|---|
| Leer Excel, PDF y correos | | ✅ openpyxl, pdfplumber |
| Elegir categoría (enum cerrado de la taxonomía) | ✅ | la cita debe existir; si no, revisión |
| Mapear especificaciones a atributos de la taxonomía, con cita | ✅ | lee el valor de la celda citada; suma los candidatos de las reglas |
| Verificar que la cita exista en la fuente y contenga el valor | | ✅ |
| Resolver conflictos, correcciones, unidades, voltaje, faltantes | | ✅ |
| Título | | ✅ plantilla |
| Descripción | ✅ (solo desde el registro validado) | verificación posterior |
| Estado y motivos | | ✅ |

## Decisiones documentadas

- **Excel sin fecha:** se trata como "alta inicial", anterior a los correos (Correo_P009 lo llama así). Así un correo posterior puede corregirlo (R06).
- **P006:** `autonomía_horas` = 7 h por carga; las 21 h del estuche son un dato complementario, no un conflicto.
- **P023:** pasa a revisión por `TITULO_ENGANOSO`: el título del proveedor anuncia potencia pico (3.0 HP) y la continua es 2.0 HP.
- **P003:** además del faltante `sistema_smart`, se agrega una nota de categoría dudosa ("Televisor" en "Smart TV").
- **Stack:** Python por la madurez de las librerías de PDF/Excel/evaluación. IA intercambiable: Gemini (nivel gratuito para desarrollar) u OpenAI (producción), elegidos con `ALTARA_LLM_PROVIDER`; el adaptador permite sumar otro proveedor según convenio sin tocar el pipeline.
- **Lista de productos:** el caso no define cómo llega. Arcadia entrega su plantilla de alta al proveedor; un Excel distinto se reconoce o se asocia una vez. Armar la lista solo desde documentos queda como pregunta abierta.

## Estructura

```
config.yaml                      modelo, rutas, umbrales, precios
docker-compose.yml  .env.example
data/                            paquete del caso (no se publica en el repositorio; ver data/README.md)
backend/src/altara/
  models.py  config.py  pipeline.py  evaluate.py
  ingest/   excel_reader · pdf_reader · email_reader · supplier_template · mapping_ai
  llm/      client.py (adaptador + caché + costo) · prompts.py
  normalize.py                   interpretación de valores (unidades, rangos, resolución, sí/no)
  extract.py  verify_evidence.py  content.py  verify_content.py  decide.py
  rules/    classify · corrections · conflicts · units · unit_ai · voltage · custom · settings
  jobs.py   packages.py          procesamiento en segundo plano · cargas
  db/       schema.py · store.py
  api/      main.py
frontend/src/  api/ · components/ · pages/ · styles/
docs/DEPLOY_DIGITALOCEAN.md     despliegue (Droplet + Traefik + Cloudflare)
NOTA_USO_IA.md                   herramientas de IA usadas y para qué
```
