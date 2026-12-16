# Caso 1 · Criba Intake para diez mil empresas · caso ficticio

> **Caso ficticio.** Criba Intake, sus empresas y sus volúmenes son inventados
> para enseñar. Las cifras con URL son precios publicados, consultados el
> 2026-12-16. Las demás son ejemplo docente: no son mediciones ni garantías.

## Requisitos

### Funcionales

- Subir un CV en PDF y recibir un folio.
- Extraer un perfil estructurado del CV.
- Mostrar el estado: en cola, procesando, listo o requiere revisión.
- Permitir que una persona corrija el perfil.
- Conservar la auditoría: quién subió, qué modelo extrajo y quién corrigió.

### No funcionales

- Aceptación p95 ≤500 ms.
- Extracción p95 ≤30 s.
- Datos durables: un CV aceptado no se pierde.
- Costo medible por extracción y por empresa.

### Restricciones

- Aislamiento por tenant: una empresa nunca ve CV, perfiles ni progreso de otra.
- `claude-sonnet-5-5` es el modelo primario y `gpt-6.2-sol` el respaldo.
- El PDF no viaja dentro de la cola. Viaja su referencia.

## Supuestos

- 10,000 empresas, con 5 CV/día cada una: 50,000 CV/día.
- Pico de 20 CV/s.
- Cada extracción usa 2,000 tokens de entrada y 500 tokens de salida.
- El mes tiene 30 días: 1.5 millones de extracciones.
- El costo del modelo no incluye caché, impuestos ni descuentos.
- 4 trabajadores base de 0.5 vCPU y 1 GB, encendidos 730 h al mes. No es un
  dimensionamiento medido: la capacidad se mide y se autoescala.
- Las latencias por paso son topes de presupuesto, no mediciones. Los
  percentiles no se suman: el total es un tope, no un p95 medido.

## Números

