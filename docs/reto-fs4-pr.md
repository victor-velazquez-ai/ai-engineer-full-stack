# PR · Resuelve el conflicto de revisión

## Resumen

La resolución conserva los dos requisitos propuestos en paralelo: comprobar el
aislamiento por tenant y revisar que el cambio no incluya secretos. La lista
común mantiene además alcance claro y pruebas verdes.

## Riesgo y alcance

El riesgo era aceptar un lado y perder silenciosamente la otra protección. El
cambio se limita a la política de revisión; no modifica rutas HTTP, modelos,
persistencia, migraciones ni el contrato heredado de Criba Intake.

## Pruebas y evidencia

Ejecuté `python scripts/check.py --solo-reto`: el código correcto queda verde y
el verificador mata los mutantes sin aislamiento, sin revisión de secretos y
con descripción vacía. `git diff --check` termina sin salida.

## Checklist

- [x] Conservé `tenant-isolation`.
- [x] Conservé `no-secrets`.
- [x] No quedan marcadores de conflicto.
- [x] Revisé el diff final.
