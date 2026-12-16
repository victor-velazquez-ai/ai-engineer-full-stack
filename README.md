# Full Stack del AI Engineer

Este repositorio acompaña los doce cursos del módulo. FS1 construye la API de **Criba Intake** y FS2 conserva su contrato HTTP mientras cambia la memoria efímera por PostgreSQL, SQLAlchemy 2.1 y migraciones Alembic. Criba Intake, Meridian Logistics, Northstar Health, `sofia`, `marcus`, Diana Ortiz y todos los CVs, correos, teléfonos, vacantes y credenciales son un **caso ficticio con datos sintéticos**.

## Instalación

La grabación y el lock usan Python `3.12.12` y uv `0.10.5`. No descargues otro intérprete ni actives el entorno virtual:

```powershell
uv sync --frozen
```

El modo de modelo predeterminado es falso, determinista y sin red. FS2 no llama a OpenAI.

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

## Estructura

- `migrations/`: cadena Alembic reversible y nombrada.
- `src/criba_intake/persistence/`: modelos tipados, sesiones y semillas.
- `src/criba_intake/repositories/`: contrato, memoria heredada y `SQLAlchemyRepository`.
- `src/criba_intake/demos/`: demos FS1 y generadores de evidencia FS2.
- `data/fs1/`: tres CVs sintéticos y su oro determinista.
- `tests/`: pruebas unitarias, HTTP, Postgres y reto.
- `scripts/check.py`: contrato ejecutable completo del curso.
- `docs/fs1/`: OpenAPI congelado que FS2 conserva.
