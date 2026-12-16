# Rúbrica del documento de diseño

Sirve para revisar un documento hecho con [`plantilla.md`](plantilla.md). La
columna "quién" dice si lo comprueba el verificador
(`python scripts/check.py --solo-reto [ruta]`) o si lo revisa una persona.

| criterio | qué se espera | quién |
|---|---|---|
| estructura | las diez secciones de la plantilla, con sus títulos exactos y en orden; Requisitos con funcionales, no funcionales y restricciones | verificador |
| secciones con contenido | ninguna sección ni subsección de Requisitos queda vacía; los comentarios y los encabezados de tabla no cuentan | verificador |
| procedencia de cada número | cada fila de Números tiene valor, unidad y procedencia: `ejemplo docente` o URL `https://` con fecha `AAAA-MM-DD` | verificador |
| cifras registradas | toda cantidad con unidad del resto del documento (`US$`, `ms`, `s`, `tokens`, `/s`, `%`, `GB`, `CV/día`) aparece como valor en Números | verificador |
| presupuesto por petición | cada paso con latencia en ms o s, costo en US$ o guion largo, y procedencia; la última fila es `total` con latencia y costo | verificador |
| plan de falla del modelo | al menos una fila del modelo o del proveedor: demasiadas peticiones, proveedor caído o respuesta inválida | verificador |
| dos compensaciones | al menos dos viñetas, cada una con **Ganamos:** y **Pagamos:** con contenido | verificador |
| documento propio | no es copia de la plantilla ni de un caso resuelto, ni siquiera con otro formato | verificador |
| la cuenta cuadra | el total sale de los pasos; el costo sale de tokens por precio; el tope se respeta | persona |
| aislamiento | ningún paso mezcla datos de dos clientes; el permiso se revisa antes de leer | persona |
| respuesta a la falla | la respuesta es concreta y el usuario ve un estado honesto, no un error genérico | persona |
| métricas | objetivo interno medible, percentiles p50, p95 y p99, errores, calidad, costo y seguridad | persona; el verificador sólo exige contenido |
| defensa en cinco minutos | un minuto por bloque: requisitos, números, camino normal, fallas y compensaciones | persona; el verificador sólo exige contenido |

**No juzga** el estilo ni si la arquitectura es "la correcta": dos diseños
distintos pueden pasar si escriben sus requisitos, números, fallas y
compensaciones.
