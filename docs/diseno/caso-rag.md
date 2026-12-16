# Caso 2 · Asistente RAG con permisos y citas · caso ficticio

> **Caso ficticio.** Northstar, Meridian, sus políticas y Diana Ortiz son
> inventados para enseñar. Las cifras con URL son precios publicados,
> consultados el 2026-12-16. Las demás son ejemplo docente: no son mediciones
> ni garantías.

## Requisitos

### Funcionales

- Responder preguntas sobre las políticas internas de la empresa, con citas.
- Filtrar por tenant y rol antes de recuperar.
- Abstenerse cuando no hay evidencia suficiente.
- Distinguir cuatro estados: con evidencia, sin evidencia, conflicto y sin permiso.
- Registrar la versión de cada documento citado.

### No funcionales

- Tiempo al primer token p95 ≤3 s.
- Presupuesto de US$0.02 por consulta como tope.
- Pasar las evals de fuga, de citas y de abstención antes de cada cambio.

### Restricciones

- Sin permiso, la petición termina antes del modelo y sin confirmar que el
  documento existe.
- Northstar nunca ve documentos de Meridian. Si alguien de Northstar pregunta
  por Diana Ortiz, candidata de Meridian, recibe la misma respuesta que si no
  existiera.
- Cada afirmación cita sólo pasajes que se enviaron al modelo.
- `claude-sonnet-5-5` es el primario. `gpt-6.2-sol` es respaldo sólo si pasa
  la misma suite de evals.

## Supuestos

- Se recuperan 10 candidatos y se envían 4 pasajes al modelo.
- Cada consulta usa 3,000 tokens de entrada y 400 tokens de salida.
- Cada consulta lee una fuente del almacén de objetos y hace una lectura
  simple de caché.
- La consulta a la base de datos se amortiza: una instancia a US$0.168 por
  hora con 100 consultas/s. No incluye almacenamiento, réplica, red ni tiempo
  ocioso.
- Las latencias por paso son topes de presupuesto, no mediciones. Los
  percentiles no se suman: el total es un tope, no un p95 medido.

## Números

