# Contribuir

Trabaja en una rama corta desde `main`, mantén cada commit enfocado y abre un
pull request con la plantilla completa. Antes de pedir revisión, inspecciona el
diff y ejecuta las pruebas relacionadas.

No subas claves, datos reales ni archivos `.env`. Un archivo ignorado no se
elimina del historial si ya fue versionado. Si una credencial se expone, se
revoca o rota primero y después se contiene y limpia la referencia.

Las migraciones de ramas paralelas se validan con `alembic heads`; si hay dos
cabezas legítimas, se crea una revisión de merge en vez de renumerar historia
compartida.
