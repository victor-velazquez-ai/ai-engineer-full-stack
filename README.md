# Full Stack del AI Engineer

Este repositorio acompaña los doce cursos del módulo. FS1 construye la API de **Criba Intake**, FS2 añade PostgreSQL y FS3 incorpora un panel Next.js con carga, evidencia, streaming y pruebas de navegador. Criba Intake, Meridian Logistics, Northstar Health, `sofia`, `marcus`, Diana Ortiz y todos los CVs, correos, teléfonos, vacantes y credenciales son un **caso ficticio con datos sintéticos**.

## Instalación

La grabación y el lock usan Python `3.12.12` y uv `0.13.16`. No descargues otro intérprete ni actives el entorno virtual:

```powershell
uv sync --frozen
```

El modo de modelo predeterminado es falso, determinista y sin red. FS2, FS3,
FS8, FS9 y FS10 no llaman a OpenAI; FS9 tampoco llama a AWS. FS12 es
Markdown y biblioteca estándar: no llama a nada.

## FS12 · diseño de sistemas de IA

Un **documento de diseño** escribe la decisión antes del diagrama:
requisitos, supuestos, números con procedencia, presupuesto por petición,
arquitectura pieza por pieza, plan de falla, compensaciones, métricas y una
defensa de cinco minutos. FS12 no agrega dependencias ni código de producto.
Criba Intake, Northstar, Meridian y los tres casos son **caso ficticio**.

| Archivo | Qué contiene |
|---|---|
| `docs/diseno/plantilla.md` | el documento vacío: diez secciones con títulos exactos y tres tablas |
| `docs/diseno/rubrica.md` | qué comprueba el verificador, qué revisa una persona y qué no se juzga |
| `docs/diseno/caso-criba.md` | caso 1: Criba Intake para diez mil empresas, con cola, trabajadores y respaldo |
| `docs/diseno/caso-rag.md` | caso 2: asistente RAG con permisos, citas, abstención y evals |
| `docs/diseno/reto.md` | caso 3, el reto: redactor de vacantes en streaming, sólo desde `fs12-final` |

### Copiar la plantilla

```powershell
Copy-Item docs/diseno/plantilla.md docs/diseno/mi-diseno.md
```

No cambies los títulos de nivel dos. Los comentarios `<!-- -->` explican cada
sección y no cuentan como contenido. Las tablas tienen formatos fijos para
que el verificador las lea sin adivinar:

| Sección | Tabla o formato |
|---|---|
| `## Números` | `\| concepto \| valor \| unidad \| procedencia \|` |
| `## Presupuesto por petición` | `\| paso \| latencia \| costo \| procedencia \|`, con una última fila `total` |
| `## Plan de falla` | `\| falla \| señal \| respuesta \| qué ve el usuario \|` |
| `## Compensaciones` | una viñeta por compensación con `**Ganamos:**` y `**Pagamos:**` |

Procedencia es `ejemplo docente` o una URL `https://` con la fecha de
consulta en formato `AAAA-MM-DD`. En los casos, cada precio de modelo cita su
página oficial con fecha `2026-12-16`; volúmenes, objetivos, latencias y
tokens son ejemplo docente. Los dos modelos son `claude-sonnet-5-5`, primario,
y `gpt-6.2-sol`, respaldo: el mismo precio en este corte no implica la misma
calidad, latencia ni disponibilidad.

### Correr el verificador

```powershell
uv run --frozen python scripts/check.py --solo-reto                          # docs/diseno/reto.md
uv run --frozen python scripts/check.py --solo-reto docs/diseno/mi-diseno.md # tu propio documento
```

Corre sin red, Docker, DuckDB ni servicios. Da un mensaje en español por
regla incumplida y termina en `[reto FS12] verde` o `[reto FS12] rojo:` con
el resumen. Con una ruta propia sólo corre el verificador; con el reto
también corre sus pruebas y los mutantes.

**Comprueba:** las diez secciones, con sus títulos y en orden, y las tres
subsecciones de Requisitos; que ninguna esté vacía; que el documento no sea
la plantilla ni un caso, ni siquiera con otro formato (compara un hash del
texto en minúsculas, sin Markdown decorativo y con espacios colapsados); que
cada fila de Números tenga cifra, unidad y procedencia; que cada paso del
presupuesto tenga latencia en ms o s, costo en US$ o un guion largo, y
procedencia, y que la última fila sea `total`; que toda cantidad con unidad
del resto del documento (`US$`, `ms`, `s`, `tokens`, `/s`, `%`, `GB`,
`CV/día` y otras) aparezca como valor en Números; una falla del modelo o del
proveedor; y dos compensaciones con contenido.

**No comprueba:** el estilo, si la arquitectura es "la correcta", si la
cuenta cuadra ni si la respuesta a una falla es buena. Eso lo revisa una
persona con la rúbrica.

### Reto FS12 y checkpoints

En `fs12-final`, `docs/diseno/reto.md` es un borrador del **caso 3, Redactor
de vacantes de Criba Intake** (caso ficticio): el reclutador escribe notas
sueltas, el sistema redacta la vacante en streaming, una persona la aprueba
antes de publicarla y nada cruza entre empresas. Usa conceptos de S00 que los
casos 1 y 2 tocan poco: streaming, tiempo al primer token, velocidad por
token y límite de tasa. El borrador tiene cuatro huecos que el verificador
marca: una fila de Números sin procedencia, una cifra del texto que no está
en la tabla, un plan de falla sin falla del modelo y una sola compensación.
En ese checkpoint sólo las pruebas `fs12_challenge` quedan en rojo.

Con el reto en verde, el verificador mata ocho mutantes en copias temporales:
sección faltante, fila sin procedencia, cifra sin registro, sin falla del
modelo, documento vacío, copia de un ejemplo, cambio vacío (un caso con otro
formato) y `assert True`. El reto de FS9, ya resuelto, entra a la suite
normal.

