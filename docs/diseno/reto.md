# Caso 3 · Redactor de vacantes de Criba Intake · caso ficticio

> **Caso ficticio.** Criba Intake, sus empresas y sus reclutadores son
> inventados para enseñar. Las cifras con URL son precios y límites
> publicados, consultados el 2026-12-16. Las demás son ejemplo docente: no
> son mediciones ni garantías.

## Requisitos

### Funcionales

- El reclutador escribe notas sueltas sobre el puesto.
- El sistema redacta la vacante en streaming: el texto aparece mientras se
  genera.
- Una persona revisa, edita y aprueba la vacante antes de publicarla.
- Se guarda cada versión: notas, borrador, modelo, ediciones y quién aprobó.

### No funcionales

- Tiempo al primer token p95 ≤2 s.
- Tope de US$0.015 por borrador.
- El borrador completo llega en menos de 20 s.

### Restricciones

- Nada cruza entre empresas: notas, borradores y plantillas de estilo de una
  empresa nunca entran al contexto de otra.
- Nada se publica sin la aprobación de una persona.
- `claude-sonnet-5-5` es el primario. `gpt-6.2-sol` es respaldo sólo si pasa
  las mismas evals.
- El límite de tasa del proveedor es de la organización: lo comparten todas
  las empresas.

## Supuestos

- Cada borrador usa 1,500 tokens de entrada y 800 tokens de salida.
- Pico de 5 borradores/s en todo el sistema.
- La organización está en el nivel Start del proveedor primario.
- Presupuestamos 20 ms por token de salida. Es más lento que la medición del
  cookbook, a propósito: la velocidad por token cambia con la carga.
- Las latencias por paso son topes de presupuesto, no mediciones.

## Números

