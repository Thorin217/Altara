# Nota de uso de IA

Entregable del caso: qué herramientas de IA se usaron para desarrollar el ejercicio y para qué.

## 1. Para desarrollar la solución

| Herramienta | Para qué se usó |
|---|---|
| **Claude Code** (asistente de programación, modelo Claude Opus 5.5) | Lectura del caso y del paquete de datos; propuesta de arquitectura y stack; código del backend (ingesta, pipeline, reglas, API, base de datos), del frontend y de los tests; evaluación contra el resultado esperado; despliegue en DigitalOcean (Docker, Traefik, Cloudflare); presentación y documentación. |
| **Claude** (diseño) | Identidad visual «Altara by Siman» y vistas de referencia (bandeja, detalle, calidad), que el frontend implementa. |

Cómo se trabajó con la IA:
- **Las decisiones fueron del autor.** El asistente propuso opciones y el autor eligió: alcance, orden de prioridades, qué controla la IA y qué el código, y el uso de una plantilla de alta de Arcadia.
- **Todo se verificó ejecutándolo.** Cada cambio pasó por los tests (51 de `pytest`) y por la evaluación de los 25 productos del caso. Las pantallas se revisaron con capturas.
- **Errores encontrados al verificar, y cómo se corrigieron:**
  - La primera corrida con IA dio 23/25.
  - Al cambiar a otro modelo aparecieron 2 aprobados indebidos.
  - Ambos se corrigieron en el código y no ajustando el resultado (ver §3).
- **Sin datos confidenciales.** Solo se usaron los datos ficticios del caso. Las claves de API viven solo en `.env`, fuera del repositorio.

## 2. Dentro del producto

El modelo es **intercambiable**: toda la IA pasa por un único adaptador (`llm/client.py`). Proveedor y modelo
se eligen en `.env` (`ALTARA_LLM_PROVIDER`), según el convenio o la preferencia de la empresa.

| Proveedor | Modelo | Uso |
|---|---|---|
| OpenAI | `gpt-4.1-mini` | Producción (altara.skubits.com) |
| Google | `gemini-3.5-flash-lite` | Desarrollo y alternativa |

| Tarea | Qué hace la IA | Qué controla el código |
|---|---|---|
| Clasificar | Elige la categoría de una lista cerrada y cita el texto que la respalda | La cita debe existir; si no, se usa la evidencia de la ficha o va a revisión |
| Extraer atributos | Lee las fuentes y devuelve cada valor con su cita textual | La cita se verifica palabra por palabra; el valor se lee de la celda citada; las reglas suman sus propios candidatos |
| Redactar la descripción | 2 a 4 frases desde los atributos ya validados | Todo número debe existir en los datos; si no, se usa la descripción estándar |
| Mapear columnas de un Excel nuevo | Propone qué columna es cada campo | Solo puede elegir columnas que existen; una persona confirma |
| Reconocer unidades («litres», «lbs.») | Dice a qué unidad conocida equivale | Solo elige entre unidades existentes; la conversión la calcula el código |
| Proponer un factor de conversión | Propone el factor que falta (oz → L) | Se compara con una tabla de referencia; un administrador lo aprueba |
| Reglas en lenguaje natural | Evalúa si el producto incumple la regla y cita el texto | Solo puede enviar a revisión, nunca aprobar |

La IA **nunca** decide el estado, nunca elige entre valores en conflicto y nunca aplica reglas de negocio.
Sin IA, Altara funciona igual con extracción por reglas: es la línea base y el respaldo.

## 3. Resultados medidos (25 productos del caso)

| Modo | Estados correctos | Aprobados indebidos | Tiempo | Costo por producto |
|---|---|---|---|---|
| Sin IA | 25/25 | 0 | segundos | USD 0 |
| OpenAI gpt-4.1-mini | 25/25 (9 de 9 controles) | 0 | 26 s (8 en paralelo) | USD 0.0013 |
| Gemini Flash-Lite, capa gratuita | 25/25 | 0 | 12 min (límite de 15 llamadas/min) | USD 0.0019 |

**Lo que se aprendió en el camino:**
- **Primera corrida con Gemini: 23/25.** Dos productos fueron a revisión sin necesidad. Se corrigió en el código: el valor se lee de la celda citada y la unidad original la convierte el código.
- **Primera corrida con GPT: 23/25, con 2 aprobados indebidos.**
  - Causa: el modelo devolvía un solo valor por atributo, aunque se le pedían todos, y así ocultaba conflictos entre fuentes.
  - Corrección: con IA también corre la extracción por reglas y se suman los candidatos, que pasan por la misma verificación de cita.
  - Resultado: la detección de conflictos ya no depende de que el modelo liste todo, y se llegó a 25/25 con los dos proveedores.