`fs12-inicio` coincide con `fs9-final`; `sd-s1` trae plantilla, rúbrica, caso
Criba y el verificador de estructura y procedencia; `sd-s2` agrega el caso
RAG, el verificador completo y los mutantes; `fs12-final` deja sólo el reto
pendiente. La referencia verde vive en `solucion-fs12`, tag
`fs12-reto-solucion`.

**Pedírselo a un agente:** pide requisitos y números escritos antes del
diagrama, presupuesto por petición, plan de falla del proveedor, límites de
tasa, costo mensual estimado y métricas de éxito. Revisa esos seis puntos, la
procedencia de cada cifra, el aislamiento, las dos compensaciones y que el
documento no copie un caso. Después corre el verificador.

## FS9 · AWS para AI Engineers

FS9 diseña la arquitectura objetivo de Criba Intake en AWS **sin cuenta,
consola, CLI ni red**. Todo lo que muestre AWS es **SIMULACIÓN**: nada está
desplegado. Lo único real son los archivos de `infra/` y la salida del
verificador local. La cuenta `111122223333` es la cuenta de ejemplo de la
documentación de AWS, no una cuenta real; la región es `us-east-1`.

| Archivo | Qué contiene |
|---|---|
| `infra/access-inventory.json` | por proceso (`api`, `worker`), `observed` y `target`; cada permiso objetivo con razón y lección |
| `infra/api-policy.json`, `infra/worker-policy.json` | políticas IAM mínimas del objetivo: sólo `Allow`, acciones y ARN exactos |
| `infra/cost-plan.json` | región, fecha, supuestos con unidades, líneas con fuente o `ejemplo_docente`, total, presupuesto y alarma |
| `infra/template.json` | CloudFormation JSON mínima y **no desplegada**: dos roles, cola con cola de fallidos, bucket, alarma y presupuesto |

### Cómo leer el inventario

`observed` resume lo que hace hoy el código de `fs8-final` con Compose: el
API guarda el PDF en disco, escribe en Postgres y encola en Redis; el
trabajador consume de Redis y llama un proveedor HTTP falso. Ninguno usa AWS:
`aws_permissions_today` está vacío y una prueba confirma que `src/` no importa
`boto3`. `target` es la arquitectura objetivo aprobada: el API guarda el CV en
S3, escribe en la base y encola en SQS; el trabajador recibe y borra de SQS,
lee el CV de S3, invoca el modelo y guarda el perfil procesado en la base; los
secretos viven en Secrets Manager. Cada proceso lee sus propios secretos con
su rol de tarea (el API, la credencial de la base y la llave de sesiones; el
trabajador, sólo la credencial de la base), sin inyección del rol de
ejecución. El webhook firmado de FS5 queda en `observed` y no pasa al
objetivo. Un permiso objetivo nunca se presenta como permiso usado hoy.
`not_iam` explica lo que no pide permiso IAM: conectarse a la base usa su
credencial, y la imagen y los logs los maneja el rol de ejecución de ECS.

El trabajador invoca Claude Sonnet 5.5 (`anthropic.claude-sonnet-5-5`) por el
perfil geográfico US `us.anthropic.claude-sonnet-5-5`: en `us-east-1` el ID
solo no se invoca bajo demanda, y el perfil enruta a `us-east-1`, `us-east-2`
y `us-west-2`, así que los CVs, que son datos personales, se quedan en
regiones de EE. UU. Por eso la política nombra el perfil y el modelo en cada
una de esas regiones; los ARN de modelo llevan la cuenta vacía. Los secretos
se nombran con `-??????`, porque Secrets Manager agrega un guion y seis
caracteres aleatorios; `-*` podría alcanzar otros secretos.

### Verificador y plan de costos

```powershell
uv run --frozen python scripts/check.py --solo-reto
```

Corre sólo con JSON y la biblioteca estándar: sin AWS, red, Docker, DuckDB ni
servicios. Compara el conjunto exacto acción/recurso de cada política contra
el inventario y rechaza comodines, acciones o recursos de más, permisos
ausentes y una acción correcta sobre un recurso equivocado. En el plan revisa
región, fecha, unidades (hora, GB-mes, solicitud, tóken), que cada cantidad
salga de sus supuestos, que subtotales y total cuadren, que sólo las tarifas
del ledger del curso se presenten como verificadas y que lo demás diga
`"ejemplo_docente": true`. El aviso de gasto real no debe saltar con el gasto
estimado. La plantilla debe tener la forma mínima y las mismas políticas que
`infra/`.

El plan es una estimación, no una cotización: los supuestos y el total son
ejemplo docente. RDS y el balanceador usan cifras de ejemplo docente porque
sus tablas no dieron una tarifa reproducible. Los tókenes de Bedrock usan la
tarifa verificada de Claude Sonnet 5.5 con el perfil geográfico US en
`us-east-1`: US$2.20 por millón de entrada y US$11.00 por millón de salida.
El perfil global cobra cerca de 10 % menos, pero puede enrutar a cualquier
región. Un presupuesto avisa por gasto real o previsto; no detiene el gasto.
Claude en Bedrock se factura por AWS Marketplace, bajo el proveedor del
modelo y no bajo Amazon Bedrock, así que el presupuesto cubre toda la cuenta,
sin filtro por servicio.

### Reto FS9 y checkpoints

En `fs9-final`, repara `infra/worker-policy.json` (le sobran permisos y le
falta uno) y agrega a `infra/cost-plan.json` el presupuesto y la alarma de la
cola de fallidos, iguales a los de `template.json`. El inventario aprobado no
se edita: el verificador lo compara con `fs9-final`. En ese checkpoint sólo
las pruebas `fs9_challenge` quedan en rojo. El verificador mata nueve
mutantes en copias temporales: acción `*`, acción adicional, recurso
adicional, permiso necesario ausente, acción correcta sobre recurso
incorrecto, plan sin presupuesto, plan sin alarma, controles vacíos y
`assert True`. El reto de FS8, ya resuelto, entra a la suite normal.

`fs9-inicio` coincide con `fs8-final`; `aws-s1` trae inventario, políticas y
su verificador; `aws-s2` agrega plan de costos, plantilla y el verificador
completo; `fs9-final` deja sólo el reto pendiente. La referencia verde vive
en `solucion-fs9`, tag `fs9-reto-solucion`.