| concepto | valor | unidad | procedencia |
|---|---|---|---|
| tokens de entrada por borrador | 1,500 | tokens | ejemplo docente |
| tokens de salida por borrador | 800 | tokens | ejemplo docente |
| tiempo al primer token p95, objetivo | 2 | s | ejemplo docente |
| borrador completo, objetivo | 20 | s | ejemplo docente |
| tope de costo por borrador | US$0.015 | por borrador | ejemplo docente |
| precio de entrada de `claude-sonnet-5-5` | US$2.00 | por millón de tokens | [precios de Claude](https://platform.claude.com/docs/en/about-claude/pricing), 2026-12-16 |
| precio de salida de `claude-sonnet-5-5` | US$10.00 | por millón de tokens | [precios de Claude](https://platform.claude.com/docs/en/about-claude/pricing), 2026-12-16 |
| precio de entrada de `gpt-6.2-sol`, Standard | US$2.00 | por millón de tokens | [precios de OpenAI](https://platform.openai.com/pricing/), 2026-12-16 |
| precio de salida de `gpt-6.2-sol`, Standard | US$10.00 | por millón de tokens | [precios de OpenAI](https://platform.openai.com/pricing/), 2026-12-16 |
| costo del modelo por borrador | US$0.011 | por borrador | ejemplo docente: 1,500 × US$2.00 + 800 × US$10.00, por millón |
| pico de borradores | 5 | borradores/s | ejemplo docente |
| tokens de salida por minuto en el pico | 240,000 | tokens/min | ejemplo docente: 5 × 800 × 60 |
| límite de tokens de salida por minuto, nivel Start, `claude-sonnet-5-5` | 400,000 | tokens/min | [límites de tasa de Claude](https://platform.claude.com/docs/en/api/rate-limits), 2026-12-16; la consola manda |
| uso del límite de salida en el pico | 60 | % | ejemplo docente: 240,000 ÷ 400,000 |
| velocidad por token de `claude-sonnet-5-5` en el cookbook, esfuerzo medio | 236 | tokens/s | [cookbook de latencia](https://platform.claude.com/cookbook/latency-optimization-latency-optimization), 2026-12-16; medición publicada, no típica ni garantía |
| tiempo por token de salida, presupuesto | 20 | ms | ejemplo docente |
| revisar sesión, empresa y cuota | 20 | ms | ejemplo docente |
| armar el prompt con la plantilla de la empresa | 30 | ms | ejemplo docente |
| tiempo al primer token del modelo, p95 | 1.5 | s | ejemplo docente, no medición ni garantía |
| primer token al reclutador, suma de topes | 1.55 | s | ejemplo docente |
| generar 800 tokens de salida | 16 | s | ejemplo docente: 800 × 20 ms |
| revisar el borrador con el guardrail | 200 | ms | ejemplo docente |
| guardar la versión | 50 | ms | ejemplo docente |
| borrador completo, suma de topes | 17.8 | s | ejemplo docente |

## Presupuesto por petición

Una petición es un borrador, desde que el reclutador envía sus notas hasta
que la versión queda guardada para revisión. El primer token llega en 1.55 s,
dentro del objetivo de 2 s.

| paso | latencia | costo | procedencia |
|---|---|---|---|
| revisar sesión, empresa y cuota de la empresa | 20 ms | — | ejemplo docente |
| armar el prompt con las notas y la plantilla de la empresa | 30 ms | — | ejemplo docente |
| modelo: tiempo al primer token, p95 | 1.5 s | — | ejemplo docente |
| modelo: 800 tokens de salida a 20 ms cada uno | 16 s | US$0.011 | ejemplo docente; los precios tienen URL y fecha en Números |
| revisar el borrador completo con el guardrail | 200 ms | — | ejemplo docente |
| guardar la versión para revisión humana | 50 ms | — | ejemplo docente |
| total | 17.8 s | ≈US$0.011 | ejemplo docente: suma de topes |

El costo queda en ≈US$0.011 por borrador, bajo el tope de US$0.015. En el
pico usamos 60 % del límite de salida del nivel Start.

## Arquitectura pieza por pieza

1. **Interfaz del reclutador.** Muestra el texto mientras llega y un botón
   para detener. No hay botón de publicar hasta que alguien aprueba.
2. **API.** Revisa sesión y empresa, aplica la cuota y abre el streaming.
3. **Cuota por empresa.** Reparte el límite de tasa de la organización: una
   empresa no agota el de todas.
4. **Constructor del prompt.** Une notas, instrucciones y la plantilla de
   estilo de esa empresa. Nunca lee material de otra.
5. **Modelo.** Claude con `claude-sonnet-5-5` redacta en streaming. OpenAI con
   `gpt-6.2-sol` sólo entra si pasó las mismas evals.
6. **Guardrail.** Revisa el borrador completo: requisitos discriminatorios,
   datos de contacto inventados y salario que no venía en las notas.
7. **Base de datos.** Guarda notas, borrador, modelo, ediciones y aprobación,
   siempre con su tenant.
8. **Cola de revisión.** Lista por empresa los borradores que esperan
   aprobación.
9. **Métricas.** Miden primer token, velocidad, rechazos del proveedor, costo
   y ediciones.

## Plan de falla

| falla | señal | respuesta | qué ve el usuario |
|---|---|---|---|
| el proveedor responde demasiadas peticiones (429) | tasa de 429 y encabezado `retry-after` | la cuota por empresa frena antes; si llega el 429, espera lo que pide el proveedor y reintenta una vez | "tu borrador está en espera", sin texto a medias |
| el proveedor del modelo cae a mitad del streaming | el flujo se corta sin evento final | se guarda lo recibido como incompleto; se reintenta con el primario o con el respaldo evaluado | el texto parcial dice "incompleto" y ofrece reintentar |
| el modelo devuelve una vacante inválida | el guardrail o la revisión de secciones falla | se marca el borrador y se bloquea la aprobación hasta editar | qué falta o qué hay que quitar |
| el navegador pierde la conexión | el servidor ve el cliente cerrado | la generación termina y el borrador queda guardado | al volver, ve el borrador guardado |
| una plantilla de otra empresa entra al prompt | prueba de aislamiento en rojo | se bloquea el despliegue | nada: nunca ve texto de otra empresa |
| la cola de revisión crece | borradores sin aprobar por más de un día | aviso al responsable de la empresa | sus vacantes siguen sin publicarse |

## Compensaciones

- **Streaming antes del guardrail.** **Ganamos:** el primer token antes de
  2 s y un reclutador que ve avanzar el texto. **Pagamos:** puede leer algo que
  el guardrail marca al final; por eso nada se publica sin aprobación.
- **Cuota por empresa.** **Ganamos:** una empresa no agota el límite de tasa
  de todas. **Pagamos:** en el pico, una empresa grande espera aunque el
  límite de la organización tenga espacio.

## Métricas

- Objetivo interno: tiempo al primer token p95 ≤2 s y tope de US$0.015 por
  borrador.
- p50, p95 y p99 del primer token y del borrador completo.
- Velocidad por token medida, por modelo.
- Respuestas 429 y tiempo en espera por empresa.
- Streams cortados y reintentos.
- Borradores marcados por el guardrail y ediciones antes de aprobar.
- Costo por borrador y por empresa.
- Pruebas de aislamiento entre empresas en cada despliegue.

## Defensa en cinco minutos

1. **Minuto uno.** Requisitos: borrador en streaming, aprobación humana y
   nada cruza entre empresas.
2. **Minuto dos.** Números: 1,500 tokens de entrada, 800 tokens de salida y
   ≈US$0.011 por borrador, bajo el tope de US$0.015.
3. **Minuto tres.** Camino normal: API, cuota, prompt, modelo en streaming,
   guardrail, base de datos y cola de revisión.
4. **Minuto cuatro.** Fallas: demasiadas peticiones, corte del streaming y
   vacante inválida.
5. **Minuto cinco.** Las dos compensaciones y las preguntas abiertas.

## Preguntas abiertas

- ¿Cuál es el p95 real del primer token con estas notas? Se mide antes de
  prometer 2 s.
- ¿Qué nivel de límite de tasa tiene la organización hoy? Se revisa en la
  consola.
- ¿Quién aprueba en cada empresa y cuánto tarda?
- ¿Cuántos borradores hay al mes? Sin ese dato no hay costo mensual.
