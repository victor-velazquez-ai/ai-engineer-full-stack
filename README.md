# Full Stack del AI Engineer

Este repositorio acompaña los doce cursos del módulo. Hoy contiene FS1: una API con FastAPI para **Criba Intake**, un caso completamente ficticio de un SaaS B2B que recibe CVs sintéticos en PDF, extrae perfiles y entrega resúmenes a reclutadores. Meridian Logistics, Northstar Health, `sofia`, `marcus`, Diana Ortiz y todos los CVs, correos, teléfonos, vacantes y credenciales de este proyecto son inventados.

## Instalación

Se requiere Python 3.12 o posterior y `uv`. Instala `uv` y sincroniza el entorno:

```powershell
$env:UV_PYTHON_DOWNLOADS='never'
uv sync --frozen
```

Python 3.13 y 3.14 también sirven cuando el lock resuelve en la máquina de quien aprende. No se necesita activar el entorno virtual.

## Ejecutar la app y las pruebas

El modo predeterminado es determinista y no usa red ni clave:

```powershell
uv run --frozen fastapi dev src/criba_intake/main.py
uv run --frozen pytest -m "not live and not challenge"
```

La documentación queda en `http://127.0.0.1:8000/docs`. Para usar OpenAI, define `CRIBA_MODEL_MODE=openai`. La clave se toma en tiempo de ejecución de `OPENAI_API_KEY` o, sólo en la laptop del curso, del archivo hermano `AI-academy-n-coach/local/openai-clave.txt`. La clave nunca se imprime, registra, captura ni agrega a git. Cada llamada real reserva presupuesto y se asienta en `local/cost-ledger.jsonl`; el curso aborta antes de superar US$1.50.

Credenciales didácticas ficticias: `sofia/sofia1234` para Meridian Logistics y `marcus/marcus1234` para Northstar Health. HTTP Basic es sólo el puente docente de FS1, no la recomendación de producción.

## Reto FS1

En `main`, implementa `GET /vacantes/{vacante_id}/candidatos`: valida el path, deriva el tenant de la identidad y devuelve `404` si la vacante pertenece a otra empresa. La verificación completa es equivalente en ambos sistemas:

```powershell
make check
uv run --frozen python scripts/check.py
```

La solución de referencia no vive en `main`; está en el tag `fs1-reto-solucion`. Para verla sin perder tu trabajo: `git worktree add ../fs1-solucion fs1-reto-solucion`.

## Checkpoints

| Tag | Estado |
|---|---|
| `fs1-inicio` | proyecto, seguridad de secretos y entorno |
| `api-s1` | HTTP, recursos y contrato OpenAPI |
| `api-s2` | FastAPI, Pydantic, proveedor y SSE |
| `api-s3` | estructura, autenticación, aislamiento y pruebas |
| `fs1-final` | reto preparado en `main` |
| `fs1-reto-solucion` | solución de referencia fuera de `main` |

## API que se enseña / API de legado

“Legado” significa código anterior que todavía puede aparecer; no afirma que toda API haya sido retirada.

| API que se enseña | API de legado o no elegida |
|---|---|
| `client.responses.parse(..., text_format=CandidateProfile)` | Chat Completions con JSON mode y parseo manual |
| `client.responses.stream(...)` y eventos tipados | concatenar `choices[0].delta` |
| `fastapi.sse.EventSourceResponse` y `ServerSentEvent` | `sse-starlette` o construir `data:\n\n` a mano |
| `Depends(dep, scope="lifespan")` | `@app.on_event("startup")` y `shutdown` |
| Pydantic v2: `model_validate`, `model_dump`, `field_validator` | v1: `parse_obj`, `.dict()`, `@validator` |
| `str | None`, `list[str]` y `Annotated` | `Optional`, `List` y dependencias sin `Annotated` |

## Estructura

- `data/fs1/`: tres CVs sintéticos y su oro determinista.
- `src/criba_intake/`: API, dominio, proveedores y repositorio en memoria.
- `tests/`: pruebas unitarias, de integración, del reto y de importación de toda la API enseñada.
- `scripts/check.py`: contrato ejecutable del curso.
- `docs/fs1/`: OpenAPI congelado, decisiones y catálogo de capturas.