| Lo que se enseña en FS9 | Legado o alternativa que se nombra |
|---|---|
| roles y credenciales temporales | llaves de acceso de larga vida |
| ECS con Fargate para estos contenedores | EC2 administrado a mano; Lambda para otra forma de carga |
| SQS como cola objetivo | Redis como implementación local actual |
| S3 y RDS administrados | disco local y PostgreSQL autogestionado |
| Secrets Manager con rotación | secretos dentro de la imagen; Parameter Store sin rotación automática |
| retención explícita de logs | retención indefinida por omisión |
| CloudFormation JSON revisable | cambios manuales; CDK y Terraform como panorama |

## FS8 · ingeniería de datos para AI Engineers

FS8 publica una canalización medallion local con DuckDB 2.0 y Parquet. Los 24
registros de Meridian Logistics y Northstar Health son **datos sintéticos de
un caso ficticio**: proceden didácticamente de los fixtures de FS1/FS5, las
extracciones y el feedback de FS2, y las respuestas falsas grabadas de FS10.
El generador usa semilla fija; no copia un dataset externo ni llama a OpenAI.

```powershell
uv run --frozen python scripts/generate_fs8_raw.py --out data/fs8/raw
uv run --frozen python scripts/run_fs8_pipeline.py --root data/fs8
```

Bronce conserva cada archivo una sola vez, con hash, nombre, instante y lote.
Plata declara tipos con `TRY_CAST`, elige un ganador con ventana y
`QUALIFY`, manda inválidos a cuarentena con `rule_id` y retira nombre,
correo y teléfono; `candidate_id` queda como seudónimo. Oro publica métricas
por empresa/fecha y el producto “CV redactado → perfil corregido”, ambos con
procedencia y versión. El contrato fija `24 → 18 + 4 + 2`.

El manifiesto usa `MERGE INTO` para omitir hashes ya vistos. Plata y oro se
escriben en temporales, pasan comprobaciones de conteo, nulidad, unicidad y
datos personales, y sólo entonces se promueven juntas. Repetir el comando
muestra `new_files=0`, los mismos conteos y los mismos hashes publicados.

### Reto FS8 y checkpoints

En `fs8-final`, completa la regla `email_valid`: un correo inválido debe
terminar en cuarentena con linaje, mientras `example.com` sigue siendo
válido. El verificador usa Python y git, y mata cinco mutantes sin DuckDB,
Postgres, Redis, Node, Docker ni red. Corre en tu máquina, sobre tu commit:

```powershell
uv run --frozen python scripts/check.py --solo-reto
```

`dat-s1` contiene generador, reglas, seudonimización y las capas bronce, plata
y oro con su manifiesto y promoción; `dat-s2` agrega el runner de extremo a
extremo, el capturador y la imagen de datos.
`fs8-final` deja el reto rojo y la referencia verde vive en
`solucion-fs8`, tag `fs8-reto-solucion`.

| Lo que se enseña en FS8 | Legado, alternativa o límite |
|---|---|
| conexión explícita DuckDB 2.0 y DB-API actual | conexión global implícita y métodos Arrow antiguos |
| esquema/tipos declarados; evolución explícita | inferir todo y aceptar deriva silenciosa |
| Parquet columnar y `COPY ... FORMAT parquet` | CSV analítico o miles de archivos pequeños |
| ventana + `QUALIFY` con desempate determinista | `DISTINCT` sin definir ganador |
| manifiesto + `MERGE INTO` + segunda corrida | append ciego o prometer “exactly once” |
| inválido a cuarentena con motivo | borrar filas o contaminar plata |
| Parquet local; Delta/Iceberg como siguiente escala | llamar lakehouse a una carpeta de Parquet |

## FS7 · CI/CD para AI Engineers

`.github/workflows/ci.yml` expresa el grafo `quality -> tests + eval -> build`.
`.github/workflows/delivery.yml` repite esas puertas antes de publicar una
imagen por SHA y digest, y usa el ambiente `production-course-demo`, revisor y
concurrencia antes de promover exactamente ese digest. Las acciones están
fijadas por SHA completo, cada job declara permisos y la única caché contiene
dependencias de uv.

Hay dos rutas. La ruta A es la que muestra el curso: GitHub Actions real en el
repositorio público, un paquete en GHCR y el ambiente `production-course-demo`
con un revisor requerido. Para repetirla, usa una copia pública del repositorio,
crea ese ambiente con un revisor y cambia `IMAGE` en `delivery.yml` por un
paquete de tu cuenta. La ruta B es local, sin GitHub ni registro: toda
aprobación, ambiente, publicación o historial remoto que enseña está rotulado
**SIMULACIÓN**. Sólo `delivery --no-push` necesita
Docker y devuelve un ID local real; si Docker no responde, falla sin inventar
un digest.

```powershell
uv run --frozen python scripts/ci_local.py quality
uv run --frozen python scripts/ci_local.py delivery --no-push
uv run --frozen python scripts/ci_local.py rollback --digest sha256:<DIGEST_LOCAL_REAL>
```

La eval offline recorre veinte CVs sintéticos: diez de Meridian, diez de
Northstar, y diez casos normales frente a diez de borde. Compara siete campos
y 140 valores con umbral `0.95` por campo y `0.98` global. El proveedor falso
devuelve el oro si el prompt declara el esquema; si falta un campo, degrada de
forma determinista por SHA. Es un simulador sin red y **no predice la conducta
de un modelo real**.

```powershell
uv run --frozen python scripts/eval_fs7.py --gold data/fs7/gold.json --prompt prompts/extract-profile.txt --min-field 0.95 --min-overall 0.98 --out reports/fs7-eval.json
uv run --frozen python scripts/eval_fs7.py --gold data/fs7/gold.json --prompt prompts/regresivo.txt --min-field 0.95 --min-overall 0.98 --out reports/fs7-eval-regresivo.json
```

### Reto FS7 y checkpoints

