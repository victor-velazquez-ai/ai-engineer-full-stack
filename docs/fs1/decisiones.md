# Decisiones FS1

- Caso y datos completamente ficticios; todos los documentos visibles dicen “CV SINTÉTICO”.
- FastAPI y Pydantic definen el contrato; MemoryRepository dura sólo FS1.
- El modo fake por SHA-256 es el predeterminado y nunca usa red.
- OpenAI es opt-in, usa `gpt-6-luna`, Responses API y un ledger con tope agregado de US$1.50.
- El tenant proviene de la identidad autenticada, nunca del body ni del query string.
- Para ocultar la existencia de recursos ajenos se responde `404`.
