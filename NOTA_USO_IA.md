# Nota de uso de IA

Entregable pedido por el caso: qué herramientas de IA se usaron para desarrollar el ejercicio y para qué.

## En el desarrollo

| Herramienta | Uso |
|---|---|
| Claude Code (Claude Opus 5.5) | Análisis del caso y de la especificación; decisión de stack; estructura del repositorio; código de ingesta, API, base de datos y frontend; tests. Todo el código fue revisado y ejecutado contra el paquete real. |
| Claude (diseño) | Identidad visual "Altara by Siman" y vistas de referencia (bandeja, detalle, calidad), que el frontend implementa. |

## Dentro del producto

| Paso | Modelo | Para qué | Control |
|---|---|---|---|
| Clasificación | Gemini Flash | Elegir la categoría (enum cerrado de la taxonomía) | Validación por código; reclasificación como nota |
| Extracción | Gemini Flash | Mapear el texto de las fuentes a atributos, con cita | La cita se verifica contra el fragmento; si no está, se descarta |
| Descripción | Gemini Flash | Redactar 2–4 frases desde el registro validado | Verificador de números y unidades; si falla, plantilla |

La IA nunca decide el estado, nunca elige entre valores en conflicto y nunca aplica reglas de negocio.

_(Completar al cierre con lo que se haya usado en la práctica y el costo real.)_