En `fs7-final`, agrega `eval` a `needs` del job `build`. El verificador corre
sin Postgres, Redis, Node, Docker, GitHub ni red; exige un cambio sustantivo y
mata seis mutantes: job ausente, dependencia ausente, umbrales reducidos, un
solo caso, regresión aceptada y cambio sólo comentado.

```powershell
uv run --frozen python scripts/check.py --solo-reto
```

`fs7-inicio` coincide con `fs6-final`; `ci-s1` fija calidad y eval; `ci-s2`
añade entrega, ambiente, reversión y capturador; `fs7-final` deja sólo el reto
pendiente. La referencia verde vive en `solucion-fs7`, tag
`fs7-reto-solucion`. `scripts/fs7-capture.ps1` usa por defecto ruta B y una
copia neutral en `C:\curso-ci\repo`; `-Route A` se detiene antes de tocar
GitHub.

| Lo que se enseña en FS7 | Legado o límite |
|---|---|
| Actions por SHA y comentario de versión | `@main` y `@vN` son referencias movibles |
| `permissions` explícitos por job | token amplio por defecto |
| `quality`, `eval` y `build` como checks requeridos | confiar sólo en revisión |
| caché exclusiva de dependencias, sin secretos | confundir caché con artefacto o bóveda |
| imagen por SHA y digest; promoción del mismo digest | `latest` o reconstruir al desplegar o revertir |
| ambiente, revisor y concurrencia | secreto en el repo o despliegues simultáneos |
| eval determinista con umbral previo | bajar el umbral tras el rojo o llamar un modelo en CI |

## FS6 · Docker para AI Engineers

La API y el worker comparten `criba-api:fs6`: el `Dockerfile` instala con el
lock en una etapa builder y la etapa final recibe el entorno Linux, los datos
sintéticos y las migraciones. Corre como UID/GID 10001, con `CMD` exec y salud
HTTP hecha con Python. El worker sustituye sólo el comando y publica en Redis
el latido `criba:worker:latido`; su salud exige una marca de menos de 30 s.

El secreto JWT se crea localmente si falta, se monta como archivo y nunca se
imprime. La API, el worker, PostgreSQL y Redis se levantan con nombres internos
de Compose; sólo la API y los puertos heredados de las bases se publican en
loopback. El proveedor permanece siempre en modo falso.

```powershell
make docker-secret
docker compose build api
docker compose up -d --wait --no-build
Invoke-RestMethod http://127.0.0.1:8000/health
docker compose down
```

`make docker-up` agrupa los tres primeros pasos y construye una sola imagen a
la vez. `make docker-down` conserva `criba_pgdata`: nunca borra el volumen.

### Reto FS6 y checkpoints

En `fs6-final`, el perfil `reto` contiene un frontend intencionalmente
incompleto. Hay que agregar `frontend/Dockerfile`, construir Next.js en varias
etapas con la base Node fijada, activar `output: "standalone"` y completar el
servicio con usuario `node`, salud, dependencia sana de la API, puerto
`127.0.0.1:3000` y límite de 256 M.

```powershell
uv run --frozen python scripts/check.py --solo-reto
```

El verificador es estático: no usa Docker y ejecuta seis mutantes en copias
temporales. Acepta también la contingencia declarada que copia una salida
`standalone` construida en el host. La referencia verde vive en la rama
`solucion-fs6`, tag `fs6-reto-solucion`.

`fs6-inicio` conserva exactamente `fs11-final`; `dk-s1` fija imagen y contexto;
`dk-s2` añade Compose, latido, secreto y capturador; `fs6-final` deja sólo el
reto pendiente. `scripts/fs6-capture.ps1` genera evidencia desde
`C:\curso-dk\repo`. El tag a `registry.example.invalid` es una **SIMULACIÓN**
local: no hay login, publicación ni contacto con ese registro.

| Lo que se enseña en FS6 | Producción, legado o límite |
|---|---|
| Dockerfile multi-stage con runtime mínimo | una sola etapa arrastra herramientas de construcción |
| Compose Specification sin `version:` | la llave superior `version` es legado |
| `depends_on` largo con `service_healthy` | el orden corto no demuestra que el servicio esté listo |
| salud semántica de API y latido del worker | comprobar sólo que existe un proceso da falsos sanos |
| secreto montado como archivo | `ARG`, `ENV` o copiar secretos deja rastros o los expone |
| volumen nombrado para datos mutables | escribir datos en la capa del contenedor no persiste al recrearlo |
| tag legible más digest inmutable | `latest` o un tag solo no fijan contenido |
| `CMD` en forma exec | la forma shell complica señales y el proceso PID 1 |

## FS11 · autenticación, permisos y seguridad

FS11 sustituye HTTP Basic por un login propio: contraseñas docentes derivadas
con sal y `hashlib.scrypt`, bearer JWT HS256 de cinco minutos y `kid`. La clave
se genera al iniciar o se inyecta con `CRIBA_JWT_SECRET_ACTIVE`; nunca vive en
Git ni llega al frontend. Las credenciales de Sofia, Marcus y `solo_lectura`
son fixtures sintéticas del **CASO FICTICIO**.

```powershell
uv run --frozen python -m uvicorn criba_intake.main:app --host 127.0.0.1 --port 8000
# POST /auth/login con JSON {"username": "...", "password": "..."}
uv run --frozen python -m pytest -m "security and not postgres and not live and not redis" -q
```

El panel envía usuario y contraseña una vez a `/auth/login` y conserva sólo el
bearer en estado de React. El botón «Entrar con proveedor falso» recorre código
de autorización, PKCE S256, `state`, `nonce` e `id_token` completamente en
local. Sus rutas `/simulacion/idp/*` están rotuladas **SIMULACIÓN**: no son un
proveedor real y no deben habilitarse en producción.

### Reto FS11 y checkpoints

En `fs11-final`, completa `tests/challenge/test_fs11_challenge.py`: Sofia debe
leer Meridian, Northstar debe recibir 404 sobre Meridian, un `reclutador` puede
corregir y `solo_lectura` recibe 403. El verificador ejecuta rutas reales y mata
cuatro copias mutadas: sin tenant, tenant tomado del cuerpo, sin rol y guardia
vacía. El reto de FS5 ya forma parte de la suite normal y está resuelto.