| concepto | valor | unidad | procedencia |
|---|---|---|---|
| empresas activas | 10,000 | empresas | ejemplo docente |
| CV por empresa al día | 5 | CV/día | ejemplo docente |
| CV al día | 50,000 | CV/día | ejemplo docente |
| pico de llegada | 20 | CV/s | ejemplo docente |
| aceptación p95, objetivo | 500 | ms | ejemplo docente |
| extracción p95, objetivo | 30 | s | ejemplo docente |
| tokens de entrada por extracción | 2,000 | tokens | ejemplo docente |
| tokens de salida por extracción | 500 | tokens | ejemplo docente |
| precio de entrada de `claude-sonnet-5-5` | US$2.00 | por millón de tokens | [precios de Claude](https://platform.claude.com/docs/en/about-claude/pricing), 2026-12-16 |
| precio de salida de `claude-sonnet-5-5` | US$10.00 | por millón de tokens | [precios de Claude](https://platform.claude.com/docs/en/about-claude/pricing), 2026-12-16 |
| precio de entrada de `gpt-6.2-sol`, Standard | US$2.00 | por millón de tokens | [precios de OpenAI](https://platform.openai.com/pricing/), 2026-12-16 |
| precio de salida de `gpt-6.2-sol`, Standard | US$10.00 | por millón de tokens | [precios de OpenAI](https://platform.openai.com/pricing/), 2026-12-16 |
| costo del modelo por extracción | US$0.009 | por extracción | ejemplo docente: 2,000 × US$2.00 + 500 × US$10.00, por millón |
| días por mes | 30 | días | ejemplo docente |
| extracciones al mes | 1.5 | millones | ejemplo docente: 50,000 × 30 |
| costo del modelo al mes | US$13,500 | por mes | ejemplo docente: 1.5 millones × US$0.009 |
| trabajadores base | 4 | trabajadores | ejemplo docente, no dimensionamiento medido |
| CPU por trabajador | 0.5 | vCPU | ejemplo docente |
| memoria por trabajador | 1 | GB | ejemplo docente |
| tarifa de un contenedor de 0.5 vCPU y 1 GB | US$0.024685 | por hora | [precios de contenedores gestionados](https://aws.amazon.com/fargate/pricing/), 2026-12-16; suma de vCPU-segundo y GB-segundo |
| horas por mes | 730 | h | ejemplo docente |
| costo de un trabajador al mes | US$18.02 | por mes | ejemplo docente: US$0.024685 × 730 |
| costo base de los trabajadores | US$72.08 | por mes | ejemplo docente: 4 × US$18.02 |
| trabajadores amortizados por extracción | US$0.00005 | por extracción | ejemplo docente: US$72.08 ÷ 1.5 millones |
| aceptar: API, almacén de objetos, base de datos y cola | 300 | ms | ejemplo docente |
| espera en la cola, p95 | 10 | s | ejemplo docente |
| leer el PDF y armar el prompt | 1 | s | ejemplo docente |
| tiempo al primer token, p95 | 2.5 | s | ejemplo docente, no medición ni garantía |
| tiempo por token de salida | 20 | ms | ejemplo docente, no medición ni garantía |
| generar 500 tokens de salida | 10 | s | ejemplo docente: 500 × 20 ms |
| validar el esquema y guardar el perfil | 100 | ms | ejemplo docente |
| extracción completa, suma de topes | 23.9 | s | ejemplo docente |

## Presupuesto por petición

Una petición es un CV, desde la subida hasta el perfil listo. Los cuatro
primeros pasos de la aceptación caben en la primera fila.

| paso | latencia | costo | procedencia |
|---|---|---|---|
| aceptar: balanceador, API, almacén de objetos, base de datos y cola | 300 ms | — | ejemplo docente |
| espera en la cola, p95 | 10 s | — | ejemplo docente |
| leer el PDF y armar el prompt | 1 s | — | ejemplo docente |
| modelo: tiempo al primer token, p95 | 2.5 s | — | ejemplo docente |
| modelo: 500 tokens de salida a 20 ms cada uno | 10 s | US$0.009 | ejemplo docente; los precios tienen URL y fecha en Números |
| validar el esquema y guardar el perfil | 100 ms | — | ejemplo docente |
| trabajadores amortizados | — | US$0.00005 | ejemplo docente |
| total | 23.9 s | ≈US$0.009 | ejemplo docente: suma de topes, no un p95 medido |

## Arquitectura pieza por pieza

1. **Balanceador.** Reparte las subidas entre copias del API. Sin él, una
   copia caída corta la entrada.
2. **API sin estado.** Revisa sesión, tenant, tipo y tamaño del archivo, y
   devuelve el folio. Como no guarda estado, se agregan copias sin coordinar.
3. **Almacén de objetos.** Guarda el PDF con una clave que incluye el tenant.
   La cola sólo lleva la referencia.
4. **Base de datos.** Guarda folio, estado, perfil, correcciones y auditoría.
   Toda consulta filtra por tenant. Es la fuente de verdad.
5. **Cola.** Separa la aceptación de la extracción y absorbe el pico. Sin
   ella, cada subida esperaría al modelo.
6. **Grupo de trabajadores.** Toma un trabajo, lee el PDF, llama al modelo y
   guarda el perfil. Escala por edad de la cola y por el límite de tasa del
   proveedor, no por la cifra base.
7. **Modelo primario y respaldo.** Claude extrae con `claude-sonnet-5-5`.
   OpenAI con `gpt-6.2-sol` entra sólo si pasó las mismas evals, y el perfil
   dice qué modelo lo extrajo.
8. **Caché.** Guarda el progreso y lecturas breves. La clave incluye tenant y
   versión. Si se pierde, el sistema sigue: la base de datos manda.
9. **Métricas.** Miden edad de la cola, percentiles, errores, tokens y costo.

## Plan de falla

| falla | señal | respuesta | qué ve el usuario |
|---|---|---|---|
| el proveedor responde demasiadas peticiones (429) | tasa de 429 y encabezado `retry-after` | el trabajador espera lo que pide el proveedor, con tope de reintentos; la cola frena la admisión | su CV sigue en cola, con folio y progreso |
| el proveedor del modelo está caído | errores y tiempos de espera seguidos | se deja de llamar un rato al proveedor que falla; entra el respaldo evaluado | el perfil llega y dice qué modelo lo extrajo |
| el modelo devuelve una respuesta inválida | el perfil no valida contra el esquema | un reintento; después, revisión manual | estado "requiere revisión", con el PDF intacto |
| llegan más subidas de las que salen | la edad de la cola crece | más trabajadores, dentro del límite de tasa | folio inmediato y extracción más lenta |
| un trabajador muere a la mitad | trabajo sin confirmar | la cola lo entrega de nuevo; el folio evita escrituras dobles | el progreso sigue sin duplicados |
| una consulta olvida el tenant | prueba de aislamiento en rojo | se bloquea el despliegue | nada: otra empresa nunca ve el CV |

## Compensaciones

- **Aceptar rápido y procesar en cola.** **Ganamos:** folio por debajo de
  500 ms y picos absorbidos. **Pagamos:** más estado, reintentos y
  consistencia eventual: el perfil llega después.
- **Modelo de respaldo.** **Ganamos:** disponibilidad cuando el proveedor
  principal falla. **Pagamos:** el esquema, la calidad o el costo pueden
  cambiar; sólo entra tras evals y queda rotulado en cada perfil.

## Métricas

- Objetivo interno: aceptación p95 ≤500 ms y extracción p95 ≤30 s.
- p50, p95 y p99 de aceptación y de extracción.
- Edad de la cola y trabajos pendientes.
- Errores por proveedor, respuestas 429 y uso del respaldo.
- Tokens y costo por extracción y por empresa, contra US$0.009.
- Perfiles corregidos a mano, por modelo.
- Pruebas de aislamiento entre empresas en cada despliegue.

## Defensa en cinco minutos

1. **Minuto uno.** Requisitos y límites: folio inmediato, perfil revisable y
   aislamiento por empresa.
2. **Minuto dos.** Volumen y presupuesto: 50,000 CV/día, US$0.009 por
   extracción y del orden de US$13,500 al mes, todo ejemplo docente salvo los
   precios.
3. **Minuto tres.** Camino normal: balanceador, API, almacén de objetos, cola,
   trabajadores, modelo y base de datos.
4. **Minuto cuatro.** Fallas y señales: demasiadas peticiones, proveedor
   caído, respuesta inválida y pico.
5. **Minuto cinco.** Las dos compensaciones y las preguntas abiertas.

## Preguntas abiertas

- ¿Qué límite de tasa tiene la organización con cada proveedor? Se revisa en
  la consola antes de lanzar.
- ¿Cuánto tiempo se conservan los PDF y los perfiles? Lo decide la política
  de datos.
- ¿Cuántos perfiles necesitan corrección manual? Se mide en las primeras
  semanas.
- ¿Cuántos trabajadores sostienen el pico? Se mide con carga; la cifra base no
  lo garantiza.