| concepto | valor | unidad | procedencia |
|---|---|---|---|
| candidatos recuperados | 10 | candidatos | ejemplo docente |
| pasajes enviados al modelo | 4 | pasajes | ejemplo docente |
| tokens de entrada por consulta | 3,000 | tokens | ejemplo docente |
| tokens de salida por consulta | 400 | tokens | ejemplo docente |
| tiempo al primer token p95, objetivo | 3 | s | ejemplo docente |
| presupuesto por consulta, tope | US$0.02 | por consulta | ejemplo docente |
| precio de entrada de `claude-sonnet-5-5` | US$2.00 | por millón de tokens | [precios de Claude](https://platform.claude.com/docs/en/about-claude/pricing), 2026-12-16 |
| precio de salida de `claude-sonnet-5-5` | US$10.00 | por millón de tokens | [precios de Claude](https://platform.claude.com/docs/en/about-claude/pricing), 2026-12-16 |
| precio de entrada de `gpt-6.2-sol`, Standard | US$2.00 | por millón de tokens | [precios de OpenAI](https://platform.openai.com/pricing/), 2026-12-16 |
| precio de salida de `gpt-6.2-sol`, Standard | US$10.00 | por millón de tokens | [precios de OpenAI](https://platform.openai.com/pricing/), 2026-12-16 |
| costo del modelo por consulta | US$0.010 | por consulta | ejemplo docente: 3,000 × US$2.00 + 400 × US$10.00, por millón |
| lectura de un objeto | US$0.0000004 | por lectura | [precios del almacén de objetos](https://aws.amazon.com/s3/pricing/), 2026-12-16; sin almacenamiento ni transferencia |
| lectura simple de caché, hasta 1 KB | US$0.0000000023 | por lectura | [precios de la caché gestionada](https://aws.amazon.com/elasticache/pricing/), 2026-12-16; sólo el cómputo de la petición |
| tarifa de la instancia de base de datos | US$0.168 | por hora | ejemplo docente; aparece como supuesto en [reservas de capacidad](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/capacity-reservations.pricing-billing.html), 2026-12-16 |
| carga de la base de datos | 100 | consultas/s | ejemplo docente |
| consulta a la base de datos, amortizada | US$0.00000047 | por consulta | ejemplo docente: US$0.168 ÷ (100 × 3,600) |
| identidad y filtro por tenant y rol | 20 | ms | ejemplo docente |
| consultar la caché | 5 | ms | ejemplo docente |
| recuperar candidatos con vectores | 100 | ms | ejemplo docente |
| leer las fuentes | 50 | ms | ejemplo docente |
| construir el contexto y su manifiesto | 25 | ms | ejemplo docente |
| tiempo al primer token del modelo, p95 | 2.5 | s | ejemplo docente, no medición ni garantía |
| primer token al usuario, suma de topes | 2.7 | s | ejemplo docente |
| tiempo por token de salida | 20 | ms | ejemplo docente, no medición ni garantía |
| generar 400 tokens de salida | 8 | s | ejemplo docente: 400 × 20 ms |
| validar las citas contra el manifiesto | 100 | ms | ejemplo docente |
| respuesta completa, suma de topes | 10.8 | s | ejemplo docente |

## Presupuesto por petición

Una petición es una pregunta, desde que llega hasta la respuesta completa con
citas. El primer token llega al usuario en 2.7 s, dentro del objetivo de 3 s.

| paso | latencia | costo | procedencia |
|---|---|---|---|
| identidad y filtro por tenant y rol | 20 ms | — | ejemplo docente |
| consultar la caché por tenant, rol, consulta y revisión | 5 ms | US$0.0000000023 | ejemplo docente; el precio tiene URL y fecha en Números |
| recuperar 10 candidatos con vectores | 100 ms | US$0.00000047 | ejemplo docente |
| leer las fuentes del almacén de objetos | 50 ms | US$0.0000004 | ejemplo docente; el precio tiene URL y fecha en Números |
| construir el contexto con 4 pasajes y su manifiesto | 25 ms | — | ejemplo docente |
| modelo: tiempo al primer token, p95 | 2.5 s | — | ejemplo docente |
| modelo: 400 tokens de salida a 20 ms cada uno | 8 s | US$0.010 | ejemplo docente; los precios tienen URL y fecha en Números |
| validar las citas contra el manifiesto | 100 ms | — | ejemplo docente |
| total | 10.8 s | ≈US$0.010 | ejemplo docente, antes de costos base |

El total es ≈US$0.010 por consulta antes de costos base, bajo el tope de
US$0.02. El modelo es casi todo el costo: objeto, caché y consulta son
fracciones de milésima de centavo.

## Arquitectura pieza por pieza

1. **Identidad.** Tenant y rol salen de la sesión del servidor, nunca del
   texto de la pregunta.
2. **API.** Recibe la pregunta, aplica el límite de tasa por empresa y abre
   el streaming de la respuesta.
3. **Filtro por tenant y rol.** Se aplica antes de recuperar. Si no queda
   ningún candidato permitido, la petición termina aquí, sin llamar al modelo.
4. **Base de datos con vectores.** Busca 10 candidatos dentro de lo permitido.
5. **Almacén de objetos.** Conserva las fuentes y su versión.
6. **Constructor de contexto.** Elige 4 pasajes y guarda un manifiesto con
   documento, versión y pasaje.
7. **Modelo.** Claude con `claude-sonnet-5-5` responde y cita por pasaje.
   OpenAI con `gpt-6.2-sol` entra sólo si pasa la misma suite.
8. **Validador de citas y guardrail.** Cada cita debe estar en el manifiesto.
   Si una cita falla, la respuesta se cambia por una abstención.
9. **Respuesta tipada.** Lleva estado, texto, citas y versión de cada fuente.
10. **Caché.** La clave incluye tenant, rol, consulta y revisión del
    documento. Sin esos cuatro, puede servir material viejo o prohibido.

## Plan de falla

| falla | señal | respuesta | qué ve el usuario |
|---|---|---|---|
| el proveedor responde demasiadas peticiones (429) | tasa de 429 y encabezado `retry-after` | espera acotada y un reintento; después, aviso | "el asistente está ocupado, intenta en un momento" |
| el proveedor del modelo está caído | errores y tiempos de espera seguidos | se deja de llamar un rato al proveedor que falla; entra el respaldo sólo si pasó la misma suite | la respuesta dice qué modelo respondió |
| el modelo cita un pasaje que no recibió | el validador no encuentra la cita en el manifiesto | se descarta la respuesta y se abstiene | "no encontré evidencia suficiente" |
| la persona no tiene el rol necesario | el filtro no deja candidatos de su empresa | termina antes del modelo, sin nombrar el documento | "no tienes acceso a esa información" |
| dos políticas vigentes se contradicen | dos pasajes con respuestas distintas | responde con el conflicto y cita ambos | las dos versiones, con sus citas |
| la caché guarda una revisión vieja | la revisión de la clave no coincide | se descarta la entrada y se recupera de nuevo | la respuesta con la versión vigente |

## Compensaciones

- **Más pasajes en el contexto.** **Ganamos:** más cobertura para responder.
  **Pagamos:** más tokens, más latencia y más superficie donde una cita puede
  fallar.
- **Caché de respuestas.** **Ganamos:** menos espera y menos costo en
  preguntas repetidas. **Pagamos:** la clave debe incluir tenant, rol,
  consulta y revisión, o puede servir material viejo o prohibido.

## Métricas

- Objetivo interno: tiempo al primer token p95 ≤3 s y tope de US$0.02 por
  consulta.
- p50, p95 y p99 del primer token y de la respuesta completa.
- Evals de fuga entre empresas: ninguna fuga para aprobar un cambio.
- Citas válidas y abstenciones correctas en las evals.
- Respuestas por estado: con evidencia, sin evidencia, conflicto y sin permiso.
- Tokens y costo por consulta y por empresa.
- Errores por proveedor y uso del respaldo.

## Defensa en cinco minutos

1. **Minuto uno.** Contrato de seguridad: el permiso se revisa antes de
   recuperar y nada cruza entre empresas.
2. **Minuto dos.** Números: 3,000 tokens de entrada, 400 tokens de salida y
   ≈US$0.010 por consulta, bajo el tope de US$0.02.
3. **Minuto tres.** Recuperación y contexto: filtro, vectores, 4 pasajes y
   manifiesto.
4. **Minuto cuatro.** Abstención, respaldo y evals de fuga, cita y abstención.
5. **Minuto cinco.** Las dos compensaciones y las métricas.

## Preguntas abiertas

- ¿Cuántas consultas hay al mes? Sin ese dato no hay costo mensual.
- ¿Quién publica una política nueva y cómo se versiona?
- ¿Qué pasa con la caché cuando un documento cambia de permiso?
- ¿Qué límite de tasa tiene la organización? Se revisa en la consola.