```powershell
uv run --frozen python -m scripts.check --solo-reto
```

Checkpoints: `fs11-inicio`, `auth-s1`, `auth-s2`, `fs11-final`; la solución
vive en la rama `solucion-fs11`, tag `fs11-reto-solucion`.

| Lo que se enseña en FS11 | Producción, legado o límite |
|---|---|
| scrypt stdlib con sal única y parámetros medidos | Argon2id se prefiere en producción; no se instala aquí por sus binarios |
| HS256 + `kid`, clave larga y dos claves durante el solape | RS256/EdDSA + JWKS/KMS separan firma y verificación en producción |
| login propio + bearer breve en memoria | El password grant de OAuth es legado; cookies endurecidas y renovación se explican, no se implementan |
| código + PKCE S256 + `state`; OIDC `id_token` | El proveedor local es sólo **SIMULACIÓN**; producción usa un proveedor real |
| rol + alcance + tenant, 404 por objeto y 403 por función | Nunca se confía en tenant o rol del cuerpo, la UI o un prompt |
| CORS explícito, límite local, cabeceras y auditoría | CORS no autentica; el limitador en memoria no es distribuido |

## FS5 · procesos asíncronos, colas y trabajos largos

FS5 acepta un lote con `202 Accepted`, devuelve `job_id`, `status_url` y
`events_url`, y entrega a Dramatiq sólo referencias a CVs. Redis es el broker y
el estado efímero de las demos; `async_jobs` en Postgres es la verdad durable de
integración. Ni Redis ni Dramatiq prometen exactamente una vez: la llave
`sha256(tenant|vacante|sha256_del_archivo)` y la restricción única protegen el
efecto frente a una redelivery.

Levanta únicamente Redis, luego la API y el trabajador en terminales separadas:

```powershell
docker compose up -d redis
$env:CRIBA_REDIS_URL = "redis://127.0.0.1:56379/0"
$env:CRIBA_JOB_STORE = "redis"
uv run --frozen python -m uvicorn criba_intake.main:app --host 127.0.0.1 --port 8000
uv run --frozen python -m dramatiq criba_intake.jobs.actors --processes 1 --threads 4
```

El proveedor limitante de las demostraciones es local y está rotulado
**SIMULACIÓN**: devuelve un 429 real con `Retry-After`; el actor espera con
backoff exponencial y jitter, reintenta dos veces y deja el agotado en la cola
de fallidos. Los 500 PDFs generados por el comando siguiente son **CVs
SINTÉTICOS** del **CASO FICTICIO** y usan correos `example.com`:

```powershell
uv run --frozen python scripts/generate_fs5_batch.py --seed 505 --count 500 --out .cache/fs5-batch
uv run --frozen python -m pytest -m "not postgres and not live" -q
```

### Reto FS5

En `fs5-final`, completa `tests/challenge/test_fs5_challenge.py`: dos cargas del
mismo archivo, tenant y vacante deben devolver el mismo trabajo, reservar una
sola vez e invocar al proveedor una sola vez. El verificador rechaza pruebas
vacías, `assert True` y comprobar únicamente el id; además mata tres mutantes en
copias temporales: llave aleatoria, reserva no atómica y doble envío.

```powershell
uv run --frozen python scripts/check.py --solo-reto
```

La solución vive fuera de `main`, en `solucion-fs5`, tag
`fs5-reto-solucion`. Al terminar una demo, usa `docker compose stop redis`.

## FS10 · pytest, dobles y contratos

FS10 agrega una red rápida alrededor del código heredado. Las grabaciones de
`data/fs10/model-responses/` son una **simulación** y describen un **CV
sintético** del **caso ficticio**; nunca llaman al modelo real.

### Ejecutar cada capa

Estas capas usan `MemoryRepository` y no necesitan Postgres:

```powershell
uv run --frozen pytest tests/unit/test_pytest_patterns.py -vv -k "vacancy or profile"
uv run --frozen pytest tests/unit/test_recorded_provider.py -vv -x
uv run --frozen pytest tests/integration/test_extraction_recorded.py -vv -x
uv run --frozen pytest tests/contracts/test_frontend_contract.py -q
uv run --frozen pytest -m "not postgres and not live and not fs10_challenge" -q
uv run --frozen pytest tests/unit --cov=criba_intake --cov-report=term-missing
```

`tests/postgres/`, las migraciones, las semillas, Playwright y el check completo
sí necesitan `criba-pg` levantado y `CRIBA_DATABASE_URL` configurado. La suite
histórica completa y el check completo necesitan además Node y el Chromium
de Playwright (sección FS3):

```powershell
uv run --frozen pytest -m "not live and not fs10_challenge" -q
uv run --frozen python scripts/check.py
```

### Demostración y reto FS10

`scripts/tst_demo.py` copia el repo a un directorio temporal, simula el cambio
backend `profile` → `candidate_profile`, muestra el contrato rojo y comprueba
que el original sigue verde. No modifica `main`.

En `fs10-final`, completa `tests/challenge/test_fs10_challenge.py`: prueba la
extracción grabada de Diana, el cuerpo estructurado y una sola llamada; después
selecciona `invalid-json.txt` y exige un 502 `provider_error` sanitizado. El
check exige verde contra el código correcto y rojo contra tres versiones rotas;
una prueba vacía o `assert True` no pasa. Para verificar sólo el reto, sin
Postgres, Node ni navegador:

```powershell
uv run --frozen python scripts/check.py --solo-reto
```

La referencia vive en `solucion-fs10`, tag `fs10-reto-solucion`.

## FS4 · GitHub operacional y trabajo en equipo

FS4 parte de `fs10-final` e integra primero la solución de FS10. El flujo de
equipo usa una rama por cambio, commits pequeños, `push` y `fetch` contra un
`origin` local, revisión del diff y una descripción de PR completa. Git puede
detectar un conflicto textual; Alembic detecta por separado dos migraciones que
parten del mismo `down_revision` aunque Git haya unido sus archivos limpiamente.

La política visible vive en `.github/pull_request_template.md`,
`.github/CODEOWNERS` y `CONTRIBUTING.md`. El `.gitignore` evita añadir por
accidente archivos no rastreados, pero no borra secretos que ya entraron en el
historial. Las vistas de PR, review, ruleset, alerta y release del curso son
**SIMULACIÓN**; las ramas, commits, conflictos, migraciones, tags y worktrees de
las capturas sí son ejecuciones locales reales.

### Reto FS4

Ejecuta `uv run --frozen python scripts/prepare_fs4_challenge.py` desde un working tree limpio.
El script crea dos ramas desde la misma base y deja un conflicto intencional en
`src/criba_intake/review_checks.py`. Resuélvelo conservando
`tenant-isolation` y `no-secrets`, completa `docs/reto-fs4-pr.md`, añade los
archivos y confirma el merge. La descripción debe incluir resumen, riesgo,
pruebas, evidencia y todas las casillas marcadas.

```powershell
uv run --frozen python scripts/check.py --solo-reto
```

El verificador exige ambos lados, rechaza marcadores pendientes y mata tres
mutantes en copias temporales: pérdida de aislamiento, pérdida de revisión de
secretos y descripción vacía. La solución de referencia vive fuera de `main`,
en `solucion-fs4` con el tag `fs4-reto-solucion`.

### Demos reproducibles

`scripts/fs4_demo.py` trabaja sólo dentro de la carpeta neutral indicada. El
escenario `team-flow` reinicia los destinos conocidos y prepara el remoto y los
dos clones; los demás escenarios continúan la misma historia local:

```powershell
uv run --frozen python scripts/fs4_demo.py capture --scenario team-flow --demo-root C:\curso-git --out <git-1-1>
uv run --frozen python scripts/fs4_demo.py capture --scenario conflicts --demo-root C:\curso-git --out <git-1-2>
uv run --frozen python scripts/fs4_demo.py capture --scenario review --demo-root C:\curso-git --out <git-1-3>
uv run --frozen python scripts/fs4_demo.py capture --scenario secret-history --demo-root C:\curso-git --out <git-2-1>
uv run --frozen python scripts/fs4_demo.py capture --scenario release --demo-root C:\curso-git --out <git-2-2>
uv run --frozen python scripts/fs4_demo.py capture --scenario worktree-challenge --demo-root C:\curso-git --out <git-2-3>
```

Todas las vistas de GitHub son **SIMULACIÓN**. El script no usa `gh`, no hace
push a GitHub y registra `postgres: false`; las migraciones se capturan en modo
sin conexión con `alembic upgrade head --sql`.

## FS3 · React, Next.js y streaming

### Instalar el frontend

La grabación usa Node.js `24.13.1` y npm `11.8.0`. Las dependencias están
fijadas en `frontend/package-lock.json`. Playwright `1.65.1` necesita su
propio Chromium: el segundo comando lo descarga una sola vez y, si ya está
instalado, no vuelve a bajarlo.

```powershell
npm --prefix frontend ci
npm --prefix frontend exec -- playwright install chromium
```

### Levantar todo con un comando

El script comprueba `criba-pg`, espera su healthcheck, migra, siembra y arranca
FastAPI en `8000` y Next en `3000`. Al salir detiene API y frontend, pero deja
Postgres arriba.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1
```

Abre `http://127.0.0.1:3000/postulaciones`. El acceso docente usa HTTP Basic
heredado; usuario y contraseña sólo viven en memoria del navegador. La URL
pública de la API se configura con `frontend/.env.local.example` y no contiene
secretos.

### Pruebas y reto

Con `dev.ps1` activo, las pruebas ordinarias excluyen el reto pendiente:

```powershell
npm --prefix frontend run typecheck
$env:CRIBA_TEST_SOFIA_PASSWORD = "sofia1234"
$env:CRIBA_TEST_MARCUS_PASSWORD = "marcus1234"
npm --prefix frontend run test:e2e -- --grep-invert "corrige el puesto"
```

El check completo verifica pins Python/Node, migraciones, contrato FS1,
aislamiento, pytest, TypeScript, `next build` y Playwright:

```powershell
uv run --frozen python scripts/check.py
```

En `fs3-final` sólo falla
`frontend/tests/challenge/correct-field.spec.ts`: hay que añadir **Corregir
campo**, enviar el `PATCH`, refrescar el perfil y conservar el 404 entre
tenants. La referencia verde vive fuera de `main`, en la rama `solucion-fs3`
y el tag `fs3-reto-solucion`.

## FS2 · PostgreSQL y migraciones

### Levantar una sola base

El camino reproducible del curso y de las capturas es Docker Compose. La imagen
de PostgreSQL con pgvector está fijada por tag y digest, escucha sólo en
`127.0.0.1:55432` y conserva los datos en un volumen:

```powershell
uv run --frozen python -m criba_intake.db up
$env:CRIBA_DATABASE_URL = "postgresql+psycopg://criba:criba@127.0.0.1:55432/criba"
uv run --frozen python -m criba_intake.db status
```

Al terminar, el helper ejecuta `docker compose down` sin borrar el volumen:

```powershell
uv run --frozen python -m criba_intake.db down
```

En Windows con Smart App Control o Device Guard, el `postgres.exe` descargado
por servidores embebidos puede quedar bloqueado; por eso este repo no instala ni
intenta ejecutar Postgres embebido. Docker se explica en FS6; aquí sólo usamos
los comandos de Compose necesarios.

### Migrar, sembrar y ejecutar

Con Postgres levantado:

```powershell
uv run --frozen python -m alembic upgrade head
uv run --frozen python -m criba_intake.seed
uv run --frozen fastapi dev src/criba_intake/main.py
uv run --frozen pytest -m "not live and not challenge and not postgres"
```

Las revisiones son `0001_schema_base`, `0002_extraction_costs` y `0003_feedback_indexes`. Las semillas cargan dos empresas, dos vacantes, tres candidatos, tres CVs, postulaciones, costos exactos y feedback sintético.

### Demos de evidencia real

Primero ejecuta `db up`, define `CRIBA_DATABASE_URL`, migra y siembra. Cada
comando escribe un paquete trazable sin secretos:

```powershell
uv run --frozen python -m criba_intake.demos.db_1_1 --capture-dir <ruta-db-1-1>
uv run --frozen python -m criba_intake.demos.db_1_2 --capture-dir <ruta-db-1-2>
uv run --frozen python -m criba_intake.demos.db_1_3 --capture-dir <ruta-db-1-3>
uv run --frozen python -m criba_intake.demos.db_1_4 --capture-dir <ruta-db-1-4>
uv run --frozen python -m criba_intake.demos.db_2_1 --capture-dir <ruta-db-2-1>
uv run --frozen python -m criba_intake.demos.db_2_2 --capture-dir <ruta-db-2-2>
uv run --frozen python -m criba_intake.demos.db_2_3 --capture-dir <ruta-db-2-3>
```

### Reto FS2

En `main`, agrega con Alembic la tabla `interview_notes(id, tenant_id, application_id, author_username, body, created_at)` con FK compuesta y una consulta parametrizada de costo por tenant. La verificación debe probar base vacía → head → downgrade → head, constraints, aislamiento, totales y OpenAPI:

```powershell
make check
uv run --frozen python scripts/check.py
```

`fs2-final` queda rojo únicamente en las dos pruebas del reto. La referencia verde vive en `fs2-reto-solucion`, fuera de `main`.

## Contrato heredado de FS1

La documentación sigue en `http://127.0.0.1:8000/docs`. Las rutas y modelos OpenAPI de FS1 no cambian. `POST /cvs` guarda el PDF sintético en `.cache/uploads/`; `POST /extracciones` llama al proveedor antes de la transacción corta que guarda extracción, candidato y postulación. El tenant siempre se deriva de la identidad.

Credenciales didácticas ficticias: `sofia/sofia1234` para Meridian Logistics y `marcus/marcus1234` para Northstar Health. HTTP Basic es sólo el puente docente de FS1.

## Checkpoints

| Tag | Estado |
|---|---|
| `fs1-final` | contrato HTTP heredado; reto FS1 pendiente en ese checkpoint |
| `fs2-inicio` | mismo commit exacto que `fs1-final` |
| `db-s1` | pins, modelos, esquema y migraciones `0001`–`0003` |
| `db-s2` | repositorio SQLAlchemy, semillas, demos y check de FS2 |
| `fs2-final` | reto FS2 preparado y rojo a propósito en `main` |
| `fs2-reto-solucion` | solución de referencia verde, fuera de `main` |
| `fs3-inicio` | mismo commit exacto que `fs2-final`, antes de integrar el reto FS2 |
| `fe-s1` | App Router, árbol de componentes, read model y CORS explícito |
| `fe-s2` | carga, evidencia, SSE, Playwright y reto preparado |
| `fs3-final` | curso completo; rojo sólo en la prueba del reto FS3 |
| `fs3-reto-solucion` | corrección de campo persistente y check verde, en `solucion-fs3` |
| `fs10-inicio` | mismo commit exacto que `fs3-final`, antes de integrar el reto FS3 |
| `tst-s1` | fixtures, parametrización y proveedor con respuestas grabadas |
| `tst-s2` | contrato focalizado del frontend y demostración mutante |
| `fs10-final` | curso completo; rojo sólo en las pruebas del reto FS10 |
| `fs10-reto-solucion` | solución verde y tres mutantes muertos, en `solucion-fs10` |
| `fs4-inicio` | mismo commit exacto que `fs10-final`, antes de integrar el reto FS10 |
| `git-s1` | política del repo y flujo de colaboración visibles |
| `git-s2` | reto FS4, verificador mutante y demos reproducibles |
| `fs4-final` | curso completo; rojo sólo en el reto FS4 |
| `fs4-reto-solucion` | resolución verde con ambos lados y PR completo, fuera de `main` |
| `fs5-inicio` | FS4 resuelto antes de introducir la cola |
| `asy-s1` | contrato 202, Redis/Dramatiq, estado y lote sintético |
| `asy-s2` | 429, reintentos, fallidos, idempotencia, SSE y webhook firmado |
| `fs5-final` | FS5 completo; rojo sólo en la prueba del reto FS5 |
| `fs5-reto-solucion` | prueba robusta y tres mutantes muertos, en `solucion-fs5` |
| `fs11-final` | autenticación y autorización completas; base exacta de FS6 |
| `fs6-inicio` | mismo commit exacto que `fs11-final` |
| `dk-s1` | Dockerfile multi-stage, contexto mínimo y pruebas estáticas |
| `dk-s2` | Compose, latido, secreto, límites y capturador reproducible |
| `fs6-final` | stack normal verde; reto frontend pendiente y rojo a propósito |
| `fs6-reto-solucion` | frontend standalone y seis mutantes muertos, fuera de `main` |
| `fs7-inicio` | mismo commit exacto que `fs6-final`, antes de integrar el reto FS6 |
| `ci-s1` | lint, eval offline de veinte CVs y workflow CI |
| `ci-s2` | entrega por digest, ambiente, reversión local y capturador |
| `fs7-final` | FS7 completo; sólo falta exigir `eval` desde `build` |
| `fs7-reto-solucion` | gate verde y seis mutantes muertos, fuera de `main` |
| `fs8-inicio` | mismo commit exacto que `fs7-final`, antes de integrar el reto FS7 |
| `dat-s1` | generador, reglas, cuarentena, seudonimización, capas bronce, plata y oro, manifiesto y promoción |
| `dat-s2` | runner de extremo a extremo, capturador e imagen de datos |
| `fs8-final` | FS8 completo; sólo falta activar la regla `email_valid` |
| `fs8-reto-solucion` | correo inválido en cuarentena y cinco mutantes muertos |
| `fs9-inicio` | mismo commit exacto que `fs8-final`, antes de integrar el reto FS8 |
| `aws-s1` | inventario `observed`/`target`, políticas mínimas y su verificador |
| `aws-s2` | plan de costos, plantilla no desplegada y verificador completo |
| `fs9-final` | FS9 completo; sólo falta reparar la política del trabajador y el plan |
| `fs9-reto-solucion` | política exacta, presupuesto, alarma y nueve mutantes muertos |
| `fs12-inicio` | mismo commit exacto que `fs9-final`, antes de integrar el reto FS9 |
| `sd-s1` | plantilla, rúbrica, caso Criba y verificador de estructura y procedencia |
| `sd-s2` | caso RAG, verificador completo y mutantes |
| `fs12-final` | módulo completo; sólo falta el documento de diseño del caso 3 |
| `fs12-reto-solucion` | caso 3 en verde y ocho mutantes muertos, en `solucion-fs12` |

## API que se enseña / API de legado

“Legado” significa frecuente en repos anteriores; no afirma que toda API haya sido retirada.

| API que se enseña | API de legado o no elegida |
|---|---|
| `DeclarativeBase`, `Mapped`, `mapped_column` | `declarative_base()` y `Column` sin tipos |
| `select(Model)` + `await session.scalars(...)` | `session.query(Model)` / `Query` |
| `AsyncSession` por petición y `async with session.begin()` | sesión global o commits dispersos |
| `Session.get(Model, id)` | `Query.get()` |
| Alembic revisado con `upgrade` y `downgrade` | `Base.metadata.create_all()` para evolucionar una base |
| psycopg 3: paquete/import `psycopg` | `psycopg2` para proyectos nuevos |
| parámetros enlazados y tenant en cada consulta | SQL con f-strings o concatenación |
| pgvector como extensión de Postgres | tratar pgvector como base independiente |
| `client.responses.parse(..., text_format=CandidateProfile)` | Chat Completions con parseo manual |
| Pydantic v2: `model_validate`, `model_dump`, `field_validator` | v1: `parse_obj`, `.dict()`, `@validator` |
| Next App Router: `app/`, `layout.tsx`, `page.tsx` | Pages Router: `pages/`, `_app`, `getServerSideProps` |
| Server Component por defecto y frontera pequeña con `use client` | convertir toda la app en Client Component |
| props inmutables, estado mínimo y `useState` | mutar props o duplicar estado derivado |
| `fetch`, `response.ok`, `ReadableStream`, `AbortController` | XHR, omitir 4xx/5xx o usar `EventSource` sin Basic |
| SSE `meta/delta/error/done`; éxito sólo tras `done` | tratar cualquier cierre de socket como éxito |
| CORS con origen, métodos y headers explícitos | `allow_origins=["*"]` con credenciales |
| Playwright por rol y auto-wait | selectores CSS frágiles y sleeps fijos |
| Dramatiq 2.2.1 + Redis como broker; actor idempotente | Celery (frecuente en vacantes, sin soporte Windows oficial) |
| backoff exponencial con jitter, `Retry-After` y cola de fallidos | RQ y arq como alternativas; reintentos sin máximo |
| polling o SSE para el cliente; webhook HMAC para otro sistema | WebSocket cuando sólo se necesita servidor→cliente |
| `npm ci`, lock y pins exactos | rangos flotantes durante una grabación |
| funciones `test_*`, `assert` y `pytest.raises` | `unittest.TestCase` y `self.assert*` |
| fixtures con `yield` en `conftest.py` | `setUp`/`tearDown` duplicados |
| `@pytest.mark.parametrize` con ids | pruebas copiadas o casos ocultos en un bucle |
| doble manual contra `ModelProvider`; spy de llamadas | parchear internals o un mock sin contrato |
| `TestClient` y `dependency_overrides` limpiado | servidor externo para cada prueba HTTP |
| `model_validate_json`, `model_json_schema`, `app.openapi()` | Pydantic v1 `parse_raw`/`schema` |
| contrato focalizado en campos consumidos | snapshot completo de OpenAPI |
| `pytest -k`, `-x` y `--cov-report=term-missing` | selección manual o cobertura como objetivo |
| `git switch` y `git restore` | `git checkout` con responsabilidades mezcladas |
| rama `main`, `fetch` y `pull --ff-only` | `master` o `pull` sin estrategia conocida |
| rulesets, PR pequeño y checks | protección clásica o push directo |
| tags anotados para versiones | tags ligeros como marcas internas |
| un `git worktree` por tarea o agente | duplicar el repo o mezclar tareas |

## Estructura

- `migrations/`: cadena Alembic reversible y nombrada.
- `src/criba_intake/persistence/`: modelos tipados, sesiones y semillas.
- `src/criba_intake/repositories/`: contrato, memoria heredada y `SQLAlchemyRepository`.
- `src/criba_intake/demos/`: demos FS1 y generadores de evidencia FS2.
- `src/criba_intake/data_pipeline/`: capas y SQL versionado de FS8.
- `data/fs8/raw/`: 24 registros sintéticos y deterministas de FS8.
- `infra/`: inventario, políticas IAM, plan de costos y plantilla no desplegada de FS9 (**SIMULACIÓN**).
- `docs/diseno/`: plantilla, rúbrica, dos casos resueltos y el reto de FS12.
- `data/fs1/`: tres CVs sintéticos y su oro determinista.
- `data/fs3/evidence.json`: fragmentos sintéticos por hash y campo.
- `frontend/`: App Router, componentes, cliente API y pruebas Playwright.
- `tests/`: pruebas unitarias, HTTP, Postgres y reto.
- `tests/contracts/`: manifiesto focalizado y contrato que protege al frontend.
- `tests/support/`: proveedor grabado manual, sin SDK ni red.
- `scripts/check.py`: contrato ejecutable completo del curso.
- `scripts/fs6-capture.ps1`: capturas Docker neutrales, vigiladas y trazables.
- `tests/container/`: contrato estático y prueba marcada `docker` de FS6.
- `docs/fs1/`: OpenAPI congelado que FS2 conserva.
